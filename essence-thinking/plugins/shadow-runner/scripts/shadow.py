#!/usr/bin/env python3
"""非阻塞 shadow 队列、受影响阶段执行与分层回归选择。

enqueue 不执行候选；run 由调用方在停顿点或 CI 显式触发。
适配器只运行候选阶段，执行完成默认仍是 unverified，不能替代独立结果核验。
"""
import argparse
import datetime
import json
import re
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


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取 JSON：{path}：{exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON 顶层必须是对象：{path}")
    return value


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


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
    timeout = spec.get("timeout_seconds", 60)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 300:
        raise ValueError("timeout_seconds 必须是 1～300 的整数")
    job_id = spec.get("job_id") or f"shadow-{uuid.uuid4().hex[:12]}"
    if not re.fullmatch(r"[0-9A-Za-z_.-]+", job_id):
        raise ValueError("job_id 只能包含字母、数字、点、下划线和连字符")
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
        "status": "queued",
        "attempts": 0,
    }
    write_json(path, job)
    append_event(paths_, job_id, "queued", planned_stages=planned)
    return {
        "job_id": job_id,
        "status": "queued",
        "blocking": False,
        "candidate_executed": False,
        "planned_stages": planned,
        "note": "主任务无需等待；run 需在停顿点、后续调用或 CI 中显式执行。",
    }


def log_case(workspace, job, executed, outcome, observed, evidence, latency_ms):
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
    result = subprocess.run(command, text=True, capture_output=True, timeout=30)
    if result.returncode:
        return {"logged": False, "warning": result.stderr.strip() or result.stdout.strip()}
    return {"logged": True}


def run_job(workspace, job_path, adapter):
    paths_ = paths(workspace)
    job = read_json(job_path)
    job_id = job["job_id"]
    if job["status"] != "queued":
        return {"job_id": job_id, "status": job["status"], "skipped": True}
    expires = parse_time(job.get("expires_at"), "expires_at")
    if expires and expires <= utcnow():
        job["status"] = "expired"
        write_json(job_path, job)
        append_event(paths_, job_id, "expired")
        return {"job_id": job_id, "status": "expired", "candidate_executed": False}

    job["status"] = "running"
    job["attempts"] += 1
    job["started_at"] = utcnow().isoformat()
    write_json(job_path, job)
    append_event(paths_, job_id, "started", attempt=job["attempts"])

    started = time.monotonic()
    outputs = {}
    executed = []
    outcome = "unverified"
    observed = "候选阶段执行完成；尚未独立核验真实结果"
    evidence = []
    status = "completed"
    error = None

    for stage in job["planned_stages"]:
        request = {
            "job_id": job_id,
            "stage": stage,
            "candidate": job["candidate"],
            "payload": job["payload"],
            "shared_state": job["shared_state"],
            "baseline_result": job["baseline_result"],
        }
        try:
            # 相对写入被隔离到临时目录；调用方仍须保证适配器不进行绝对路径或网络副作用。
            with tempfile.TemporaryDirectory(prefix="essence-shadow-") as isolated_cwd:
                process = subprocess.run(
                    [sys.executable, str(Path(adapter).resolve()), "--stage", stage],
                    input=json.dumps(request, ensure_ascii=False), text=True,
                    capture_output=True, timeout=job["timeout_seconds"], cwd=isolated_cwd,
                )
        except subprocess.TimeoutExpired:
            status, outcome, observed = "timeout", "abandoned", f"{stage} 超时；不能据此判定候选领域失败"
            error = "adapter-timeout"
            break
        executed.append(stage)
        if process.returncode:
            status, outcome = "error", "abandoned"
            observed = f"{stage} 适配器退出码 {process.returncode}；基础设施错误不等于候选反例"
            error = (process.stderr or process.stdout).strip()[-2000:]
            break
        try:
            response = json.loads(process.stdout)
            if not isinstance(response, dict):
                raise ValueError("适配器输出必须是 JSON 对象")
        except (json.JSONDecodeError, ValueError) as exc:
            status, outcome = "error", "abandoned"
            observed = f"{stage} 适配器输出无效；不能据此判定候选失败"
            error = str(exc)
            break
        outputs[stage] = response.get("output")
        if response.get("hard_failure"):
            status, outcome = "failed", "validated-failure"
            observed = str(response.get("observed_result") or f"{stage} 触发硬性失败")
            evidence = [f"shadow 适配器硬失败：{stage}；结果文件：{job_id}.json"]
            break

    latency_ms = int((time.monotonic() - started) * 1000)
    job["status"] = status
    job["finished_at"] = utcnow().isoformat()
    write_json(job_path, job)
    result = {
        "schema_version": 1,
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
        "latency_ms": latency_ms,
        "error": error,
        "production_result": "not-observed",
        "note": "completed 只表示执行结束；支持晋升仍需另建经独立核验的 validated-success 案例。",
    }
    result_path = paths_["results"] / f"{job_id}.json"
    write_json(result_path, result)
    result["case_logging"] = log_case(
        workspace, job, executed, outcome, observed, evidence, latency_ms,
    )
    write_json(result_path, result)
    append_event(paths_, job_id, status, outcome=outcome, result=str(result_path))
    return result


def run_queue(workspace, adapter, max_jobs):
    paths_ = paths(workspace)
    queued = []
    for path in sorted(paths_["jobs"].glob("*.json")):
        job = read_json(path)
        if job.get("status") == "queued":
            queued.append(path)
    return [run_job(workspace, path, adapter) for path in queued[:max_jobs]]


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
    jobs = [read_json(path) for path in sorted(root.glob("*.json"))] if root.exists() else []
    counts = {}
    for job in jobs:
        counts[job["status"]] = counts.get(job["status"], 0) + 1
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
    args = make_parser().parse_args()
    try:
        if args.command == "enqueue":
            result = enqueue(args.workspace, read_json(args.job))
        elif args.command == "run":
            if not 1 <= args.max_jobs <= 20:
                raise ValueError("max-jobs 必须在 1～20 之间")
            result = {"blocking_main_task": False, "results": run_queue(args.workspace, args.adapter, args.max_jobs)}
        elif args.command == "status":
            result = workspace_status(args.workspace)
        else:
            changed = [item.strip() for item in args.changed_stages.split(",") if item.strip()]
            result = select_regression(read_json(args.suite), args.tier, changed)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
