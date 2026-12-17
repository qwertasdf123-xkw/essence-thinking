#!/usr/bin/env python3
"""shadow-runner 回归测试（仅标准库，无第三方依赖）。

覆盖：
- enqueue 只入队、不执行候选
- 任务级超时预算（不是每阶段预算）
- 退出码契约：基础设施失败 2，领域级硬失败与正常完成 0
- 硬失败不伪造独立证据（independent_evidence 为空，失败细节单独记字段）
- 损坏任务文件隔离，不中断其它任务
- 原子认领：同一任务只能被一个运行认领
- 崩溃遗留 running 任务回收
- Windows 保留设备名拒绝
- Python 适配器端到端运行
"""
import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1]
SCRIPT = PLUGIN_DIR / "scripts" / "shadow.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("shadow_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shadow = _load_module()


def _probe_writable(path):
    probe = Path(path) / ".write-probe"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()


def make_tempdir():
    """建一个确认可写的临时目录。

    不用 tempfile.mkdtemp()：它按 0700 建目录，而部分 Windows 主机把 0700 映射成
    「当前用户也不可写」的 ACL。先试系统临时目录，失败再退回插件目录内的 .tmp。
    """
    for parent in (tempfile.gettempdir(), str(PLUGIN_DIR / ".tmp")):
        try:
            Path(parent).mkdir(parents=True, exist_ok=True)
            path = Path(parent) / f"shadow-test-{uuid.uuid4().hex[:8]}"
            os.mkdir(path)
            _probe_writable(path)
            return str(path)
        except OSError:
            continue
    raise RuntimeError("无法创建可写临时目录")


def run_cli(*args, timeout=180):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout,
    )


OK_ADAPTER = """import json, sys
request = json.loads(sys.stdin.read() or "{}")
print(json.dumps({"output": "stage=" + str(request.get("stage"))}, ensure_ascii=False))
"""

HARD_FAILURE_ADAPTER = """import json, sys
json.loads(sys.stdin.read() or "{}")
print(json.dumps({"hard_failure": True, "observed_result": "候选触发硬性约束"}, ensure_ascii=False))
"""

FAILING_ADAPTER = """import sys
sys.stdin.read()
sys.stderr.write("adapter exploded\n")
sys.exit(3)
"""

SLOW_ADAPTER = """import json, sys, time
request = json.loads(sys.stdin.read() or "{{}}")
time.sleep({sleep})
print(json.dumps({{"output": "stage=" + str(request.get("stage"))}}, ensure_ascii=False))
"""

MARKER_ADAPTER = """import json, sys, pathlib
request = json.loads(sys.stdin.read() or "{{}}")
pathlib.Path(r"{marker}").write_text("executed:" + str(request.get("stage")), encoding="utf-8")
print(json.dumps({{"output": "ok"}}, ensure_ascii=False))
"""

BATCH_ADAPTER = '@echo off\r\necho {"output": "bat-ok"}\r\n'


class ShadowTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir()
        self.workspace = str(Path(self.tmp) / "workspace")
        Path(self.workspace).mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write_adapter(self, name, source):
        path = Path(self.tmp) / name
        path.write_text(source, encoding="utf-8")
        return str(path)

    def job_spec(self, **overrides):
        spec = {
            "task": "验证候选网络设计",
            "context": "design-context-a",
            "proposal_id": "pattern-example",
            "baseline": "v1.4.0",
            "candidate": "candidate-v1",
            "changed_stages": ["Network"],
            "expected_result": "候选输出满足预定外部验收条件",
        }
        spec.update(overrides)
        return spec

    def job_file(self, job_id):
        return Path(self.workspace) / ".essence" / "shadow" / "jobs" / f"{job_id}.json"

    def result_file(self, job_id):
        return Path(self.workspace) / ".essence" / "shadow" / "results" / f"{job_id}.json"

    def read_json(self, path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))


class EnqueueTests(ShadowTestCase):
    def test_enqueue_never_executes_candidate(self):
        marker = Path(self.tmp) / "marker.txt"
        adapter = self.write_adapter("marker_adapter.py", MARKER_ADAPTER.format(marker=str(marker)))
        result = shadow.enqueue(self.workspace, self.job_spec(job_id="job-enqueue"))
        self.assertEqual(result["status"], "queued")
        self.assertFalse(result["candidate_executed"])
        self.assertFalse(result["blocking"])
        self.assertFalse(marker.exists(), "enqueue 不得执行候选")
        self.assertEqual(self.read_json(self.job_file("job-enqueue"))["status"], "queued")
        self.assertEqual(self.read_json(self.job_file("job-enqueue"))["attempts"], 0)

    def test_enqueue_rejects_reserved_windows_names(self):
        for name in ["CON", "con", "PRN", "AUX", "NUL", "COM1", "com9", "LPT1", "lpt9", "CON.json"]:
            with self.subTest(job_id=name):
                with self.assertRaises(ValueError):
                    shadow.enqueue(self.workspace, self.job_spec(job_id=name))
        # 正常名称仍然可入队
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-ok"))
        self.assertTrue(self.job_file("job-ok").exists())


class TimeoutTests(ShadowTestCase):
    def test_timeout_is_job_budget_not_per_stage(self):
        """四个阶段共需 2.4s，任务预算 2s：必须在预算内被杀，而不是每阶段各拿 2s。"""
        adapter = self.write_adapter("slow_adapter.py", SLOW_ADAPTER.format(sleep=0.6))
        shadow.enqueue(
            self.workspace,
            self.job_spec(job_id="job-budget", changed_stages=["Stack"], timeout_seconds=2),
        )
        started = time.monotonic()
        results = shadow.run_queue(self.workspace, adapter, 1)
        elapsed = time.monotonic() - started
        result = results[0]
        self.assertEqual(result["status"], "timeout", result)
        self.assertEqual(result["outcome"], "abandoned")
        self.assertEqual(result["timeout_mode"], "job-budget")
        self.assertEqual(result["timeout_seconds"], 2)
        self.assertLess(elapsed, 2.4, "任务级预算应早于逐阶段预算触发")
        self.assertLess(len(result["executed_stages"]), 4, "预算耗尽后不得跑完所有阶段")
        self.assertGreaterEqual(len(result["executed_stages"]), 1)

    def test_explicit_per_stage_timeout_is_honoured(self):
        adapter = self.write_adapter("slow_adapter.py", SLOW_ADAPTER.format(sleep=0.2))
        shadow.enqueue(
            self.workspace,
            self.job_spec(
                job_id="job-per-stage",
                changed_stages=["Network"],
                timeout_seconds=60,
                timeout_seconds_per_stage=5,
            ),
        )
        results = shadow.run_queue(self.workspace, adapter, 1)
        result = results[0]
        self.assertEqual(result["timeout_mode"], "per-stage")
        self.assertEqual(result["timeout_seconds_per_stage"], 5)
        self.assertEqual(result["status"], "completed")


class ExitCodeTests(ShadowTestCase):
    def test_exit_code_2_on_adapter_error(self):
        adapter = self.write_adapter("fail_adapter.py", FAILING_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-error"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["results"][0]["status"], "error")
        self.assertEqual(payload["results"][0]["outcome"], "abandoned")

    def test_exit_code_0_on_domain_hard_failure(self):
        adapter = self.write_adapter("hard_adapter.py", HARD_FAILURE_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-hard"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["results"][0]["status"], "failed")
        self.assertEqual(payload["results"][0]["outcome"], "validated-failure")

    def test_exit_code_0_on_normal_completion(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-ok-run"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_exit_code_2_on_data_error(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        jobs = Path(self.workspace) / ".essence" / "shadow" / "jobs"
        jobs.mkdir(parents=True, exist_ok=True)
        (jobs / "broken.json").write_text("{not json", encoding="utf-8")
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-good"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        self.assertEqual(proc.returncode, 2, proc.stderr)


class FailureFieldTests(ShadowTestCase):
    def test_hard_failure_keeps_outcome_but_fabricates_no_evidence(self):
        adapter = self.write_adapter("hard_adapter.py", HARD_FAILURE_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-evidence"))
        results = shadow.run_queue(self.workspace, adapter, 1)
        result = results[0]
        self.assertEqual(result["outcome"], "validated-failure")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["independent_evidence"], [], "适配器自述不得充当独立证据")
        self.assertEqual(result["evidence_source"], "adapter-self-report")
        self.assertIsNotNone(result["adapter_failure"])
        self.assertEqual(result["adapter_failure"]["source"], "adapter-self-report")
        self.assertEqual(result["adapter_failure"]["stage"], "Network")
        self.assertIn("候选触发硬性约束", result["failure_detail"])
        self.assertTrue(result["observed_result"])

    def test_wiki_case_has_no_independent_evidence(self):
        adapter = self.write_adapter("hard_adapter.py", HARD_FAILURE_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-case"))
        shadow.run_queue(self.workspace, adapter, 1)
        cases = Path(self.workspace) / ".essence" / "cases.jsonl"
        self.assertTrue(cases.exists(), "案例索引应已生成")
        found = False
        for line in cases.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            case = json.loads(line)
            if case["case_id"] == "exec-job-case":
                found = True
                self.assertEqual(case["independent_evidence"], [])
                self.assertEqual(case["outcome"], "unverified")
                self.assertTrue(case["negative_checks"])
        self.assertTrue(found, "应写入 shadow 案例")


class IsolationTests(ShadowTestCase):
    def test_corrupt_job_does_not_abort_queue(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        jobs = Path(self.workspace) / ".essence" / "shadow" / "jobs"
        jobs.mkdir(parents=True, exist_ok=True)
        (jobs / "broken.json").write_text("{not json", encoding="utf-8")
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-good"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        payload = json.loads(proc.stdout)
        by_id = {item.get("job_id"): item for item in payload["results"]}
        self.assertIn("broken", by_id)
        self.assertEqual(by_id["broken"]["outcome"], "abandoned")
        self.assertIn("data-error", by_id["broken"]["error"])
        self.assertEqual(by_id["job-good"]["status"], "completed")
        self.assertEqual(by_id["job-good"]["outcome"], "unverified")
        # 损坏文件保持原样，便于人工修复
        self.assertEqual((jobs / "broken.json").read_text(encoding="utf-8"), "{not json")

    def test_status_command_survives_corrupt_job(self):
        jobs = Path(self.workspace) / ".essence" / "shadow" / "jobs"
        jobs.mkdir(parents=True, exist_ok=True)
        (jobs / "broken.json").write_text("{not json", encoding="utf-8")
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-status"))
        proc = run_cli("status", "--workspace", self.workspace)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["by_status"].get("data-error"), 1)
        self.assertEqual(payload["by_status"].get("queued"), 1)


class ClaimTests(ShadowTestCase):
    def test_claim_is_exclusive(self):
        paths_ = shadow.paths(self.workspace)
        first = shadow.acquire_claim(paths_, "job-claim", "run-a", 60)
        second = shadow.acquire_claim(paths_, "job-claim", "run-b", 60)
        self.assertTrue(first[0], first)
        self.assertEqual(first[1], "claimed")
        self.assertFalse(second[0], second)
        self.assertEqual(second[1], "claimed-by-other-run")

    def test_only_one_concurrent_claim_wins(self):
        paths_ = shadow.paths(self.workspace)
        outcomes = []
        barrier = threading.Barrier(4)

        def worker(index):
            barrier.wait()
            outcomes.append(shadow.acquire_claim(paths_, "job-race", f"run-{index}", 60))

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        winners = [item for item in outcomes if item[0]]
        self.assertEqual(len(winners), 1, outcomes)

    def test_claimed_job_is_skipped(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-busy"))
        paths_ = shadow.paths(self.workspace)
        shadow.write_claim(shadow.claim_path(paths_, "job-busy"), "job-busy", "other-run")
        results = shadow.run_queue(self.workspace, adapter, 1)
        self.assertTrue(results[0]["skipped"])
        self.assertEqual(results[0]["reason"], "claimed-by-other-run")
        self.assertEqual(self.read_json(self.job_file("job-busy"))["status"], "queued")

    def test_stale_claim_is_reclaimed_and_logged(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-stale"))
        paths_ = shadow.paths(self.workspace)
        old = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)
        shadow.claim_path(paths_, "job-stale").write_text(
            json.dumps({
                "job_id": "job-stale", "run_id": "dead-run",
                "claimed_at": old.isoformat(), "pid": 1,
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        results = shadow.run_queue(self.workspace, adapter, 1)
        self.assertEqual(results[0]["status"], "completed")
        events = (Path(self.workspace) / ".essence" / "shadow" / "events.jsonl")
        self.assertIn("reclaimed", events.read_text(encoding="utf-8"))


class RecoveryTests(ShadowTestCase):
    def test_crashed_running_job_is_reclaimed(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-crash", timeout_seconds=5))
        job = self.read_json(self.job_file("job-crash"))
        old = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)
        job["status"] = "running"
        job["attempts"] = 3
        job["started_at"] = old.isoformat()
        self.job_file("job-crash").write_text(
            json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        paths_ = shadow.paths(self.workspace)
        shadow.claim_path(paths_, "job-crash").write_text(
            json.dumps({
                "job_id": "job-crash", "run_id": "dead-run",
                "claimed_at": old.isoformat(), "pid": 1,
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        results = shadow.run_queue(self.workspace, adapter, 1)
        recovered = [item for item in results if item.get("recovered")]
        self.assertEqual(len(recovered), 1, results)
        self.assertEqual(recovered[0]["status"], "timeout")
        self.assertEqual(recovered[0]["outcome"], "abandoned")
        self.assertEqual(recovered[0]["attempts"], 3)
        self.assertEqual(recovered[0]["failure_detail"], "timeout-crashed")
        events = (Path(self.workspace) / ".essence" / "shadow" / "events.jsonl")
        self.assertIn("timeout-crashed", events.read_text(encoding="utf-8"))
        # 回收后任务不再是 running
        self.assertEqual(self.read_json(self.job_file("job-crash"))["status"], "timeout")

    def test_attempts_increment_on_each_claim(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-attempts"))
        shadow.run_queue(self.workspace, adapter, 1)
        self.assertEqual(self.read_json(self.job_file("job-attempts"))["attempts"], 1)


class AdapterTests(ShadowTestCase):
    def test_python_adapter_uses_current_interpreter(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        command = shadow.adapter_command(adapter)
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1], str(Path(adapter).resolve()))

    def test_non_python_adapter_is_executed_directly(self):
        adapter = self.write_adapter("adapter.bin", "not-executable")
        self.assertEqual(shadow.adapter_command(adapter), [str(Path(adapter).resolve())])

    def test_missing_adapter_is_rejected_before_claiming(self):
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-noadapter"))
        with self.assertRaises(ValueError):
            shadow.run_queue(self.workspace, str(Path(self.tmp) / "missing.py"), 1)
        self.assertEqual(self.read_json(self.job_file("job-noadapter"))["status"], "queued")

    def test_python_adapter_end_to_end(self):
        adapter = self.write_adapter("ok_adapter.py", OK_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-e2e"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        item = payload["results"][0]
        self.assertEqual(item["status"], "completed")
        self.assertEqual(item["outcome"], "unverified")
        self.assertEqual(item["executed_stages"], ["Network", "Consolidate"])
        self.assertEqual(item["independent_evidence"], [])
        self.assertEqual(item["production_result"], "not-observed")
        self.assertTrue(self.result_file("job-e2e").exists())

    @unittest.skipUnless(os.name == "nt", "Windows 专用：.bat 适配器")
    def test_windows_batch_adapter_runs(self):
        adapter = self.write_adapter("adapter.bat", BATCH_ADAPTER)
        shadow.enqueue(self.workspace, self.job_spec(job_id="job-bat"))
        proc = run_cli("run", "--workspace", self.workspace, "--adapter", adapter)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        item = json.loads(proc.stdout)["results"][0]
        self.assertEqual(item["status"], "completed")
        self.assertEqual(item["outputs"]["Network"], "bat-ok")


if __name__ == "__main__":
    unittest.main()
