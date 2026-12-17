#!/usr/bin/env python3
"""红线检查器的 stdlib 单元测试：夹具全部内联，不依赖外部文件。"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1]
SCRIPT = PLUGIN_DIR / "scripts" / "check.py"
sys.path.insert(0, str(SCRIPT.parent))

import check  # noqa: E402  （被测模块）


GOOD_REPORT = """# 思维报告：缓存分层改造的闭环设计

## 一、思考结构与本质

- 本质：「请求路径」与「缓存层」之间是依赖关系——请求路径必须先经过缓存层。
- 本质：「写入路径」与「缓存层」之间是依赖关系——写入路径必须先更新缓存层再落盘。

## 二、选型与类比

- 方案 A：Redis 缓存。类比：把 Redis 当作厨房的冰箱，常用食材放在手边，减少搬运。
- 方案 B：本地内存缓存。类比：把本地内存缓存当作工位上的工具箱，伸手即取。

## 三、闭环方案

- 输入：读请求的 key。
- 变换：缓存层按 key 查询，命中直接返回，未命中回源。
- 产出：命中率与回源延迟的时序指标。
- 验证：灰度期间命中率曲线持续上升，回源 P99 下降。
- 沉淀：指标写入 `.essence/wiki/metrics/cache-hit.md`。
- 拿掉「产出」这一环，闭环就断：没有命中率就没人能判断缓存是否真的生效。

## 四、结论

- 缓存层把回源 P99 从 420ms 降到 130ms（证据：`scripts/bench.py:88`）。
- 本地内存缓存只适用于单机部署（证据：`docs/arch.md:12`）。

## 五、独立核验

- 独立证据：灰度环境 2026-12-10 的命中率时序，见 `.essence/wiki/metrics/cache-hit.md`。
- 核验结论：改造已验证成功，独立于开发者的自评。
"""


def replace_section(text, heading, new_block):
    """把某个二级标题下的正文换成 new_block（new_block 为 None 表示整节删除）。"""
    lines = text.splitlines()
    out = []
    skipping = False
    for line in lines:
        if line.startswith("## "):
            skipping = line.strip() == heading
            if skipping:
                if new_block is not None:
                    out.append(line)
                    out.extend(new_block.splitlines())
                continue
        if skipping:
            continue
        out.append(line)
    return "\n".join(out)


def run_checks_api(text):
    doc = check.doc_from_markdown(text)
    violations, ran = check.run_checks(doc)
    return violations, ran


def rules(violations, severity=None):
    if severity:
        return [item["rule"] for item in violations if item["severity"] == severity]
    return [item["rule"] for item in violations]


def run_cli(args, stdin_text=None):
    completed = subprocess.run(
        [sys.executable, str(SCRIPT)] + args,
        input=stdin_text.encode("utf-8") if stdin_text is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return completed.returncode, completed.stdout.decode("utf-8", "replace")


class GoodReportTest(unittest.TestCase):
    def test_no_blocking_violations(self):
        violations, ran = run_checks_api(GOOD_REPORT)
        self.assertEqual([], [item for item in violations if item["severity"] == "blocking"])
        self.assertEqual([], violations)
        self.assertIn("essence-entities", ran)
        self.assertIn("loop-incomplete", ran)

    def test_cli_exit_zero_and_json_shape(self):
        code, out = run_cli(["--report", "-"], GOOD_REPORT)
        self.assertEqual(0, code)
        payload = json.loads(out)
        self.assertEqual(1, payload["schema_version"])
        self.assertEqual("-", payload["source"])
        self.assertEqual([], payload["violations"])
        self.assertTrue(payload["summary"]["passed"])
        self.assertEqual(0, payload["summary"]["blocking"])
        self.assertIn("checked_at", payload)


class EssenceRuleTest(unittest.TestCase):
    def test_single_entity_is_blocking(self):
        text = replace_section(GOOD_REPORT, "## 一、思考结构与本质", "- 本质：本质是「缓存」。")
        violations, _ran = run_checks_api(text)
        self.assertIn("essence-entities", rules(violations, "blocking"))

    def test_two_entities_pass(self):
        violations, _ran = run_checks_api(GOOD_REPORT)
        self.assertNotIn("essence-entities", rules(violations))

    def test_relation_word_required(self):
        text = replace_section(GOOD_REPORT, "## 一、思考结构与本质", "- 本质：「缓存」")
        violations, _ran = run_checks_api(text)
        self.assertIn("essence-relation", rules(violations, "blocking"))

    def test_relation_splits_entities(self):
        text = replace_section(GOOD_REPORT, "## 一、思考结构与本质", "- 命中率决定回源成本")
        violations, _ran = run_checks_api(text)
        self.assertNotIn("essence-entities", rules(violations))

    def test_contract_declared_entities_win(self):
        doc = check.doc_from_contract(
            {"essence": [{"text": "任意文本", "entities": ["只有一个"], "relation": "依赖"}]}
        )
        violations, _ran = check.run_checks(doc)
        self.assertIn("essence-entities", rules(violations, "blocking"))


class AnalogyRuleTest(unittest.TestCase):
    def test_choice_without_analogy_is_blocking(self):
        text = replace_section(
            GOOD_REPORT, "## 二、选型与类比", "- 方案 A：Redis 缓存。\n- 方案 B：本地内存缓存。"
        )
        violations, _ran = run_checks_api(text)
        blocking = [item for item in violations if item["rule"] == "analogy-missing"]
        self.assertEqual(2, len(blocking))
        self.assertTrue(all(item["severity"] == "blocking" for item in blocking))

    def test_empty_analogy_body_is_blocking(self):
        text = replace_section(GOOD_REPORT, "## 二、选型与类比", "- 方案 A：Redis 缓存。类比：")
        violations, _ran = run_checks_api(text)
        self.assertIn("analogy-missing", rules(violations, "blocking"))

    def test_analogy_satisfies_rule(self):
        violations, _ran = run_checks_api(GOOD_REPORT)
        self.assertNotIn("analogy-missing", rules(violations))


class LoopRuleTest(unittest.TestCase):
    def test_missing_verify_element_is_blocking(self):
        text = replace_section(
            GOOD_REPORT,
            "## 三、闭环方案",
            "- 输入：读请求的 key。\n- 变换：缓存层按 key 查询。\n- 产出：命中率指标。\n"
            "- 沉淀：指标写入 wiki。\n- 拿掉「产出」这一环，闭环就断。",
        )
        violations, _ran = run_checks_api(text)
        details = [item["detail"] for item in violations if item["rule"] == "loop-incomplete"]
        self.assertTrue(any("验证" in detail for detail in details))
        self.assertIn("loop-incomplete", rules(violations, "blocking"))

    def test_missing_weakest_link_is_blocking(self):
        text = replace_section(
            GOOD_REPORT,
            "## 三、闭环方案",
            "- 输入：读请求。\n- 变换：查询缓存。\n- 产出：命中率。\n"
            "- 验证：灰度曲线。\n- 沉淀：写入 wiki。",
        )
        violations, _ran = run_checks_api(text)
        details = [item["detail"] for item in violations if item["rule"] == "loop-incomplete"]
        self.assertTrue(any("最弱一环" in detail for detail in details))

    def test_synonyms_are_accepted(self):
        text = replace_section(
            GOOD_REPORT,
            "## 三、闭环方案",
            "- 起点：读请求。\n- 过程：查询缓存。\n- 输出：命中率。\n"
            "- 核验：灰度曲线。\n- 归档：写入 wiki。\n- 去掉输出这一环，闭环就断。",
        )
        violations, _ran = run_checks_api(text)
        self.assertNotIn("loop-incomplete", rules(violations))

    def test_contract_loop_elements(self):
        doc = check.doc_from_contract(
            {"loop": {"input": "请求", "transform": "查缓存", "output": "命中率", "distill": "写入 wiki"}}
        )
        violations, _ran = check.run_checks(doc)
        details = [item["detail"] for item in violations if item["rule"] == "loop-incomplete"]
        self.assertTrue(any("验证" in detail for detail in details))


class AnchorRuleTest(unittest.TestCase):
    def test_conclusion_without_anchor_is_blocking(self):
        text = replace_section(GOOD_REPORT, "## 四、结论", "- 缓存层能显著降低回源延迟。")
        violations, _ran = run_checks_api(text)
        self.assertIn("missing-anchor", rules(violations, "blocking"))

    def test_anchor_variants_pass(self):
        for anchor in (
            "见 https://example.com/metrics?id=3",
            "证据：scripts/bench.py:88",
            "实测从 420ms 降到 130ms",
            "见 `docs/arch.md`",
            "第 42 行记录了同样的现象",
        ):
            text = replace_section(GOOD_REPORT, "## 四、结论", "- 结论成立（%s）。" % anchor)
            violations, _ran = run_checks_api(text)
            self.assertNotIn("missing-anchor", rules(violations), anchor)


class SuccessRuleTest(unittest.TestCase):
    def test_claimed_success_without_independent_evidence_is_blocking(self):
        text = replace_section(GOOD_REPORT, "## 五、独立核验", "本次改造已验证成功，命中率提升明显。")
        violations, _ran = run_checks_api(text)
        self.assertIn("unverified-success", rules(violations, "blocking"))

    def test_independent_evidence_satisfies_rule(self):
        violations, _ran = run_checks_api(GOOD_REPORT)
        self.assertNotIn("unverified-success", rules(violations))

    def test_negated_success_is_not_a_claim(self):
        text = replace_section(
            GOOD_REPORT,
            "## 五、独立核验",
            "本次没有验证成功；保持 unverified，不补造证据。",
        )
        violations, _ran = run_checks_api(text)
        self.assertNotIn("unverified-success", rules(violations))

    def test_contract_success_without_verification(self):
        doc = check.doc_from_contract({"success": {"claimed": True, "independent_verification": ""}})
        violations, _ran = check.run_checks(doc)
        self.assertIn("unverified-success", rules(violations, "blocking"))


class SectionResolutionTest(unittest.TestCase):
    def test_missing_section_is_warning_not_blocking(self):
        text = replace_section(GOOD_REPORT, "## 二、选型与类比", None)
        violations, ran = run_checks_api(text)
        self.assertEqual([], [item for item in violations if item["severity"] == "blocking"])
        self.assertIn("section-absent", rules(violations, "warning"))
        self.assertNotIn("analogy-missing", ran)

    def test_heading_synonyms_are_recognized(self):
        text = (
            "## 本质卡片\n\n- 「A」与「B」之间是依赖关系。\n\n"
            "## 技术选型\n\n- 方案 A：X。类比：像工具箱。\n\n"
            "## 逻辑闭环\n\n- 输入：a。\n- 变换：b。\n- 产出：c。\n- 验证：d。\n- 沉淀：e。\n"
            "- 拿掉产出，闭环就断。\n\n"
            "## 核心结论\n\n- 结论成立（证据：`a.py:1`）。\n"
        )
        doc = check.doc_from_markdown(text)
        self.assertTrue(doc["present"]["essence"])
        self.assertTrue(doc["present"]["choice"])
        self.assertTrue(doc["present"]["loop"])
        self.assertTrue(doc["present"]["conclusion"])

    def test_stdin_json_mode(self):
        payload = {
            "essence": [{"text": "A 依赖 B", "entities": ["A", "B"], "relation": "依赖"}],
            "choices": [{"name": "方案 A", "analogy": "像工具箱"}],
            "loop": {
                "input": "a", "transform": "b", "output": "c", "verify": "d",
                "distill": "e", "weakest_link": "拿掉 c 就断",
            },
            "conclusions": [{"text": "结论", "anchor": "a.py:1"}],
            "success": {"claimed": True, "independent_verification": "灰度时序"},
        }
        code, out = run_cli(["--json", "-"], json.dumps(payload, ensure_ascii=False))
        self.assertEqual(0, code)
        self.assertTrue(json.loads(out)["summary"]["passed"])


TABLE_REPORT = """# 报告

## 一、本质卡片

| 本质 | 关系 |
|---|---|
| 缓存命中 | 依赖 数据局部性 |
| 回源成本 | 受 命中率 约束 |

## 二、选型

### 方案 A

Redis 缓存。类比：像厨房的冰箱，常用食材放手边。

### 方案 B

本地内存缓存。

## 三、闭环

| 要素 | 内容 |
|---|---|
| 输入 | 读请求 |
| 变换 | 查缓存 |
| 产出 | 命中率 |
| 验证 | 灰度曲线 |
| 沉淀 | 写入 wiki |

拿掉产出这一环，闭环就断。

## 四、结论

- 回源 P99 从 420ms 降到 130ms（证据：scripts/bench.py:88）。
"""


class TableAndSubsectionTest(unittest.TestCase):
    def test_subsection_choice_without_analogy_is_caught(self):
        violations, _ran = run_checks_api(TABLE_REPORT)
        blocking = [item for item in violations if item["rule"] == "analogy-missing"]
        self.assertEqual(1, len(blocking))
        self.assertIn("方案 B", blocking[0]["excerpt"])

    def test_table_forms_satisfy_loop_and_essence(self):
        violations, _ran = run_checks_api(TABLE_REPORT)
        rules_hit = rules(violations)
        self.assertNotIn("loop-incomplete", rules_hit)
        self.assertNotIn("essence-entities", rules_hit)
        self.assertNotIn("missing-anchor", rules_hit)


class DataErrorTest(unittest.TestCase):
    def test_unparseable_json_exits_one(self):
        code, out = run_cli(["--json", "-"], "{ this is not json ")
        self.assertEqual(1, code)
        payload = json.loads(out)
        self.assertIn("error", payload)
        self.assertEqual([], payload["violations"])

    def test_missing_file_exits_one(self):
        code, out = run_cli(["--report", "no-such-file.md"])
        self.assertEqual(1, code)
        self.assertIn("error", json.loads(out))

    def test_case_without_contract_exits_one(self):
        code, out = run_cli(["--case", "-"], "# 没有契约块\n\n正文。\n")
        self.assertEqual(1, code)
        self.assertIn("error", json.loads(out))

    def test_case_with_contract_block(self):
        body = (
            "# 案例\n\n## 机器可读契约\n\n<!-- ESSENCE-CASE-BEGIN -->\n"
            "```json\n"
            + json.dumps(
                {
                    "case_id": "case-1",
                    "chain": "缓存与回源之间是依赖关系",
                    "outcome": "unverified",
                    "expected_result": "命中率 92%",
                    "independent_evidence": [],
                },
                ensure_ascii=False,
            )
            + "\n```\n<!-- ESSENCE-CASE-END -->\n"
        )
        code, out = run_cli(["--case", "-"], body)
        payload = json.loads(out)
        self.assertEqual("case", payload["mode"])
        self.assertIn("section-absent", rules(payload["violations"], "warning"))
        self.assertNotIn("unverified-success", rules(payload["violations"]))
        self.assertEqual(0, code)

    def test_text_format_has_no_non_gbk_symbols(self):
        code, out = run_cli(["--report", "-", "--format", "text"], GOOD_REPORT)
        self.assertEqual(0, code)
        out.encode("gbk")  # 抛异常即说明输出里混进了 GBK 编不出的字符
        self.assertNotIn(chr(0x2713), out)
        self.assertNotIn(chr(0x2605), out)

    def test_strict_promotes_warning_to_exit_two(self):
        text = replace_section(GOOD_REPORT, "## 二、选型与类比", None)
        code, _out = run_cli(["--report", "-"], text)
        self.assertEqual(0, code)
        code_strict, _out2 = run_cli(["--report", "-", "--strict"], text)
        self.assertEqual(2, code_strict)


class ExitCodeTest(unittest.TestCase):
    def test_blocking_violation_exits_two(self):
        text = replace_section(GOOD_REPORT, "## 四、结论", "- 缓存层能显著降低回源延迟。")
        code, out = run_cli(["--report", "-"], text)
        self.assertEqual(2, code)
        self.assertFalse(json.loads(out)["summary"]["passed"])

    def test_report_from_file_path(self):
        path = PLUGIN_DIR / "_tmp_cli_report.md"
        try:
            path.write_text(GOOD_REPORT, encoding="utf-8")
            code, out = run_cli(["--report", str(path)])
        finally:
            path.unlink(missing_ok=True)
        self.assertEqual(0, code)
        self.assertTrue(json.loads(out)["summary"]["passed"])


if __name__ == "__main__":
    unittest.main()
