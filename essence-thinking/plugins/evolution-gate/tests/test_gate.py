"""evolution-gate 门禁测试：统计原语、统计门禁与 nonbehavioral 绕过回归。

运行方式：python -m unittest discover -s plugins/evolution-gate/tests -v
"""
import contextlib
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import unittest
import uuid

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = PLUGIN_DIR / "scripts" / "gate.py"


@contextlib.contextmanager
def temp_workspace():
    """测试用临时目录：建在工作区内且用默认权限。

    本机沙箱拒绝写入系统 Temp 目录，也拒绝在 0700 权限的新目录里再建子目录，
    因此不能使用 tempfile.mkdtemp。
    """
    path = PLUGIN_DIR / f"_tmp-gate-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _load_gate():
    spec = importlib.util.spec_from_file_location("evolution_gate", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load_gate()


def make_case(case_id, context, task, outcome="validated-success", mode="shadow",
              production="not-observed", negative_checks=None, evidence=None,
              expected=None):
    return {
        "case_id": case_id,
        "context": context,
        "mode": mode,
        "process_verdict": "PASS",
        "outcome": outcome,
        "expected_result": expected if expected is not None else "完成既定任务",
        "observed_result": "实际观察与预期一致",
        "independent_evidence": evidence if evidence is not None else ["自动化测试通过"],
        "negative_checks": list(negative_checks or []),
        "production_result": production,
        "task": task,
    }


def make_proposal(kind="pattern", state="candidate", support=None, negative=None,
                  counterexamples=None, resolutions=None, target="patterns.md#example"):
    return {
        "proposal_id": "proposal-test",
        "kind": kind,
        "state": state,
        "target": target,
        "scope": "明确适用边界",
        "support_case_ids": list(support or []),
        "negative_case_ids": list(negative or []),
        "counterexample_case_ids": list(counterexamples or []),
        "counterexample_resolutions": dict(resolutions or {}),
        "expected_effect": "减少假阳性",
        "guardrail_metrics": ["task_success"],
        "rollback_to": "v1.2.1",
    }


def make_regression(passed, failed=None, tier="full", verdict="pass", metrics=None,
                    selected=None, suite_id="suite-test", baseline="v1.2.1",
                    candidate="v1.3.0", gate_policy=None, **extra):
    passed = list(passed)
    failed = list(failed or [])
    regression = {
        "suite_id": suite_id,
        "baseline": baseline,
        "candidate": candidate,
        "tier": tier,
        "verdict": verdict,
        "selected_case_ids": list(selected) if selected is not None else passed + failed,
        "passed_case_ids": passed,
        "failed_case_ids": failed,
        "metrics": dict(metrics) if metrics is not None else {"task_success": 0.95, "false_positive": 0.0},
    }
    if gate_policy is not None:
        regression["gate_policy"] = gate_policy
    regression.update(extra)
    return regression


def compliant_cases():
    """3 个支持案例（2 个 context、3 个来源组）+ 1 个负例 + 1 个生产成功。"""
    cases = {
        "s1": make_case("s1", "ctx-a", "解析器 空指针 修复"),
        "s2": make_case("s2", "ctx-b", "报表 生成 校验", production="success"),
        "s3": make_case("s3", "ctx-a", "日志 检索 加速"),
        "n1": make_case("n1", "ctx-a", "误触发 不响应", negative_checks=["不应触发路由"]),
    }
    return cases


class StatisticPrimitiveTest(unittest.TestCase):
    def test_wilson_lower_bound_known_values(self):
        self.assertAlmostEqual(gate.wilson_lower_bound(3, 3), 0.438, delta=0.002)
        self.assertAlmostEqual(gate.wilson_lower_bound(0, 3), 0.0, delta=1e-9)
        self.assertAlmostEqual(gate.wilson_lower_bound(0, 0), 0.0, delta=1e-9)
        # 1/3 的 Wilson 下界必须为正：门禁不能只看计数。
        self.assertGreater(gate.wilson_lower_bound(1, 3), 0.0)
        self.assertLess(gate.wilson_lower_bound(1, 3), gate.wilson_lower_bound(2, 3))

    def test_exact_mcnemar_known_values(self):
        self.assertEqual(gate.exact_mcnemar_p(0, 0), 1.0)
        self.assertAlmostEqual(gate.exact_mcnemar_p(3, 0), 0.125, delta=1e-12)
        # 明显不显著：b = c = 2 时 p = 11/16。
        self.assertAlmostEqual(gate.exact_mcnemar_p(2, 2), 0.6875, delta=1e-12)
        self.assertGreater(gate.exact_mcnemar_p(2, 2), 0.05)

    def test_origin_key_collapses_same_task(self):
        first = make_case("c1", "ctx-a", "修复 解析器 空指针 2024-01-02")
        second = make_case("c2", "ctx-b", "修复 解析器 空指针 2024-03-11 run-3")
        other = make_case("c3", "ctx-c", "报表 生成 校验")
        self.assertEqual(gate.origin_key(first), gate.origin_key(second))
        self.assertNotEqual(gate.origin_key(first), gate.origin_key(other))


class GatePolicyTest(unittest.TestCase):
    def test_policy_precedence(self):
        regression = make_regression([], gate_policy={"min_support_n": 5})
        policy = {"gate": {"min_support_n": 7, "p_min": 0.5}}
        resolved, sources = gate.resolve_gate_policy(regression, policy)
        self.assertEqual(resolved["min_support_n"], 5)
        self.assertEqual(resolved["p_min"], 0.5)
        self.assertEqual(sources["min_support_n"], "regression-report")
        self.assertEqual(sources["p_min"], "delegated-policy")

    def test_default_policy(self):
        resolved, _ = gate.resolve_gate_policy(make_regression([]), None)
        self.assertEqual(resolved["min_support_n"], 3)
        self.assertEqual(resolved["p_min"], 0.30)
        self.assertEqual(resolved["min_contexts"], 2)
        self.assertEqual(resolved["min_negative_cases"], 1)
        self.assertTrue(resolved["require_production_success"])
        self.assertEqual(resolved["min_resolution_rate"], 1.0)
        self.assertEqual(resolved["z"], 1.96)
        self.assertEqual(resolved["alpha"], 0.05)
        self.assertFalse(resolved["allow_net_improvement"])
        self.assertIsNone(resolved["min_score"])

    def test_guardrail_pass_and_fail(self):
        gate_policy = {"guardrails": [
            {"metric": "false_positive", "op": "<=", "value": 0.05},
            {"metric": "task_success", "op": ">=", "value": 0.9},
        ]}
        ok, reasons = gate.evaluate_guardrails(
            {"false_positive": 0.0, "task_success": 0.95}, gate_policy)
        self.assertTrue(ok)
        self.assertEqual(reasons, [])
        ok, reasons = gate.evaluate_guardrails(
            {"false_positive": 0.4, "task_success": 0.95}, gate_policy)
        self.assertFalse(ok)
        self.assertTrue(any("false_positive" in reason for reason in reasons))
        # 未声明 guardrails 时退化为“指标存在且非空”。
        ok, reasons = gate.evaluate_guardrails({}, {})
        self.assertFalse(ok)
        ok, reasons = gate.evaluate_guardrails({"task_success": 1.0}, {})
        self.assertTrue(ok)


class NonbehavioralBypassTest(unittest.TestCase):
    """nonbehavioral 旧分支在证据检查与授权检查之前返回，且绕过 full 回归要求。"""

    def bypass_inputs(self):
        proposal = make_proposal(kind="nonbehavioral", support=[], negative=[])
        regression = make_regression([], tier="smoke")
        return proposal, {}, regression

    def test_bypass_is_closed(self):
        proposal, cases, regression = self.bypass_inputs()
        result = gate.evaluate(proposal, cases, regression, human_approved=False)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["recommended_state"], proposal["state"])
        self.assertFalse(result["auto_apply_allowed"])
        self.assertTrue(result["human_approval_required"])
        self.assertEqual(result["approval_source"], "not-required")
        joined = " | ".join(result["reasons"])
        self.assertIn("支持案例数量不足", joined)
        self.assertIn("full 回归", joined)
        self.assertIn("需要用户明确批准或有效的事前委托策略", joined)

    def test_bypass_closed_cli_exit_code(self):
        proposal, _cases, regression = self.bypass_inputs()
        with temp_workspace() as tmp:
            proposal_path = pathlib.Path(tmp) / "proposal.json"
            cases_path = pathlib.Path(tmp) / "cases.jsonl"
            regression_path = pathlib.Path(tmp) / "regression.json"
            proposal_path.write_text(json.dumps(proposal, ensure_ascii=False), encoding="utf-8")
            cases_path.write_text("", encoding="utf-8")
            regression_path.write_text(json.dumps(regression, ensure_ascii=False), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "evaluate",
                 "--proposal", str(proposal_path),
                 "--cases", str(cases_path),
                 "--regression", str(regression_path)],
                capture_output=True,
            )
        payload = json.loads(completed.stdout.decode("utf-8"))
        self.assertEqual(completed.returncode, 2, completed.stderr.decode("utf-8", "replace"))
        self.assertFalse(payload["eligible"])
        self.assertTrue(payload["human_approval_required"])

    def test_nonbehavioral_with_full_evidence_is_eligible(self):
        cases = compliant_cases()
        proposal = make_proposal(kind="nonbehavioral", support=["s1", "s2", "s3"], negative=[])
        regression = make_regression(["s1", "s2", "s3"], tier="full")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertTrue(result["eligible"], result["reasons"])
        self.assertEqual(result["recommended_state"], "active")
        self.assertEqual(result["approval_source"], "explicit-user")
        self.assertTrue(result["human_approval_required"])
        self.assertIn("evidence_summary", result)
        self.assertIn("evidence_score", result)
        self.assertIn("experiment_allowed", result)


class CompliantProposalTest(unittest.TestCase):
    def test_compliant_proposal_is_eligible(self):
        cases = compliant_cases()
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="full")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertTrue(result["eligible"], result["reasons"])
        self.assertEqual(result["recommended_state"], "shadow")
        self.assertTrue(result["experiment_allowed"])
        self.assertEqual(result["evidence_summary"]["support_cases"], 3)
        self.assertEqual(result["evidence_summary"]["independent_contexts"], 2)
        self.assertGreaterEqual(result["evidence_summary"]["independent_origins"], 2)
        self.assertTrue(result["evidence_summary"]["production_success_observed"])
        self.assertGreaterEqual(result["evidence_score"]["score"], 70)

    def test_same_origin_cases_do_not_count_as_independent(self):
        cases = {
            "s1": make_case("s1", "ctx-a", "修复 解析器 空指针 2024-01-02"),
            "s2": make_case("s2", "ctx-a", "修复 解析器 空指针 2024-03-11"),
            "s3": make_case("s3", "ctx-a", "修复 解析器 空指针 run-3"),
            "n1": make_case("n1", "ctx-a", "误触发 不响应", negative_checks=["不应触发路由"]),
        }
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="full")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        joined = " | ".join(result["reasons"])
        self.assertIn("独立来源不足", joined)
        self.assertEqual(result["evidence_summary"]["independent_contexts"], 1)
        self.assertEqual(result["evidence_summary"]["independent_origins"], 1)

    def test_counterexample_resolution_rate_is_numeric(self):
        cases = compliant_cases()
        cases["old"] = make_case("old", "ctx-a", "旧结论 已被证伪", outcome="validated-failure",
                                 evidence=["回归日志显示失败"])
        cases["fix"] = make_case("fix", "ctx-a", "新结论 已验证", negative_checks=["不应触发路由"])
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"],
                                 counterexamples=["old"], resolutions={"old": "fix"})
        regression = make_regression(["s1", "s2", "s3", "n1", "fix"], tier="full")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertTrue(result["eligible"], result["reasons"])
        self.assertEqual(result["evidence_summary"]["counterexample_resolution_rate"], 1.0)
        self.assertEqual(result["evidence_summary"]["resolved_counterexamples"], 1)

        proposal2 = make_proposal(support=["s1", "s2", "s3"], negative=["n1"],
                                  counterexamples=["old"], resolutions={})
        result2 = gate.evaluate(proposal2, cases, regression, human_approved=True)
        self.assertFalse(result2["eligible"])
        joined = " | ".join(result2["reasons"])
        self.assertIn("反例解决率 0/1 = 0.00 < 1.00", joined)


class RegressionRuleTest(unittest.TestCase):
    def test_tier_not_full_blocks_canary(self):
        cases = compliant_cases()
        proposal = make_proposal(state="shadow", support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="related")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        joined = " | ".join(result["reasons"])
        self.assertIn("必须使用 full 回归", joined)

    def test_selected_case_ids_mismatch_is_reported(self):
        cases = compliant_cases()
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="full", selected=["s1"])
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        joined = " | ".join(result["reasons"])
        self.assertIn("selected_case_ids", joined)

    def test_legacy_tier_cannot_silently_skip_consistency_check(self):
        cases = compliant_cases()
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="legacy", selected=None)
        del regression["selected_case_ids"]
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        joined = " | ".join(result["reasons"])
        self.assertIn("缺少 selected_case_ids", joined)

    def test_paired_test_is_skipped_with_a_note(self):
        cases = compliant_cases()
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="full")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["paired_test"]["available"])
        self.assertIsNone(result["paired_test"]["p_value"])
        self.assertTrue(any("配对" in note for note in result["notes"]))


class PairedComparisonTest(unittest.TestCase):
    def build(self, gate_policy):
        cases = compliant_cases()
        for index in range(1, 11):
            cases[f"f{index}"] = make_case(f"f{index}", "ctx-fix", f"修复项 {index} 回归通过")
        cases["x1"] = make_case("x1", "ctx-old", "长期失败项 未修复")
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        passed = ["s1", "s2", "s3", "n1"] + [f"f{index}" for index in range(1, 11)]
        regression = make_regression(
            passed, failed=["x1"], tier="full", gate_policy=gate_policy,
            baseline_passed_case_ids=["s1", "s2", "s3", "n1"],
            baseline_failed_case_ids=[f"f{index}" for index in range(1, 11)] + ["x1"],
        )
        return proposal, cases, regression

    def test_default_blocks_any_failed_case(self):
        proposal, cases, regression = self.build({})
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        self.assertIn("回归仍有失败案例", " | ".join(result["reasons"]))
        self.assertTrue(result["paired_test"]["available"])
        self.assertEqual(result["paired_test"]["b"], 10)
        self.assertEqual(result["paired_test"]["c"], 0)

    def test_net_improvement_tolerates_failed_case_when_significant(self):
        proposal, cases, regression = self.build({"allow_net_improvement": True})
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertTrue(result["eligible"], result["reasons"])
        self.assertEqual(result["paired_test"]["tolerance"], "net-improvement")
        self.assertLessEqual(result["paired_test"]["p_value"], result["paired_test"]["alpha"])

    def test_net_improvement_rejects_when_not_significant(self):
        proposal, cases, regression = self.build({"allow_net_improvement": True})
        # 基线通过 1 例但候选失败（c=1），基线失败 1 例但候选通过（b=1）：
        # p = P(X <= 1 | n = 2) = 0.75，远大于 alpha，净改进不成立。
        regression["baseline_passed_case_ids"] = ["s1", "s2", "s3", "n1", "x1"]
        regression["baseline_failed_case_ids"] = ["f1"]
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        joined = " | ".join(result["reasons"])
        self.assertIn("净改进统计检验未通过", joined)


class ScoreAndOutputTest(unittest.TestCase):
    def test_min_score_is_enforced(self):
        cases = compliant_cases()
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="related",
                                     gate_policy={"min_score": 100})
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        self.assertFalse(result["eligible"])
        joined = " | ".join(result["reasons"])
        self.assertIn("证据评分不足", joined)

    def test_output_schema_keeps_legacy_keys(self):
        cases = compliant_cases()
        proposal = make_proposal(support=["s1", "s2", "s3"], negative=["n1"])
        regression = make_regression(["s1", "s2", "s3", "n1"], tier="full")
        result = gate.evaluate(proposal, cases, regression, human_approved=True)
        for key in ("eligible", "proposal_id", "current_state", "recommended_state",
                    "auto_apply_allowed", "experiment_allowed", "approval_source",
                    "human_approval_required", "reasons", "evidence_summary", "note"):
            self.assertIn(key, result)
        for key in ("support_cases", "independent_contexts", "negative_cases",
                    "known_counterexamples", "production_success_observed",
                    "regression_tier", "regression_selected_cases"):
            self.assertIn(key, result["evidence_summary"])
        score = result["evidence_score"]
        self.assertGreaterEqual(score["score"], 0)
        self.assertLessEqual(score["score"], 100)
        for name in ("sample_adequacy", "statistical_confidence", "context_diversity",
                     "counterexample_coverage", "regression_tier",
                     "evidence_completeness", "authorization"):
            self.assertIn(name, score["components"])
            self.assertIn("weight", score["components"][name])
            self.assertIn("detail", score["components"][name])


class RecordRegressionTest(unittest.TestCase):
    def regression_payload(self, suite_id="suite-test"):
        return {
            "suite_id": suite_id,
            "baseline": "v1.2.1",
            "candidate": "v1.3.0",
            "tier": "full",
            "selected_case_ids": ["s1"],
            "verdict": "pass",
            "passed_case_ids": ["s1"],
            "failed_case_ids": [],
            "metrics": {"task_success": 1.0},
        }

    def test_record_regression_never_overwrites_history(self):
        with temp_workspace() as tmp:
            first = gate.record_regression(self.regression_payload(), tmp)
            first_text = first.read_text(encoding="utf-8")
            second = gate.record_regression(self.regression_payload(), tmp)
            self.assertNotEqual(first, second)
            self.assertTrue(first.exists())
            self.assertEqual(first_text, first.read_text(encoding="utf-8"))

    def test_record_regression_handles_windows_reserved_name(self):
        with temp_workspace() as tmp:
            path = gate.record_regression(self.regression_payload("CON"), tmp)
            self.assertTrue(path.exists())
            self.assertNotIn(":", path.name)

    def test_is_reserved_windows_name(self):
        self.assertTrue(gate.is_reserved_windows_name("CON"))
        self.assertTrue(gate.is_reserved_windows_name("con.md"))
        self.assertTrue(gate.is_reserved_windows_name("LPT1"))
        self.assertTrue(gate.is_reserved_windows_name("x-COM3"))
        self.assertFalse(gate.is_reserved_windows_name("console"))
        self.assertFalse(gate.is_reserved_windows_name("suite-1"))


if __name__ == "__main__":
    unittest.main()
