#!/usr/bin/env python3
"""migrate_legacy.py 的回归测试（仅标准库 unittest）。

运行：
    python -m unittest discover -s scripts/tests -v

覆盖：预演不写盘、--apply 的落盘产物、旧 "状态：active" 的降级、
"不编造独立核验"、--attest 具名核验、幂等、原文件备份、缺库退出码。
所有 fixture 都在临时目录里，不碰真实项目的 .essence 库。
"""
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))
import et_log  # noqa: E402  用同一套解析器读迁移结果

MIGRATE = SCRIPTS_DIR / "migrate_legacy.py"


# --------------------------------------------------------------------------
# 临时工作区（与 test_et_log.py 相同的小工具，保持单文件可独立运行）
# --------------------------------------------------------------------------
def _dir_is_writable(path: Path) -> bool:
    probe = path / ".write-probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


_TEMP_ROOT_USABLE = None


@contextlib.contextmanager
def temp_workspace():
    """给出一个可写的临时目录（受限环境退回默认权限的临时目录）。

    优先 tempfile.TemporaryDirectory；少数受限执行环境拿不到 mkdtemp 以 0o700
    创建目录的继承 ACL，目录会不可写，此时退回同级临时目录（仍在项目之外）。
    是否可用每个进程只探测一次，避免反复制造不可写目录。
    """
    global _TEMP_ROOT_USABLE
    if _TEMP_ROOT_USABLE is None:
        probe = tempfile.TemporaryDirectory()
        _TEMP_ROOT_USABLE = _dir_is_writable(Path(probe.name))
        try:
            probe.cleanup()
        except OSError:
            pass
    if _TEMP_ROOT_USABLE:
        with tempfile.TemporaryDirectory() as td:
            yield Path(td)
        return
    fallback = Path(tempfile.gettempdir()) / ("et-test-" + uuid.uuid4().hex[:12])
    fallback.mkdir(parents=True)
    try:
        yield fallback
    finally:
        shutil.rmtree(fallback, ignore_errors=True)


def tree_digest(root: Path) -> dict:
    digest = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = str(path.relative_to(root)).replace(os.sep, "/")
            digest[rel] = hashlib.md5(path.read_bytes()).hexdigest()
    return digest


def run_migrate(args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(MIGRATE), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


# --------------------------------------------------------------------------
# 旧库 fixture（v1.1.x 形态：模式只写 状态：active，日志没有独立核验字段）
# --------------------------------------------------------------------------
ALPHA = "2026-01-02-alpha"   # 日志里没有任何事实锚点
BETA = "2026-01-03-beta"     # 日志里带 file:line 锚点

LEGACY_PATTERNS = """# 共性模式库

### 模式甲｜来源：2026-01-02-alpha｜提出：2026-01-02
- 适用条件：重复出现的工程任务
- 本质：把意图固化为可复用步骤
- 复用方式：脚本化并保留证据
- 状态：active

### 模式乙｜来源：2026-01-03-beta｜提出：2026-01-03
- 适用条件：需要外部事实支撑的结论
- 本质：结论必须绑定证据链
- 复用方式：记录锚点并补独立核验
- 状态：active
"""

LOG_ALPHA = """# 思维日志：修复 alpha 任务
- 日期：2026-01-02
- 触发：修复 alpha 任务
- 阶段轨迹：Explore, Analyze
- 本质层级链：意图 → 手段 → 载体
- 红队判定：PASS
- 新模式：模式甲
"""

LOG_BETA = """# 思维日志：修复 beta 任务
- 日期：2026-01-03
- 触发：修复 beta 任务
- 阶段轨迹：Explore, Analyze, Verify
- 本质层级链：意图 → 手段 → 证据
- 红队判定：PASS
- 新模式：模式乙
- 证据锚点：daemon.py:43-44
"""

LOGS = {"2026-01-02-alpha.md": LOG_ALPHA, "2026-01-03-beta.md": LOG_BETA}


def make_legacy_workspace(root: Path) -> Path:
    ws = root / "legacy-ws"
    logs = ws / ".essence" / "logs"
    logs.mkdir(parents=True)
    (ws / ".essence" / "patterns.md").write_text(LEGACY_PATTERNS, encoding="utf-8")
    for name, text in LOGS.items():
        (logs / name).write_text(text, encoding="utf-8")
    return ws


class LegacyWorkspaceBase(unittest.TestCase):
    def setUp(self):
        self._cm = temp_workspace()
        self.root = self._cm.__enter__()
        self.addCleanup(self._cm.__exit__, None, None, None)
        self.ws = make_legacy_workspace(self.root)

    # --- 便捷读取 -------------------------------------------------------
    def migrate(self, *extra):
        return run_migrate(["--workspace", str(self.ws), *extra])

    def records(self):
        path = self.ws / ".essence" / "cases.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def case_files(self):
        return sorted((self.ws / ".essence" / "wiki" / "cases").glob("*.md"))

    def pattern_entries(self):
        text = (self.ws / ".essence" / "patterns.md").read_text(encoding="utf-8")
        return {entry["name"]: entry for entry in et_log.parse_patterns(text)}

    def pattern_text(self):
        return (self.ws / ".essence" / "patterns.md").read_text(encoding="utf-8")

    def records_by_source(self):
        return {record["legacy_source"]: record for record in self.records()}


# --------------------------------------------------------------------------
# 预演 / 落盘
# --------------------------------------------------------------------------
class DryRunTest(LegacyWorkspaceBase):
    def test_dry_run_writes_nothing_and_exits_zero(self):
        before = tree_digest(self.root)

        proc = self.migrate()

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("预演模式", proc.stdout)
        self.assertIn("模式甲：active -> hypothesis", proc.stdout)
        self.assertIn("模式乙：active -> candidate", proc.stdout)
        # 整棵树逐文件 md5 一致：预演不得写盘
        self.assertEqual(tree_digest(self.root), before)


class ApplyTest(LegacyWorkspaceBase):
    def test_apply_creates_one_case_per_log_and_rebuilds_index(self):
        proc = self.migrate("--apply")
        self.assertEqual(proc.returncode, 0, proc.stderr)

        case_files = self.case_files()
        self.assertEqual(len(case_files), len(LOGS))

        records = self.records()
        self.assertEqual(len(records), len(LOGS))
        sources = sorted(record["legacy_source"] for record in records)
        self.assertEqual(sources, sorted([ALPHA, BETA]))
        embedded = {et_log.extract_case(path.read_text(encoding="utf-8"), path)["case_id"]
                    for path in case_files}
        self.assertEqual(embedded, {record["case_id"] for record in records})
        for record in records:
            self.assertEqual(record["schema_version"], 2)
            self.assertEqual(record["context"], "legacy-migration")
            self.assertTrue((self.ws / ".essence" / record["report_path"]).is_file())

        moc = (self.ws / ".essence" / "wiki" / "moc" / "moc-evolution.md").read_text(encoding="utf-8")
        for record in records:
            self.assertIn(record["case_id"], moc)

    def test_apply_rewrites_every_pattern_with_evidence_fields(self):
        self.assertEqual(self.migrate("--apply").returncode, 0)

        entries = self.pattern_entries()
        self.assertEqual(sorted(entries), ["模式乙", "模式甲"])
        case_ids = {record["case_id"] for record in self.records()}
        for name, entry in entries.items():
            for field in ("状态", "来源案例", "支持案例", "反例案例", "晋升门禁"):
                self.assertIn(field, entry["fields"], msg=name + " 缺字段 " + field)
            self.assertIn(entry["fields"]["来源案例"], case_ids, msg=name)
            self.assertIn(entry["fields"]["来源案例"], entry["body"], msg=name)

    def test_legacy_active_claim_is_downgraded(self):
        self.assertEqual(self.migrate("--apply").returncode, 0)

        entries = self.pattern_entries()
        # 无事实锚点的日志 -> 只能算 hypothesis
        self.assertEqual(entries["模式甲"]["fields"]["状态"], "hypothesis")
        # 带 file:line 锚点的日志 -> 线索级 candidate，但仍不是 active
        self.assertEqual(entries["模式乙"]["fields"]["状态"], "candidate")
        self.assertIsNone(re.search(r"状态：\s*active", self.pattern_text()))
        for name in ("模式甲", "模式乙"):
            self.assertNotEqual(entries[name]["fields"]["状态"], "active")

    def test_no_fabricated_evidence_without_attest(self):
        self.assertEqual(self.migrate("--apply").returncode, 0)

        for record in self.records():
            self.assertEqual(record["outcome"], "unverified")
            self.assertEqual(record["independent_evidence"], [])
        for path in self.case_files():
            self.assertIn("无，故不得视为验证成功", path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# 人工核验（--attest）
# --------------------------------------------------------------------------
class AttestTest(LegacyWorkspaceBase):
    NOTE = "回归复测：缓存命中率恢复"

    def test_attest_marks_case_validated_success_and_pattern_support_case(self):
        """--attest 用人可读名字登记核验：案例升 validated-success，模式挂 支持案例。

        注意（上游现状）：同一个 --attest 参数被两处查表，键分别是"模式名"
        （决定模式状态/支持案例）和"日志 stem"（决定案例 outcome）。因此要让
        两个效果同时出现，两种键都要登记；单独登记模式名的后果见下一条测试。
        """
        proc = self.migrate(
            "--apply",
            "--attest", "模式甲=" + self.NOTE,
            "--attest", ALPHA + "=" + self.NOTE,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

        record = self.records_by_source()[ALPHA]
        self.assertEqual(record["outcome"], "validated-success")
        self.assertEqual(record["independent_evidence"], ["人工核验（模式甲）：" + self.NOTE])

        entry = self.pattern_entries()["模式甲"]
        self.assertEqual(entry["fields"]["状态"], "candidate")
        self.assertEqual(entry["fields"]["支持案例"], record["case_id"])
        self.assertEqual(entry["fields"]["来源案例"], record["case_id"])

        # 未被 --attest 的另一条不得被顺手升级
        self.assertEqual(self.records_by_source()[BETA]["outcome"], "unverified")

    def test_attest_by_pattern_name_upgrades_the_matched_case(self):
        """按模式名 --attest 时，该模式对应的案例必须同时升级为 validated-success。"""
        proc = self.migrate("--apply", "--attest", "模式甲=" + self.NOTE)
        self.assertEqual(proc.returncode, 0, proc.stderr)

        record = self.records_by_source()[ALPHA]
        self.assertEqual(record["outcome"], "validated-success")
        self.assertTrue(record["independent_evidence"])
        self.assertIn("模式甲", record["independent_evidence"][0])

        entry = self.pattern_entries()["模式甲"]
        self.assertEqual(entry["fields"]["状态"], "candidate")
        self.assertEqual(entry["fields"]["支持案例"], record["case_id"])


# --------------------------------------------------------------------------
# 幂等 / 备份 / 退出码
# --------------------------------------------------------------------------
class IdempotencyTest(LegacyWorkspaceBase):
    def test_apply_twice_does_not_duplicate_original_case_records_or_files(self):
        """同一份历史日志不能被收两次：每个来源只留一条记录、一个案例文件。"""
        self.assertEqual(self.migrate("--apply").returncode, 0)
        first_records = self.records_by_source()
        first_files = [path.name for path in self.case_files()]

        self.assertEqual(self.migrate("--apply").returncode, 0)
        second_records = self.records_by_source()

        for source in (ALPHA, BETA):
            self.assertEqual(second_records[source]["case_id"], first_records[source]["case_id"])
        counts = {}
        for record in self.records():
            counts[record["legacy_source"]] = counts.get(record["legacy_source"], 0) + 1
        self.assertEqual(counts[ALPHA], 1)
        self.assertEqual(counts[BETA], 1)
        for case_id in (first_records[ALPHA]["case_id"], first_records[BETA]["case_id"]):
            matching = [name for name in first_files if case_id in name]
            self.assertEqual(len(matching), 1)

    def test_second_apply_does_not_reingest_its_own_report(self):
        """迁移报告写到 .essence/reports/ 且被排除在日志之外：第二遍不新增记录。"""
        self.assertEqual(self.migrate("--apply").returncode, 0)
        after_first = len(self.records())

        self.assertEqual(self.migrate("--apply").returncode, 0)
        records = self.records()

        self.assertEqual(len(records), after_first)
        reingested = [r for r in records if str(r.get("legacy_source", "")).endswith("-legacy-migration")]
        self.assertEqual(reingested, [])


class BackupAndExitCodeTest(LegacyWorkspaceBase):
    def test_apply_backs_up_original_patterns_before_rewriting(self):
        self.assertEqual(self.migrate("--apply").returncode, 0)

        backups = sorted((self.ws / ".essence" / "backups").glob("patterns-*.md"))
        self.assertTrue(backups, "缺少 .essence/backups/patterns-*.md 备份")
        self.assertEqual(backups[0].read_text(encoding="utf-8"), LEGACY_PATTERNS)
        self.assertNotEqual(self.pattern_text(), LEGACY_PATTERNS)

    def test_workspace_without_essence_exits_2(self):
        empty = self.root / "no-essence"
        empty.mkdir()

        proc = run_migrate(["--workspace", str(empty)])

        self.assertEqual(proc.returncode, 2)
        self.assertIn("未找到进化库", proc.stderr)


if __name__ == "__main__":
    unittest.main()
