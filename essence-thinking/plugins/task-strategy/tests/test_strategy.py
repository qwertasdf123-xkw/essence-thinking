#!/usr/bin/env python3
"""task-strategy 契约编译器的回归测试。

运行：python -m unittest discover -s plugins/task-strategy/tests -v
"""
import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent
SCRIPT = PLUGIN_DIR / "scripts" / "strategy.py"
STRATEGY_DIR = PLUGIN_DIR / "strategies"


def load_module():
    spec = importlib.util.spec_from_file_location("task_strategy_strategy", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


strategy = load_module()


SCRATCH_ROOT = PLUGIN_DIR / "tests" / ".tmp"
SEQUENCE = itertools.count(1)


@contextlib.contextmanager
def temp_dir():
    """工作区内的一次性目录：平台临时目录与被 hook 的 mkdtemp 在本机都不可写。"""
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    path = SCRATCH_ROOT / f"case-{os.getpid()}-{next(SEQUENCE)}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def tearDownModule():
    shutil.rmtree(SCRATCH_ROOT, ignore_errors=True)


def run_main(argv):
    """在进程内跑一次 main，返回 (exit code, stdout, stderr)。"""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = strategy.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def compile_contract(argv):
    code, out, err = run_main(argv)
    assert code == 0, f"编译失败：{code}｜{err}"
    return json.loads(out)


DIAGNOSIS_TASK = "服务启动后偶发报错，日志里有堆栈，需要定位根因并修复"
ALGORITHM_TASK = "求最优解，状态空间太大，考虑动态规划和剪枝"


class ScoreOrderingTests(unittest.TestCase):
    def setUp(self):
        self.strategies = strategy.load_all_strategies()

    def test_diagnosis_task_ranks_diagnosis_first(self):
        ranked = strategy.score_scenes(DIAGNOSIS_TASK, self.strategies)
        names = [item["scene"] for item in ranked]
        self.assertEqual(names[0], "diagnosis")
        self.assertLess(names.index("diagnosis"), names.index("learning"))
        self.assertLess(names.index("diagnosis"), names.index("analysis"))

    def test_algorithm_task_ranks_algorithm_above_learning(self):
        ranked = strategy.score_scenes(ALGORITHM_TASK, self.strategies)
        names = [item["scene"] for item in ranked]
        self.assertEqual(names[0], "algorithm")
        self.assertLess(names.index("algorithm"), names.index("learning"))

    def test_learning_task_ranks_learning_first(self):
        ranked = strategy.score_scenes("想系统学习状态机的原理，讲清楚前置概念", self.strategies)
        self.assertEqual(ranked[0]["scene"], "learning")

    def test_ties_break_by_scene_name(self):
        ranked = strategy.score_scenes("zzzz", self.strategies)
        self.assertEqual([item["scene"] for item in ranked], sorted(self.strategies))

    def test_anti_signal_lowers_score(self):
        stripped = {}
        for name, data in self.strategies.items():
            clone = dict(data)
            clone.pop("anti_signals", None)
            stripped[name] = clone
        with_anti = strategy.score_scenes("报错 复盘", self.strategies)
        without = strategy.score_scenes("报错 复盘", stripped)
        diagnosis_with = next(item for item in with_anti if item["scene"] == "diagnosis")
        diagnosis_without = next(item for item in without if item["scene"] == "diagnosis")
        self.assertLess(diagnosis_with["raw"], diagnosis_without["raw"])

    def test_score_is_normalised_and_bounded(self):
        for item in strategy.score_scenes(DIAGNOSIS_TASK, self.strategies):
            self.assertGreaterEqual(item["score"], 0.0)
            self.assertLessEqual(item["score"], 1.0)


class ConfidenceTests(unittest.TestCase):
    def test_computed_confidence_when_flag_missing(self):
        contract = compile_contract(["--task", DIAGNOSIS_TASK])
        self.assertEqual(contract["scene"]["confidence_source"], "computed")
        self.assertEqual(contract["scene"]["confidence"], "high")
        self.assertEqual(contract["scene"]["scene_source"], "computed")
        self.assertEqual(contract["scene"]["primary"], "diagnosis")

    def test_provided_confidence_is_marked_provided(self):
        contract = compile_contract(["--task", DIAGNOSIS_TASK, "--confidence", "medium"])
        self.assertEqual(contract["scene"]["confidence_source"], "provided")
        self.assertEqual(contract["scene"]["confidence"], "medium")

    def test_low_confidence_degrades_consistently(self):
        contract = compile_contract(["--task", DIAGNOSIS_TASK, "--confidence", "low"])
        self.assertTrue(contract["clarification_required"])
        self.assertEqual(contract["essence_path"], ["Explore", "Strip"])
        self.assertEqual(contract["wiki_view"]["max_level"], "L0")
        self.assertEqual(contract["verification"]["profile"], "clarification-first")
        self.assertEqual(len(contract["retrieval"]["strategy"]), 1)

    def test_missing_confidence_without_signal_fails_loudly(self):
        code, _, err = run_main(["--task", "zzzz"])
        self.assertEqual(code, 2)
        self.assertIn("--scene", err)
        self.assertIn("--confidence", err)

    def test_confidence_not_silently_low_without_flag(self):
        contract = compile_contract(["--task", DIAGNOSIS_TASK])
        self.assertNotEqual(contract["scene"]["confidence"], "low")
        self.assertEqual(contract["scene"]["confidence_source"], "computed")


class ExitCodeTests(unittest.TestCase):
    def test_unknown_scene_exits_2(self):
        code, _, err = run_main(["--task", DIAGNOSIS_TASK, "--scene", "nope"])
        self.assertEqual(code, 2)
        self.assertIn("未知场景", err)
        self.assertNotIn("Traceback", err)

    def test_malformed_strategy_json_exits_2_not_traceback(self):
        with temp_dir() as tmp:
            broken = Path(tmp) / "broken.json"
            broken.write_text("{ this is not json", encoding="utf-8")
            original = strategy.STRATEGY_DIR
            strategy.STRATEGY_DIR = Path(tmp)
            try:
                code, _, err = run_main(["--list"])
                self.assertEqual(code, 2)
                self.assertNotIn("Traceback", err)
                code, _, err = run_main(["--task", DIAGNOSIS_TASK])
                self.assertEqual(code, 2)
                self.assertNotIn("Traceback", err)
            finally:
                strategy.STRATEGY_DIR = original

    def test_missing_task_exits_2(self):
        code, _, err = run_main(["--scene", "diagnosis"])
        self.assertEqual(code, 2)
        self.assertIn("--task", err)


class ContractValidationTests(unittest.TestCase):
    def setUp(self):
        self.contract = compile_contract(["--task", DIAGNOSIS_TASK])

    def test_unknown_top_level_key_rejected(self):
        broken = dict(self.contract)
        broken["mystery"] = 1
        with self.assertRaises(ValueError) as ctx:
            strategy.validate_contract(broken)
        self.assertIn("未知顶层字段", str(ctx.exception))

    def test_budget_is_required(self):
        broken = dict(self.contract)
        broken.pop("budget")
        with self.assertRaises(ValueError) as ctx:
            strategy.validate_contract(broken)
        self.assertIn("budget", str(ctx.exception))

    def test_budget_must_declare_profile(self):
        broken = dict(self.contract)
        broken["budget"] = {}
        with self.assertRaises(ValueError):
            strategy.validate_contract(broken)

    def test_confidence_must_be_valid(self):
        broken = dict(self.contract)
        broken["scene"] = dict(broken["scene"])
        broken["scene"]["confidence"] = "maybe"
        with self.assertRaises(ValueError):
            strategy.validate_contract(broken)

    def test_provenance_required_for_generated_contract(self):
        broken = dict(self.contract)
        broken.pop("strategies_sha256")
        with self.assertRaises(ValueError) as ctx:
            strategy.validate_contract(broken, strict_provenance=True)
        self.assertIn("来源字段", str(ctx.exception))


class ProvenanceTests(unittest.TestCase):
    def test_provenance_present_and_stable(self):
        first = compile_contract(["--task", DIAGNOSIS_TASK, "--scene", "diagnosis", "--rationale", "x"])
        second = compile_contract(["--task", DIAGNOSIS_TASK, "--scene", "diagnosis", "--rationale", "x"])
        for contract in (first, second):
            self.assertEqual(contract["schema_version"], 2)
            self.assertEqual(contract["strategy_version"], strategy.skill_version())
            self.assertIn("strategy.py", contract["generated_by"])
            self.assertGreater(contract["estimated_tokens"], 0)
            self.assertIn("diagnosis", contract["strategies_sha256"])
        self.assertEqual(first["strategies_sha256"], second["strategies_sha256"])
        digest = hashlib.sha256((STRATEGY_DIR / "diagnosis.json").read_bytes()).hexdigest()
        self.assertEqual(first["strategies_sha256"]["diagnosis"], digest)

    def test_estimated_tokens_matches_contract_body(self):
        contract = compile_contract(["--task", DIAGNOSIS_TASK])
        payload = dict(contract)
        payload.pop("estimated_tokens")
        expected = strategy.estimate_tokens(json.dumps(payload, ensure_ascii=False, indent=2))
        self.assertLessEqual(abs(contract["estimated_tokens"] - expected), 4)


class MergeSemanticsTests(unittest.TestCase):
    def test_merge_unions_secondary_evidence_and_takes_strongest_profile(self):
        contract = compile_contract([
            "--task", "设计一个可扩展的架构并调研现有模式",
            "--scene", "design", "--secondary", "research",
            "--confidence", "high", "--rationale", "x",
        ])
        evidence = contract["verification"]["required_evidence"]
        self.assertIn("类比依据", evidence)
        self.assertIn("当前来源", evidence)
        self.assertEqual(contract["verification"]["profile"], "full-red-team")
        self.assertIn("Explore", contract["essence_path"])
        self.assertIn("Consolidate", contract["essence_path"])
        self.assertEqual(contract["essence_path"],
                         [stage for stage in strategy.ESSENCE_ORDER if stage in contract["essence_path"]])


class SecondarySceneTests(unittest.TestCase):
    def test_secondary_is_deduplicated(self):
        contract = compile_contract([
            "--task", "设计一个可扩展的架构并调研现有模式",
            "--scene", "design", "--secondary", "research", "research", "design",
            "--confidence", "high", "--rationale", "x",
        ])
        self.assertEqual(contract["scene"]["secondary"], ["research"])

    def test_empty_secondary_inherits_previous(self):
        with temp_dir() as tmp:
            first = Path(tmp) / "route.json"
            code, _, err = run_main([
                "--task", "设计一个可扩展的架构并调研现有模式",
                "--scene", "design", "--secondary", "research",
                "--confidence", "high", "--rationale", "x", "--out", str(first),
            ])
            self.assertEqual(code, 0, err)
            code, out, err = run_main([
                "--contract", str(first), "--scene", "diagnosis",
                "--confidence", "high", "--reason", "新证据", "--secondary",
            ])
            self.assertEqual(code, 0, err)
            contract = json.loads(out)
            self.assertEqual(contract["scene"]["secondary"], ["research"])

    def test_clear_secondary_drops_inherited(self):
        with temp_dir() as tmp:
            first = Path(tmp) / "route.json"
            run_main([
                "--task", "设计一个可扩展的架构并调研现有模式",
                "--scene", "design", "--secondary", "research",
                "--confidence", "high", "--rationale", "x", "--out", str(first),
            ])
            code, out, err = run_main([
                "--contract", str(first), "--scene", "diagnosis",
                "--confidence", "high", "--reason", "新证据", "--clear-secondary",
            ])
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["scene"]["secondary"], [])


class CalibrationTests(unittest.TestCase):
    SHORT_PATH = ["Explore", "Strip", "Stack", "Network", "Consolidate"]

    def write_cases(self, path, records):
        path.write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records),
            encoding="utf-8",
        )

    def success_cases(self, count, scene="diagnosis"):
        return [{
            "schema_version": 2,
            "case_id": f"case-{index}",
            "scene": scene,
            "task": DIAGNOSIS_TASK,
            "outcome": "validated-success",
            "stages": list(self.SHORT_PATH),
        } for index in range(count)]

    def test_calibration_shortens_essence_path(self):
        with temp_dir() as tmp:
            cases = Path(tmp) / "cases.jsonl"
            self.write_cases(cases, self.success_cases(8))
            contract = compile_contract([
                "--task", DIAGNOSIS_TASK, "--scene", "diagnosis",
                "--confidence", "high", "--rationale", "x",
                "--calibrate", "--cases", str(cases),
            ])
            self.assertNotIn("Evolve", contract["essence_path"])
            self.assertEqual(contract["essence_path"], self.SHORT_PATH)
            stats = contract["calibration"]["scenes"]["diagnosis"]
            self.assertEqual(stats["n"], 8)
            self.assertEqual(stats["successes"], 8)
            self.assertGreaterEqual(stats["wilson_lower"], 0.6)
            self.assertTrue(stats["applied"])

    def test_calibration_falls_back_when_evidence_weak(self):
        with temp_dir() as tmp:
            cases = Path(tmp) / "cases.jsonl"
            records = self.success_cases(4)
            for index in range(4):
                failed = dict(records[0])
                failed["case_id"] = f"fail-{index}"
                failed["outcome"] = "validated-failure"
                records.append(failed)
            self.write_cases(cases, records)
            contract = compile_contract([
                "--task", DIAGNOSIS_TASK, "--scene", "diagnosis",
                "--confidence", "high", "--rationale", "x",
                "--calibrate", "--cases", str(cases),
            ])
            self.assertIn("Evolve", contract["essence_path"])
            stats = contract["calibration"]["scenes"]["diagnosis"]
            self.assertFalse(stats["applied"])

    def test_calibration_requires_cases(self):
        code, _, err = run_main(["--task", DIAGNOSIS_TASK, "--calibrate"])
        self.assertEqual(code, 2)
        self.assertIn("--cases", err)

    def test_malformed_cases_file_exits_2(self):
        with temp_dir() as tmp:
            cases = Path(tmp) / "cases.jsonl"
            cases.write_text("{ not json\n", encoding="utf-8")
            code, _, err = run_main([
                "--task", DIAGNOSIS_TASK, "--scene", "diagnosis",
                "--confidence", "high", "--rationale", "x",
                "--calibrate", "--cases", str(cases),
            ])
            self.assertEqual(code, 2)
            self.assertNotIn("Traceback", err)

    def test_wilson_lower_is_conservative(self):
        self.assertLess(strategy.wilson_lower(1, 1), 0.5)
        self.assertGreater(strategy.wilson_lower(20, 20), 0.8)


class SceneSchemaTests(unittest.TestCase):
    def setUp(self):
        self.strategies = strategy.load_all_strategies()

    def test_every_scene_has_8_to_20_keywords(self):
        for name, data in self.strategies.items():
            self.assertGreaterEqual(len(data.get("keywords", [])), 8, name)
            self.assertLessEqual(len(data.get("keywords", [])), 20, name)

    def test_every_scene_declares_scoring_fields(self):
        for name, data in self.strategies.items():
            for field in ("keywords", "signals", "anti_signals"):
                self.assertIsInstance(data.get(field), list, f"{name}.{field}")

    def test_algorithm_scene_matches_reference_contract(self):
        data = self.strategies["algorithm"]
        self.assertEqual(data["essence_path"],
                         ["Explore", "Strip", "Stack", "Extract", "Network", "Consolidate"])
        self.assertEqual(data["verification"]["profile"], "counterexample-attack")
        self.assertIn("反例", data["keywords"])
        self.assertIn("边界条件", data["keywords"])

    def test_unknown_scoring_field_type_is_rejected(self):
        broken = dict(self.strategies["fact"])
        broken["keywords"] = "not-a-list"
        with self.assertRaises(ValueError):
            strategy.validate_strategy(broken, "fact")


class TokenBudgetTests(unittest.TestCase):
    def test_scene_payloads_fit_single_scene_budget(self):
        for name in strategy.load_all_strategies():
            payload = json.dumps(strategy.load_strategy(name), ensure_ascii=False)
            self.assertLessEqual(strategy.estimate_tokens(payload), strategy.SCENE_TOKEN_BUDGET, name)

    def test_over_budget_contract_fails_loudly(self):
        code, _, err = run_main([
            "--task", DIAGNOSIS_TASK, "--confidence", "high",
            "--rationale", "x", "--budget-tokens", "20",
        ])
        self.assertEqual(code, 2)
        self.assertIn("预算", err)

    def test_tight_budget_trims_retrieval_list(self):
        contract = compile_contract([
            "--task", DIAGNOSIS_TASK, "--confidence", "high",
            "--rationale", "x", "--budget-tokens", "280",
        ])
        self.assertTrue(contract["budget"]["trimmed"])
        self.assertLessEqual(contract["estimated_tokens"], 280)
        self.assertGreaterEqual(len(contract["retrieval"]["strategy"]), 1)


class ScriptSurfaceTests(unittest.TestCase):
    def test_list_prints_every_scene(self):
        code, out, err = run_main(["--list"])
        self.assertEqual(code, 0, err)
        names = [line.split(":", 1)[0] for line in out.strip().splitlines()]
        self.assertEqual(sorted(names), sorted(path.stem for path in STRATEGY_DIR.glob("*.json")))

    def test_summary_line_is_ascii_safe(self):
        with temp_dir() as tmp:
            out_path = Path(tmp) / "route.json"
            code, out, err = run_main([
                "--task", DIAGNOSIS_TASK, "--confidence", "high",
                "--rationale", "x", "--out", str(out_path),
            ])
            self.assertEqual(code, 0, err)
            self.assertTrue(out.startswith("[OK]"))
            out_path.read_text(encoding="utf-8")

    def test_reroute_requires_reason(self):
        with temp_dir() as tmp:
            route = Path(tmp) / "route.json"
            run_main([
                "--task", DIAGNOSIS_TASK, "--confidence", "high",
                "--rationale", "x", "--out", str(route),
            ])
            with self.assertRaises(SystemExit) as ctx:
                run_main(["--contract", str(route), "--scene", "diagnosis"])
            self.assertEqual(ctx.exception.code, 2)

    def test_reroute_keeps_history(self):
        with temp_dir() as tmp:
            route = Path(tmp) / "route.json"
            run_main([
                "--task", DIAGNOSIS_TASK, "--confidence", "high",
                "--rationale", "x", "--out", str(route),
            ])
            code, out, err = run_main([
                "--contract", str(route), "--scene", "diagnosis",
                "--confidence", "high", "--reason", "新证据推翻假设",
            ])
            self.assertEqual(code, 0, err)
            contract = json.loads(out)
            self.assertEqual(contract["revision"], 1)
            self.assertEqual(len(contract["history"]), 1)
            self.assertEqual(contract["history"][0]["reason"], "新证据推翻假设")


# lead 实测的 8 条真实任务语句：(语句, 期望主场景)。必须 exit 0、场景正确、且不落进低置信度澄清降级。
REAL_STATEMENTS = [
    ("抖音私信发不出去，返回 401，浏览器 profile 白屏", "diagnosis"),
    ("把 A+B+C 拼成一个闭环的 pipeline", "assembly"),
    ("GitHub 仓库的 release 在哪看", "fact"),
    ("我想学 Rust 的所有权模型", "learning"),
    ("为什么我的 Hindsight 空闲死循环停不下来", "analysis"),
    ("帮我设计一个插件架构，把脚本群换成一个插件", "design"),
    ("复盘一下这次 C 盘清理的审计", "retrospective"),
    ("这个背包问题用动态规划怎么做，复杂度多少", "algorithm"),
]


class RealStatementRegressionTests(unittest.TestCase):
    """用子进程跑真实 CLI：真实语句不许 exit 2，也不许被别的场景抢走。"""

    def run_cli(self, text):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--task", text],
            capture_output=True, text=True, encoding="utf-8", cwd=str(PLUGIN_DIR),
        )

    def test_real_statements_route_to_expected_scene(self):
        for text, expected in REAL_STATEMENTS:
            with self.subTest(statement=text):
                result = self.run_cli(text)
                self.assertEqual(result.returncode, 0, result.stderr)
                contract = json.loads(result.stdout)
                self.assertEqual(contract["scene"]["primary"], expected)
                self.assertEqual(contract["scene"]["scene_source"], "computed")
                self.assertEqual(contract["scene"]["confidence_source"], "computed")

    def test_real_statements_are_not_degraded_to_clarification(self):
        for text, expected in REAL_STATEMENTS:
            with self.subTest(statement=text):
                contract = json.loads(self.run_cli(text).stdout)
                self.assertNotEqual(contract["scene"]["confidence"], "low", text)
                self.assertFalse(contract["clarification_required"], text)
                self.assertIn("Consolidate", contract["essence_path"])


if __name__ == "__main__":
    unittest.main()