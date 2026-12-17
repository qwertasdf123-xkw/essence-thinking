#!/usr/bin/env python3
"""非阻塞 shadow 队列、受影响阶段执行与分层回归选择。

enqueue 不执行候选；run 由调用方在停顿点或 CI 显式触发。
适配器只运行候选阶段，执行完成默认仍是 unverified，不能替代独立结果核验。

退出码契约：
- 0：正常结束（含正常完成 unverified、领域级硬失败 validated-failure、过期跳过）。
- 2：基础设施失败（适配器 error／timeout、任务级超时、崩溃回收、数据错误、参数错误）。
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

STAGES = ["Explore", "Strip", "Stack", "Extract", "Network", "Consolidate"]
TIERS = {"smoke", "related", "full"}
JOB_REQUIRED = {
    "task", "context", "proposal_id", "baseline", "candidate",
    "changed_stages", "expected_result",
}

DEFAULT_TIMEOUT_SECONDS = 60
MAX_TIMEOUT_SECONDS = 300
# 崩溃遗留 claim 的宽限：claim 年龄超过「任务超时预算 + 宽限」才允许回收。
CLAIM_STALE_GRACE_SECONDS = 30
# Windows 保留设备名：任何扩展名下都不可用作文件名。
RESERVED_DEVICE_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{index}" for index in range(1, 10)}
    | {f"LPT{index}" for index in range(1, 10)}
)
# 基础设施失败（退出码 2）的状态；领域级硬失败 failed／validated-failure 不在其中。
INFRASTRUCTURE_STATUSES = {"error", "timeout"}


def _force_safe_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取 JSON：{path}：{exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON 顶层必须是对象：{path}")
    return value


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def is_reserved_name(name):
    """Windows 保留设备名判定：取第一个点之前的部分，忽略大小写。"""
    stem = str(name).split(".")[0].strip().upper()
    return stem in RESERVED_DEVICE_NAMES


def reject_reserved_name(name, label):
    if is_reserved_name(name):
        raise ValueError(f"{label} 使用 Windows 保留设备名，不能作为文件名：{name}")


def plan_stages(changed_stages):
    """复用变更前结果，从首个变更点运行到 Consolidate；不自动执行 Evolve。"""
    if not isinstance(changed_stages, list) or not changed_stages:
        raise ValueError("changed_stages 必须是非空数组")
    if len(set(changed_stages)) != len(changed_stages):
        raise ValueError("changed_stages 不得重复")
    unknown = set(changed_stages) - set(STAGES)
    if unknown:
        raise ValueError(f"未知或不可影子执行的阶段：{sorted(unknown)}；可选：{STAGES}")
    first = min(STAGES.index(stage) for stage in changed_stages)
    return STAGES[first:]


def parse_time(value, field):
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("缺少时区")
        return parsed
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"{field} 非法：{exc}") from exc


def age_of_timestamp(value):
    """ISO 时间戳距今秒数；无法解析时返回 None。"""
    try:
        parsed = parse_time(value, "timestamp")
    except ValueError:
        return None
    if parsed is None:
        return None
    return (utcnow() - parsed).total_seconds()


def paths(workspace):
    root = Path(workspace) / ".essence" / "shadow"
    for name in ("jobs", "results"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return {
        "root": root,
        "jobs": root / "jobs",
        "results": root / "results",
        "events": root / "events.jsonl",
    }


def append_event(paths_, job_id, event, **detail):
    record = {
        "at": utcnow().isoformat(),
        "job_id": job_id,
        "event": event,
        **detail,
    }
    with paths_["events"].open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 任务认领

def claim_path(paths_, job_id):
    return paths_["jobs"] / f"{job_id}.claim"


def claim_age_seconds(path):
    """claim 文件年龄（秒）；不存在返回 None。优先用文件内 claimed_at，其次文件 mtime。"""
    path = Path(path)
    if not path.exists():
        return None
    recorded = None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and payload.get("claimed_at"):
            parsed = datetime.datetime.fromisoformat(str(payload["claimed_at"]).replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                recorded = (utcnow() - parsed).total_seconds()
    except (OSError, UnicodeDecodeError, ValueError):
        recorded = None
    if recorded is not None:
        return recorded
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return None


def write_claim(path, job_id, run_id):
    """独占创建 claim 文件；已被占用时抛 FileExistsError（跨进程原子）。"""
    payload = {
        "job_id": job_id,
        "run_id": run_id,
        "claimed_at": utcnow().isoformat(),
        "pid": os.getpid(),
    }
    handle = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False)
        stream.write("\n")


def release_claim(paths_, job_id, run_id=None, force=False):
    """释放 claim；默认只释放自己持有的 claim，避免误删他人持有的锁。"""
    path = claim_path(paths_, job_id)
    try:
        if not force and run_id is not None:
            payload = read_json(path)
            if payload.get("run_id") != run_id:
                return False
        path.unlink()
        return True
    except (OSError, ValueError):
        return False


def acquire_claim(paths_, job_id, run_id, stale_after_seconds):
    """原子认领任务。返回 (是否获得, 原因, 细节)。"""
    path = claim_path(paths_, job_id)
    for _ in range(2):
        try:
            write_claim(path, job_id, run_id)
            return True, "claimed", {}
        except FileExistsError:
            pass
        age = claim_age_seconds(path)
        if age is None:
            # claim 刚被释放，再试一次。
            continue
        if age <= stale_after_seconds:
            return False, "claimed-by-other-run", {"claim_age_seconds": round(age, 3)}
        # 过期 claim：先原子搬走再独占创建，避免两个进程同时抢占。
        tombstone = path.with_name(f"{path.name}.stale-{run_id}-{uuid.uuid4().hex[:8]}")
        try:
            os.replace(str(path), str(tombstone))
        except FileNotFoundError:
            continue
        except OSError:
            return False, "claimed-by-other-run", {"claim_age_seconds": round(age, 3)}
        try:
            os.unlink(tombstone)
        except OSError:
            pass
        try:
            write_claim(path, job_id, run_id)
            return True, "reclaimed", {"stale_claim_age_seconds": round(age, 3)}
        except FileExistsError:
            return False, "claimed-by-other-run", {"claim_age_seconds": round(age, 3)}
    return False, "claimed-by-other-run", {}


def job_timeout_seconds(job):
    value = job.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return DEFAULT_TIMEOUT_SECONDS
    return value


def per_stage_timeout_seconds(job):
    """旧式「每阶段独立预算」；只有任务文件显式携带时才生效。"""
    value = job.get("timeout_seconds_per_stage")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def claim_stale_after_seconds(job):
    """过期 claim 判定阈值：任务超时预算 + 宽限。"""
    return job_timeout_seconds(job) + CLAIM_STALE_GRACE_SECONDS


# ---------------------------------------------------------------- 入队

def enqueue(workspace, spec):
    missing = JOB_REQUIRED - set(spec)
    if missing:
        raise ValueError(f"shadow 任务缺字段：{sorted(missing)}")
    for field in ("task", "context", "proposal_id", "baseline", "candidate", "expected_result"):
        if not isinstance(spec[field], str) or not spec[field].strip():
            raise ValueError(f"{field} 必须是非空字符串")
    planned = plan_stages(spec["changed_stages"])
    expires_at = parse_time(spec.get("expires_at"), "expires_at")
    if expires_at and expires_at <= utcnow():
        raise ValueError("expires_at 已过期，拒绝入队")
    timeout = spec.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= MAX_TIMEOUT_SECONDS:
        raise ValueError(f"timeout_seconds 必须是 1～{MAX_TIMEOUT_SECONDS} 的整数")
    per_stage = spec.get("timeout_seconds_per_stage")
    if per_stage is not None:
        if not isinstance(per_stage, int) or isinstance(per_stage, bool) or not 1 <= per_stage <= MAX_TIMEOUT_SECONDS:
            raise ValueError(f"timeout_seconds_per_stage 必须是 1～{MAX_TIMEOUT_SECONDS} 的整数")
    job_id = spec.get("job_id") or f"shadow-{uuid.uuid4().hex[:12]}"
    if not re.fullmatch(r"[0-9A-Za-z_.-]+", job_id):
        raise ValueError("job_id 只能包含字母、数字、点、下划线和连字符")
    if set(job_id) <= {"."}:
        raise ValueError("job_id 不能只由点组成")
    if job_id.endswith(".") or job_id.endswith(" "):
        raise ValueError("job_id 不能以点或空格结尾（Windows 会静默丢弃）")
    reject_reserved_name(job_id, "job_id")
    paths_ = paths(workspace)
    path = paths_["jobs"] / f"{job_id}.json"
    if path.exists():
        raise ValueError(f"job_id 已存在：{job_id}")
    job = {
        "schema_version": 1,
        "job_id": job_id,
        "task": spec["task"],
        "context": spec["context"],
        "source_family": spec.get("source_family",""),
        "proposal_id": spec["proposal_id"],
        "baseline": spec["baseline"],
        "candidate": spec["candidate"],
        "changed_stages": spec["changed_stages"],
        "planned_stages": planned,
        "expected_result": spec["expected_result"],
        "payload": spec.get("payload", {}),
        "shared_state": spec.get("shared_state", {}),
        "baseline_result": spec.get("baseline_result"),
        "created_at": utcnow().isoformat(),
        "expires_at": spec.get("expires_at"),
        "timeout_seconds": timeout,
        "timeout_semantics": "job-budget",
        "status": "queued",
        "attempts": 0,
    }
    if per_stage is not None:
        job["timeout_seconds_per_stage"] = per_stage
        job["timeout_semantics"] = "per-stage"
    write_json(path, job)
    append_event(paths_, job_id, "queued", planned_stages=planned, timeout_seconds=timeout)
    return {
        "job_id": job_id,
        "status": "queued",
        "blocking": False,
        "candidate_executed": False,
        "planned_stages": planned,
        "timeout_seconds": timeout,
        "timeout_semantics": job["timeout_semantics"],
        "note": "主任务无需等待；run 需在停顿点、后续调用或 CI 中显式执行。",
    }


# ---------------------------------------------------------------- 执行

def make_isolated_dir():
    """为单个阶段创建隔离工作目录。

    不用 tempfile.TemporaryDirectory：它按 0700 建目录，而部分 Windows 主机把 0700
    映射成「当前用户也不可写」的 ACL，适配器的相对写入会直接失败。
    """
    base = tempfile.gettempdir()
    path = os.path.join(base, f"essence-shadow-{uuid.uuid4().hex[:12]}")
    os.mkdir(path, 0o700 if os.name != "nt" else 0o777)
    return path


def adapter_command(adapter):
    """构造适配器启动命令：.py 用当前解释器，其余直接执行。

    非 .py 适配器由操作系统直接启动（POSIX 需要可执行位；Windows 上 .exe／.bat／.cmd
    由 CreateProcess 处理）。适配器是任意代码，本插件不提供沙箱。
    """
    path = Path(adapter).expanduser()
    if not path.exists():
        raise ValueError(f"适配器不存在：{path}")
    if not path.is_file():
        raise ValueError(f"适配器不是文件：{path}")
    resolved = str(path.resolve())
    if path.suffix.lower() == ".py":
        return [sys.executable, resolved]
    return [resolved]


def log_case(workspace, job, executed, outcome, observed, evidence, latency_ms, negative_checks=()):
    """把 shadow 执行写成独立 unverified/failure/abandoned 案例，不伪造成功。"""
    script = Path(__file__).resolve().parents[3] / "scripts" / "et_log.py"
    command = [
        sys.executable, str(script), "--workspace", str(workspace),
        "--task", f"Shadow：{job['task']}", "--case-id", f"exec-{job['job_id']}",
        "--route-id", job["job_id"], "--context", job["context"],
        "--source-family", job.get("source_family",""),
        "--activation", "auto", "--mode", "shadow", "--stages", ",".join(executed),
        "--outcome", outcome, "--production-result", "not-observed",
        "--expected-result", job["expected_result"], "--observed-result", observed,
        "--latency-ms", str(latency_ms), "--report-level", "brief", "--no-snapshot",
    ]
    for item in evidence:
        command.extend(["--independent-evidence", item])
    for item in negative_checks:
        command.extend(["--negative-check", item])
    try:
        # et_log 把 stdout 固定为 UTF-8；按 UTF-8 解码，避免非 UTF-8 控制台编码炸掉读取线程。
        result = subprocess.run(
            command, text=True, encoding="utf-8", errors="replace",
            capture_output=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return {"logged": False, "warning": "案例写入超时"}
    except (OSError, UnicodeDecodeError) as exc:
        return {"logged": False, "warning": f"案例写入失败：{exc}"}
    if result.returncode:
        return {"logged": False, "warning": result.stderr.strip() or result.stdout.strip()}
    return {"logged": True}


def run_job(workspace, job_path, adapter, command=None):
    paths_ = paths(workspace)
    job = read_json(job_path)
    job_id = job["job_id"]
    if job.get("status") != "queued":
        return {"job_id": job_id, "status": job.get("status"), "skipped": True}
    expires = parse_time(job.get("expires_at"), "expires_at")
    if expires and expires <= utcnow():
        job["status"] = "expired"
        job["outcome"] = "expired"
        job["finished_at"] = utcnow().isoformat()
        write_json(job_path, job)
        append_event(paths_, job_id, "expired")
        return {
            "job_id": job_id,
            "status": "expired",
            "outcome": "expired",
            "candidate_executed": False,
        }

    if command is None:
        command = adapter_command(adapter)
    budget = job_timeout_seconds(job)
    per_stage = per_stage_timeout_seconds(job)
    timeout_mode = "per-stage" if per_stage else "job-budget"

    job["status"] = "running"
    job["attempts"] = int(job.get("attempts", 0) or 0) + 1
    job["started_at"] = utcnow().isoformat()
    write_json(job_path, job)
    append_event(
        paths_, job_id, "started", attempt=job["attempts"],
        timeout_mode=timeout_mode, timeout_seconds=budget,
    )

    started = time.monotonic()
    outputs = {}
    executed = []
    outcome = "unverified"
    observed = "候选阶段执行完成；尚未独立核验真实结果"
    evidence = []
    evidence_source = "none"
    adapter_failure = None
    failure_detail = ""
    status = "completed"
    error = None
    warnings = []
    # 任务级超时预算：从任务开始计时，每个阶段只拿到剩余预算。
    deadline = None if per_stage else started + budget

    try:
        for stage in job["planned_stages"]:
            request = {
                "job_id": job_id,
                "stage": stage,
                "candidate": job["candidate"],
                "payload": job["payload"],
                "shared_state": job["shared_state"],
                "baseline_result": job["baseline_result"],
            }
            if deadline is None:
                stage_timeout = per_stage
            else:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    status, outcome = "timeout", "abandoned"
                    observed = f"任务级超时预算 {budget}s 已耗尽，{stage} 未执行；不能据此判定候选领域失败"
                    error = "job-timeout-budget-exhausted"
                    failure_detail = error
                    break
                stage_timeout = remaining
            # 相对写入被隔离到临时目录；调用方仍须保证适配器不进行绝对路径或网络副作用。
            isolated_cwd = make_isolated_dir()
            try:
                # 必须显式指定编码：text=True 不给 encoding 时用本机码页（cp936）解码，
                # 适配器按 UTF-8 输出的中文会变成"鍐呭瓨"这类乱码，错误信息直接不可读。
                process = subprocess.run(
                    command,
                    input=json.dumps(request, ensure_ascii=False), text=True,
                    encoding="utf-8", errors="replace",
                    capture_output=True, timeout=stage_timeout,
                    cwd=isolated_cwd,
                )
            except subprocess.TimeoutExpired:
                status, outcome = "timeout", "abandoned"
                observed = f"{stage} 超时（任务级预算 {budget}s）；不能据此判定候选领域失败"
                error = "adapter-timeout"
                failure_detail = error
                break
            except OSError as exc:
                status, outcome = "error", "abandoned"
                observed = f"{stage} 适配器无法启动；不能据此判定候选领域失败"
                error = f"adapter-launch-error: {exc}"
                failure_detail = error
                break
            finally:
                # Windows 上适配器遗留句柄会让清理失败；这是警告，不是任务失败。
                try:
                    shutil.rmtree(isolated_cwd)
                except (PermissionError, OSError) as exc:
                    warnings.append(f"临时工作目录清理失败（{stage}）：{exc}")
            executed.append(stage)
            if process.returncode:
                status, outcome = "error", "abandoned"
                observed = f"{stage} 适配器退出码 {process.returncode}；基础设施错误不等于候选反例"
                error = (process.stderr or process.stdout).strip()[-2000:]
                failure_detail = error
                break
            try:
                response = json.loads(process.stdout)
                if not isinstance(response, dict):
                    raise ValueError("适配器输出必须是 JSON 对象")
            except (json.JSONDecodeError, ValueError) as exc:
                status, outcome = "error", "abandoned"
                observed = f"{stage} 适配器输出无效；不能据此判定候选失败"
                error = str(exc)
                failure_detail = error
                break
            outputs[stage] = response.get("output")
            if response.get("hard_failure"):
                # 适配器自述的硬失败：领域结论保留，但没有独立核验就没有独立证据。
                status, outcome = "failed", "validated-failure"
                detail = str(response.get("observed_result") or f"{stage} 触发硬性失败")
                observed = f"{stage} 触发硬性失败（适配器自述，未独立核验）：{detail}"
                adapter_failure = {
                    "stage": stage,
                    "kind": "adapter-hard-failure",
                    "source": "adapter-self-report",
                    "observed_result": detail,
                }
                failure_detail = detail
                evidence = []
                evidence_source = "adapter-self-report"
                break
    except Exception as exc:  # noqa: BLE001 - 内部异常不得让任务永远停在 running
        status, outcome = "error", "abandoned"
        observed = "shadow 执行内部异常；不能据此判定候选领域失败"
        error = f"internal-error: {type(exc).__name__}: {exc}"
        failure_detail = error

    latency_ms = int((time.monotonic() - started) * 1000)
    job["status"] = status
    job["outcome"] = outcome
    job["finished_at"] = utcnow().isoformat()
    job["error"] = error
    write_json(job_path, job)
    result = {
        "schema_version": 2,
        "job_id": job_id,
        "proposal_id": job["proposal_id"],
        "baseline": job["baseline"],
        "candidate": job["candidate"],
        "status": status,
        "outcome": outcome,
        "changed_stages": job["changed_stages"],
        "planned_stages": job["planned_stages"],
        "executed_stages": executed,
        "outputs": outputs,
        "observed_result": observed,
        "independent_evidence": evidence,
        "evidence_source": evidence_source,
        "adapter_failure": adapter_failure,
        "failure_detail": failure_detail,
        "timeout_mode": timeout_mode,
        "timeout_seconds": budget,
        "timeout_seconds_per_stage": per_stage,
        "attempts": job["attempts"],
        "latency_ms": latency_ms,
        "error": error,
        "warnings": warnings,
        "production_result": "not-observed",
        "note": (
            "completed 只表示执行结束；支持晋升仍需另建经独立核验的 validated-success 案例。"
            "independent_evidence 为空时，本结果不得作为晋升证据。"
        ),
    }
    result_path = paths_["results"] / f"{job_id}.json"
    write_json(result_path, result)
    negative_checks = []
    log_outcome = outcome
    if outcome in {"validated-success", "validated-failure"} and not evidence:
        # 没有独立证据就不能声称「已验证」：Wiki 案例降级为 unverified，绝不补造证据。
        log_outcome = "unverified"
        negative_checks.append("适配器自述硬失败，未取得独立核验；不得据此支持晋升")
    result["case_logging"] = log_case(
        workspace, job, executed, log_outcome, observed, evidence, latency_ms, negative_checks,
    )
    write_json(result_path, result)
    append_event(
        paths_, job_id, status, outcome=outcome, result=str(result_path),
        independent_evidence=len(evidence), timeout_mode=timeout_mode,
    )
    return result


def record_data_error(paths_, path, exc):
    """损坏的任务文件：单独记为 abandoned(data-error)，不影响其它任务。"""
    job_id = Path(path).stem
    error = f"data-error: {exc}"
    result = {
        "schema_version": 2,
        "job_id": job_id,
        "status": "error",
        "outcome": "abandoned",
        "changed_stages": [],
        "planned_stages": [],
        "executed_stages": [],
        "outputs": {},
        "observed_result": "任务文件损坏，未执行候选",
        "independent_evidence": [],
        "evidence_source": "none",
        "adapter_failure": None,
        "failure_detail": error,
        "error": error,
        "warnings": [],
        "production_result": "not-observed",
        "note": "损坏的任务文件保持原样，便于人工修复；本次运行跳过它并继续处理其它任务。",
    }
    write_json(paths_["results"] / f"{job_id}.json", result)
    append_event(paths_, job_id, "data-error", error=error)
    return result


def recover_stuck_jobs(workspace):
    """回收崩溃遗留的 running 任务：标记 abandoned(timeout-crashed) 并记录尝试次数。"""
    paths_ = paths(workspace)
    recovered = []
    for path in sorted(paths_["jobs"].glob("*.json")):
        try:
            job = read_json(path)
        except ValueError:
            continue
        if job.get("status") != "running":
            continue
        job_id = job.get("job_id") or path.stem
        stale_after = claim_stale_after_seconds(job)
        age = claim_age_seconds(claim_path(paths_, job_id))
        if age is None:
            age = age_of_timestamp(job.get("started_at"))
        if age is None or age <= stale_after:
            continue
        attempts = job.get("attempts", 0)
        job["status"] = "timeout"
        job["outcome"] = "abandoned"
        job["abandon_reason"] = "timeout-crashed"
        job["finished_at"] = utcnow().isoformat()
        job["error"] = "job-crashed-while-running"
        write_json(path, job)
        release_claim(paths_, job_id, force=True)
        result = {
            "schema_version": 2,
            "job_id": job_id,
            "status": "timeout",
            "outcome": "abandoned",
            "observed_result": "上一次运行崩溃，任务滞留在 running；已按超时预算回收",
            "independent_evidence": [],
            "evidence_source": "none",
            "adapter_failure": None,
            "failure_detail": "timeout-crashed",
            "error": "job-crashed-while-running",
            "attempts": attempts,
            "recovered": True,
            "production_result": "not-observed",
            "note": "崩溃遗留任务已回收；候选结果不可用，需要重新入队。",
        }
        write_json(paths_["results"] / f"{job_id}.json", result)
        append_event(
            paths_, job_id, "timeout-crashed", attempts=attempts,
            claim_age_seconds=round(age, 3),
        )
        recovered.append(result)
    return recovered


def is_infrastructure_failure(item):
    """基础设施失败判定：error／timeout／abandoned 属于基础设施；领域级硬失败不属于。"""
    if item.get("skipped"):
        return False
    if item.get("status") in INFRASTRUCTURE_STATUSES:
        return True
    return item.get("outcome") == "abandoned"


def run_queue(workspace, adapter, max_jobs, run_id=None):
    paths_ = paths(workspace)
    run_id = run_id or f"run-{uuid.uuid4().hex[:12]}"
    # 先校验适配器：适配器不可用时整体失败，不认领任何任务。
    command = adapter_command(adapter)
    results = []
    results.extend(recover_stuck_jobs(workspace))
    queued = []
    for path in sorted(paths_["jobs"].glob("*.json")):
        try:
            job = read_json(path)
        except ValueError as exc:
            results.append(record_data_error(paths_, path, exc))
            continue
        if job.get("status") == "queued":
            queued.append((path, job))
    for path, job in queued[:max_jobs]:
        job_id = job.get("job_id") or path.stem
        claimed, reason, detail = acquire_claim(
            paths_, job_id, run_id, claim_stale_after_seconds(job),
        )
        if not claimed:
            results.append({
                "job_id": job_id,
                "status": job.get("status"),
                "skipped": True,
                "reason": reason,
                **detail,
            })
            continue
        if reason == "reclaimed":
            append_event(paths_, job_id, "reclaimed", run_id=run_id, **detail)
        try:
            results.append(run_job(workspace, path, adapter, command=command))
        finally:
            release_claim(paths_, job_id, run_id)
    return results


def select_regression(suite, tier, changed_stages):
    """只选择待执行案例；不产生 pass，也不伪造已运行结果。"""
    if tier not in TIERS:
        raise ValueError(f"tier 必须是：{sorted(TIERS)}")
    for field in ("suite_id", "baseline", "candidate", "cases"):
        if field not in suite:
            raise ValueError(f"回归套件缺字段：{field}")
    if not isinstance(suite["cases"], list) or not suite["cases"]:
        raise ValueError("回归套件 cases 必须非空")
    planned = set(plan_stages(changed_stages))
    seen = set()
    selected = []
    for case in suite["cases"]:
        case_id = case.get("case_id")
        if not case_id or case_id in seen:
            raise ValueError(f"回归案例 ID 缺失或重复：{case_id}")
        seen.add(case_id)
        mandatory = case.get("mandatory", False) is True
        related = planned & set(case.get("stages", []))
        if tier == "full" or mandatory or (tier == "related" and related):
            selected.append(case_id)
    return {
        "suite_id": suite["suite_id"],
        "baseline": suite["baseline"],
        "candidate": suite["candidate"],
        "tier": tier,
        "changed_stages": changed_stages,
        "planned_stages": sorted(planned, key=STAGES.index),
        "selected_case_ids": selected,
        "verdict": "not-run",
        "note": "这是待执行计划，不是回归通过报告；执行后必须记录实际通过与失败案例。",
    }


def workspace_status(workspace):
    root = Path(workspace) / ".essence" / "shadow" / "jobs"
    jobs = []
    if root.exists():
        for path in sorted(root.glob("*.json")):
            try:
                jobs.append(read_json(path))
            except ValueError as exc:
                jobs.append({"job_id": path.stem, "status": "data-error", "error": str(exc)})
    counts = {}
    for job in jobs:
        key = job.get("status", "unknown")
        counts[key] = counts.get(key, 0) + 1
    return {"jobs": len(jobs), "by_status": counts, "items": jobs}


def make_parser():
    parser = argparse.ArgumentParser(description="非阻塞 shadow 队列与分层回归计划")
    sub = parser.add_subparsers(dest="command", required=True)
    enqueue_parser = sub.add_parser("enqueue", help="只入队，不运行候选")
    enqueue_parser.add_argument("--workspace", required=True)
    enqueue_parser.add_argument("--job", required=True)
    run_parser = sub.add_parser("run", help="在停顿点或 CI 消费队列")
    run_parser.add_argument("--workspace", required=True)
    run_parser.add_argument("--adapter", required=True, help="显式指定的只读／隔离候选适配器")
    run_parser.add_argument("--max-jobs", type=int, default=1)
    status_parser = sub.add_parser("status", help="查看队列与执行状态")
    status_parser.add_argument("--workspace", required=True)
    plan_parser = sub.add_parser("plan-regression", help="生成 smoke/related/full 待执行计划")
    plan_parser.add_argument("--suite", required=True)
    plan_parser.add_argument("--tier", choices=sorted(TIERS), required=True)
    plan_parser.add_argument("--changed-stages", required=True, help="逗号分隔")
    return parser


def main():
    _force_safe_stdio()
    args = make_parser().parse_args()
    try:
        exit_code = 0
        if args.command == "enqueue":
            result = enqueue(args.workspace, read_json(args.job))
        elif args.command == "run":
            if not 1 <= args.max_jobs <= 20:
                raise ValueError("max-jobs 必须在 1～20 之间")
            results = run_queue(args.workspace, args.adapter, args.max_jobs)
            result = {"blocking_main_task": False, "results": results}
            if any(is_infrastructure_failure(item) for item in results):
                exit_code = 2
        elif args.command == "status":
            result = workspace_status(args.workspace)
        else:
            changed = [item.strip() for item in args.changed_stages.split(",") if item.strip()]
            result = select_regression(read_json(args.suite), args.tier, changed)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if exit_code:
            failed = [
                item.get("job_id")
                for item in result.get("results", [])
                if is_infrastructure_failure(item)
            ]
            print(json.dumps({
                "error": "shadow 存在基础设施失败（error／timeout／abandoned／数据错误）",
                "failed_job_ids": failed,
            }, ensure_ascii=False), file=sys.stderr)
        return exit_code
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
