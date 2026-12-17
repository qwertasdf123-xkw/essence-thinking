#!/usr/bin/env python3
"""et_log.py 的回归测试（仅标准库 unittest）。

运行：
    python -m unittest discover -s scripts/tests -v

所有 fixture 都落在临时目录（tempfile），绝不读写真实项目的 .essence 库。
纯函数（tokenize/bm25_scores/parse_patterns/parse_pattern_index/trigger_boost）
在进程内直接调用；CLI 行为通过 subprocess 起独立进程验证。
"""
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))
import et_log  # noqa: E402  被测模块（导入无副作用，__main__ 才有动作）

ET_LOG = SCRIPTS_DIR / "et_log.py"


# --------------------------------------------------------------------------
# 临时工作区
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
    """给出一个可写的临时目录。

    优先 tempfile.TemporaryDirectory（标准做法）。少数受限执行环境（低完整性
    令牌 / AppContainer 沙箱）拿不到 mkdtemp 以 0o700 创建目录的继承 ACL，
    目录会不可写；此时退回同级、默认权限的临时目录，仍然不落在项目目录内。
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
    """递归 md5 清单：{相对路径: md5}，用于断言"什么都没写"。"""
    digest = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = str(path.relative_to(root)).replace(os.sep, "/")
            digest[rel] = hashlib.md5(path.read_bytes()).hexdigest()
    return digest


def run_et(args) -> subprocess.CompletedProcess:
    # 子进程 stdout 不是 tty 时 et_log 会切到 UTF-8，所以这里按 UTF-8 解码。
    return subprocess.run(
        [sys.executable, str(ET_LOG), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


# --------------------------------------------------------------------------
# 固定 fixture
# --------------------------------------------------------------------------
PATTERNS_MD = """# 共性模式库

只有 active 模式可作为可靠复用依据；candidate/hypothesis 均需继续验证。

### 缓存击穿防护｜来源：2026-01-02-cache｜提出：2026-01-02
- 适用条件：高并发读取同一个热点键
- 本质：把并发失败转成互斥等待
- 复用方式：互斥锁 + 兜底回填
- 状态：active
- 来源案例：case-aaaa

### 日志证据链｜来源：2026-01-03-evidence｜提出：2026-01-03
- 适用条件：结论需要外部事实支撑
- 本质：结论必须绑定可回溯的证据链
- 复用方式：记录锚点并补独立核验
- 状态：candidate

### 定时清理｜来源：2026-01-04-cleanup｜提出：2026-01-04
- 适用条件：磁盘占用持续增长
- 本质：把周期性动作交给调度器
- 复用方式：cron + 审计日志
- 状态：hypothesis
"""

INDEX_MD = """# 触发词索引（旧版）

| 触发词 | 模式 | 说明 |
|---|---|---|
| 缓存击穿、redis 锁 | 缓存击穿防护 | 高并发 |
| 证据、核验 | 日志证据链 | 迁移 |
"""

SNAPSHOT_MD = """# 快照：demo · 2026-02-01
## 当前阶段
修复缓存击穿（红队判定：PASS；结果：unverified；案例：case-demo）
报告：wiki/cases/demo.md
## 框架版本
1.5.0
"""


def make_library_workspace(root: Path) -> Path:
    """建一个已存在的 .essence 库（供 --load 使用）。"""
    ws = root / "ws"
    essence = ws / ".essence"
    (essence / "wiki" / "snapshots").mkdir(parents=True)
    (essence / "wiki" / "moc").mkdir(parents=True)
    (essence / "patterns.md").write_text(PATTERNS_MD, encoding="utf-8")
    (essence / "patterns.index.md").write_text(INDEX_MD, encoding="utf-8")
    (essence / "wiki" / "snapshots" / "latest.md").write_text(SNAPSHOT_MD, encoding="utf-8")
    (essence / "wiki" / "moc" / "moc-evolution.md").write_text("# 进化过程索引\n", encoding="utf-8")
    return ws


# --------------------------------------------------------------------------
# 纯函数
# --------------------------------------------------------------------------
class TokenizeTest(unittest.TestCase):
    def test_splits_latin_words_and_builds_cjk_bigrams(self):
        self.assertEqual(et_log.tokenize("Redis Lock cache"), ["redis", "lock", "cache"])
        self.assertEqual(et_log.tokenize("缓存击穿"), ["缓存", "存击", "击穿"])
        # 混合文本：拉丁词先入列，中文按连续片段切二元组（不跨片段拼）
        self.assertEqual(et_log.tokenize("修复 cache 击穿"), ["cache", "修复", "击穿"])

    def test_keeps_single_cjk_char_as_token(self):
        # 单个汉字（长度为 1 的中文片段）原样保留，不会被切成空二元组
        self.assertEqual(et_log.tokenize("好"), ["好"])
        self.assertEqual(et_log.tokenize("a好"), ["a", "好"])

    def test_drops_punctuation_and_is_case_insensitive(self):
        self.assertEqual(et_log.tokenize("A,B; C!"), ["a", "b", "c"])
        self.assertEqual(et_log.tokenize("   "), [])


class Bm25Test(unittest.TestCase):
    def test_ranks_matching_document_above_unrelated_document(self):
        docs = [
            et_log.tokenize("cache stampede redis lock"),
            et_log.tokenize("unrelated garden soil"),
        ]
        scores = et_log.bm25_scores(docs, et_log.tokenize("cache stampede"))
        self.assertEqual(len(scores), 2)
        self.assertGreater(scores[0], scores[1])
        self.assertGreater(scores[0], 0.0)
        self.assertEqual(scores[1], 0.0)

    def test_returns_empty_for_empty_corpus(self):
        self.assertEqual(et_log.bm25_scores([], et_log.tokenize("anything")), [])

    def test_empty_query_scores_zero_but_keeps_length(self):
        docs = [et_log.tokenize("cache"), et_log.tokenize("soil")]
        self.assertEqual(et_log.bm25_scores(docs, []), [0.0, 0.0])


class ParsePatternsTest(unittest.TestCase):
    def test_splits_entries_and_extracts_core_fields(self):
        entries = et_log.parse_patterns(PATTERNS_MD)
        self.assertEqual(len(entries), 3)
        first = entries[0]
        self.assertEqual(first["name"], "缓存击穿防护")
        self.assertTrue(first["title"].startswith("缓存击穿防护"))
        self.assertEqual(first["fields"]["适用条件"], "高并发读取同一个热点键")
        self.assertEqual(first["fields"]["本质"], "把并发失败转成互斥等待")
        self.assertEqual(first["fields"]["复用方式"], "互斥锁 + 兜底回填")
        self.assertEqual(first["fields"]["状态"], "active")
        self.assertEqual(entries[2]["fields"]["状态"], "hypothesis")

    def test_ignores_text_before_first_entry(self):
        entries = et_log.parse_patterns("# 只有标题，没有条目\n\n正文")
        self.assertEqual(entries, [])


class ParsePatternIndexTest(unittest.TestCase):
    def test_maps_pattern_name_to_trigger_words(self):
        index = et_log.parse_pattern_index(INDEX_MD)
        self.assertEqual(index.get("缓存击穿防护"), ["缓存击穿", "redis 锁"])
        self.assertEqual(index.get("日志证据链"), ["证据", "核验"])
        # 表头行不是数据行
        self.assertNotIn("触发词", index)


class TriggerBoostTest(unittest.TestCase):
    def _bigrams(self, text):
        return set(t for t in et_log.tokenize(text) if len(t) == 2)

    def test_exact_hit_beats_partial_bigram_hit_and_zero_for_miss(self):
        task = "修复缓存击穿问题"
        bigrams = self._bigrams(task)
        exact = et_log.trigger_boost(task, bigrams, ["缓存击穿"])
        partial = et_log.trigger_boost(task, bigrams, ["缓存穿透"])
        none = et_log.trigger_boost(task, bigrams, ["熔断降级"])
        self.assertGreater(exact, partial)
        self.assertGreater(partial, 0.0)
        self.assertEqual(none, 0.0)
        self.assertGreaterEqual(exact, 2.0)

    def test_empty_word_list_adds_nothing(self):
        self.assertEqual(et_log.trigger_boost("缓存击穿", self._bigrams("缓存击穿"), []), 0.0)


# --------------------------------------------------------------------------
# CLI：--load（只读）
# --------------------------------------------------------------------------
class LoadCliTest(unittest.TestCase):
    def setUp(self):
        self._cm = temp_workspace()
        self.root = self._cm.__enter__()
        self.addCleanup(self._cm.__exit__, None, None, None)

    def test_load_prints_snapshot_and_pattern_and_writes_nothing(self):
        ws = make_library_workspace(self.root)
        before = tree_digest(self.root)

        proc = run_et(["--workspace", str(ws), "--load", "--task", "缓存击穿 保护"])

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("# 进化库加载（只读）", proc.stdout)
        self.assertIn("## L0 snapshot", proc.stdout)
        self.assertIn("# 快照：demo", proc.stdout)
        self.assertIn("缓存击穿防护", proc.stdout)
        self.assertIn("## 主题（MOC）", proc.stdout)
        self.assertIn("moc-evolution.md", proc.stdout)
        # 只读保证：整棵工作区树逐文件 md5 完全一致
        self.assertEqual(tree_digest(self.root), before)

    def test_load_format_json_emits_contract_keys(self):
        ws = make_library_workspace(self.root)
        before = tree_digest(self.root)

        proc = run_et(["--workspace", str(ws), "--load", "--task", "缓存击穿", "--format", "json"])

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)  # 不是合法 JSON 会直接抛错
        for key in ("schema_version", "workspace", "query", "snapshot", "patterns", "mocs"):
            self.assertIn(key, payload)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(os.path.normcase(payload["workspace"]), os.path.normcase(str(ws)))
        self.assertEqual(payload["query"], "缓存击穿")
        self.assertTrue(payload["snapshot"].startswith("# 快照：demo"))
        self.assertEqual(payload["mocs"], ["moc-evolution.md"])
        self.assertTrue(payload["patterns"])
        self.assertEqual(payload["patterns"][0]["name"], "缓存击穿防护")
        self.assertEqual(tree_digest(self.root), before)

    def test_load_without_essence_exits_zero_and_only_warns(self):
        ws = self.root / "empty-ws"
        ws.mkdir()

        proc = run_et(["--workspace", str(ws), "--load"])

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("未找到进化库", proc.stdout)
        self.assertIn("不阻塞", proc.stdout)
        self.assertEqual(list(ws.iterdir()), [])  # 没有顺手建库


# --------------------------------------------------------------------------
# CLI：写入模式
# --------------------------------------------------------------------------
class WriteCliTest(unittest.TestCase):
    def setUp(self):
        self._cm = temp_workspace()
        self.root = self._cm.__enter__()
        self.addCleanup(self._cm.__exit__, None, None, None)

    def test_write_mode_without_task_exits_2_with_load_hint(self):
        ws = self.root / "ws"
        ws.mkdir()

        proc = run_et(["--workspace", str(ws)])

        self.assertEqual(proc.returncode, 2)
        hint = proc.stderr + proc.stdout
        self.assertIn("--task", hint)
        self.assertIn("--load", hint)

    def test_write_mode_creates_case_tree_and_defaults_to_unverified(self):
        ws = self.root / "ws"
        ws.mkdir()

        proc = run_et(["--workspace", str(ws), "--task", "写模式测试", "--stages", "Explore"])

        self.assertEqual(proc.returncode, 0, proc.stderr)
        essence = ws / ".essence"
        case_files = sorted((essence / "wiki" / "cases").glob("*.md"))
        self.assertEqual(len(case_files), 1)
        self.assertTrue((essence / "cases.jsonl").is_file())
        self.assertTrue((essence / "wiki" / "moc" / "moc-evolution.md").is_file())
        self.assertTrue((essence / "wiki" / "snapshots" / "latest.md").is_file())

        records = [json.loads(line) for line in
                   (essence / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(records), 1)
        case = records[0]
        self.assertEqual(case["schema_version"], 2)
        self.assertEqual(case["outcome"], "unverified")          # 默认不得自评成功
        self.assertEqual(case["process_verdict"], "NOT_RUN")
        self.assertEqual(case["stages"], ["Explore"])
        self.assertEqual(case["independent_evidence"], [])
        self.assertTrue((essence / case["report_path"]).is_file())
        self.assertIn(case["case_id"], case_files[0].name)

        # 报告里的机器可读契约与索引记录一致
        report = case_files[0].read_text(encoding="utf-8")
        self.assertIn(et_log.CASE_BEGIN, report)
        self.assertEqual(et_log.extract_case(report, case_files[0])["case_id"], case["case_id"])

        snapshot = (essence / "wiki" / "snapshots" / "latest.md").read_text(encoding="utf-8")
        self.assertIn("写模式测试", snapshot)
        self.assertIn(case["case_id"], snapshot)


# --------------------------------------------------------------------------
# Windows 控制台守卫
# --------------------------------------------------------------------------
class _RecordingStream:
    def __init__(self, is_tty):
        self._is_tty = is_tty
        self.reconfigured = []

    def isatty(self):
        return self._is_tty

    def reconfigure(self, **kwargs):
        self.reconfigured.append(kwargs)


class _StreamWithoutReconfigure:
    def isatty(self):
        return False


class SafeStdioTest(unittest.TestCase):
    def _call_with_streams(self, stdout, stderr):
        saved = (sys.stdout, sys.stderr)
        sys.stdout, sys.stderr = stdout, stderr
        try:
            et_log._force_safe_stdio()
        finally:
            sys.stdout, sys.stderr = saved

    def test_pipe_style_stream_is_reconfigured_to_utf8_without_raising(self):
        out, err = _RecordingStream(False), _RecordingStream(False)
        self._call_with_streams(out, err)
        self.assertEqual(out.reconfigured, [{"encoding": "utf-8", "errors": "replace"}])
        self.assertEqual(err.reconfigured, [{"encoding": "utf-8", "errors": "replace"}])

    def test_real_console_keeps_codepage_and_only_downgrades_errors(self):
        out, err = _RecordingStream(True), _RecordingStream(True)
        self._call_with_streams(out, err)
        self.assertEqual(out.reconfigured, [{"errors": "replace"}])
        self.assertNotIn("encoding", out.reconfigured[0])

    def test_stream_without_reconfigure_is_tolerated(self):
        # 任何 AttributeError/ValueError/OSError 都必须被吞掉，不能让记录流程崩
        self._call_with_streams(_StreamWithoutReconfigure(), _StreamWithoutReconfigure())


if __name__ == "__main__":
    unittest.main()
