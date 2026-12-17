#!/usr/bin/env python3
"""红线检查器：把思维质量红线的散文条款变成确定性筛查。

只做文本层面的筛查：不做语义裁决、不修改报告、不联网、不调用模型。
所有判定都是启发式，宁可漏报也不误报——它是筛网，不是法官。

退出码：0 无阻断项；2 至少一条阻断项；1 输入数据错误。
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

SCHEMA_VERSION = 1

RULE_ESSENCE_ENTITIES = "essence-entities"
RULE_ESSENCE_RELATION = "essence-relation"
RULE_ANALOGY_MISSING = "analogy-missing"
RULE_LOOP_INCOMPLETE = "loop-incomplete"
RULE_MISSING_ANCHOR = "missing-anchor"
RULE_UNVERIFIED_SUCCESS = "unverified-success"
RULE_SECTION_ABSENT = "section-absent"

BLOCKING = "blocking"
WARNING = "warning"

CASE_BEGIN = "<!-- ESSENCE-CASE-BEGIN -->"
CASE_END = "<!-- ESSENCE-CASE-END -->"


class DataError(Exception):
    """输入数据不可用：缺文件、读不动、JSON 解析失败。"""


def _force_safe_stdio() -> None:
    """stdout 非 tty 时按 UTF-8 输出；tty 时保留码页但降级不可编码字符。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


# ---------------------------------------------------------------------------
# 章节识别
# ---------------------------------------------------------------------------

HEADING_RE = re.compile(r"^(#{1,6})\s*(.*)$")
BULLET_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|[（(]\d+[)）]\s+|[①②③④⑤⑥⑦⑧⑨⑩]\s*)")
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|\-]+\|\s*$")

SECTION_SYNONYMS = {
    "essence": ("本质", "层级链", "essence", "共性抽象"),
    "choice": ("选型", "choice", "selection", "架构方案", "技术方案"),
    "loop": ("闭环", "loop", "拼装"),
    "conclusion": ("结论", "conclusion", "判断清单"),
    "evidence": ("证据", "独立核验", "独立验证", "verification", "evidence"),
    "anchor": ("锚点", "anchor"),
    "analogy": ("类比", "analogy"),
}
SECTION_PRIORITY = ("essence", "choice", "loop", "conclusion", "evidence", "anchor", "analogy")

REQUIRED_KINDS = ("essence", "choice", "loop", "conclusion")
KIND_LABELS = {
    "essence": "本质",
    "choice": "选型",
    "loop": "闭环",
    "conclusion": "结论",
    "evidence": "证据",
    "anchor": "锚点",
    "analogy": "类比",
}


def normalize_heading(title):
    """去掉编号、井号、加粗与尾部冒号，便于同义词匹配。"""
    text = (title or "").strip()
    text = text.strip("#*_ ").strip()
    text = re.sub(r"^[0-9]+(?:\.[0-9]+)*[.、)）]\s*", "", text)
    text = re.sub(r"^[（(]?[一二三四五六七八九十百]+[)）、.]\s*", "", text)
    text = re.sub(r"^[\s\-–—:：·]+", "", text)
    text = re.sub(r"[\s:：]+$", "", text)
    return text.strip()


def parse_sections(text):
    """按 ATX 标题切分，返回 [{'title','level','lines','kinds','primary'}]。"""
    sections = []
    current = {"title": "", "level": 0, "lines": []}
    in_fence = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            current["lines"].append(line)
            continue
        if not in_fence:
            match = HEADING_RE.match(line)
            if match:
                sections.append(current)
                current = {"title": match.group(2), "level": len(match.group(1)), "lines": []}
                continue
        current["lines"].append(line)
    sections.append(current)

    for section in sections:
        normalized = normalize_heading(section["title"]).lower()
        level = section.get("level") or 0
        kind_list = []
        for kind, synonyms in SECTION_SYNONYMS.items():
            if level >= 2:
                # 二级以下按包含匹配："四、结论与取舍" 也算结论章节
                hit = any(synonym in normalized for synonym in synonyms)
            else:
                # 一级标题通常整篇报告的名字（"…的闭环设计"），只接受精确同名
                hit = any(synonym == normalized for synonym in synonyms)
            if hit:
                kind_list.append(kind)
        section["kinds"] = kind_list
        section["primary"] = next((kind for kind in SECTION_PRIORITY if kind in kind_list), None)
    return sections


def collect_by_kind(sections):
    """同一 kind 的多个章节合并，并把下级子标题连同正文一起吸收进来。

    报告常写成 `## 选型` 下面挂 `### 方案 A` 的结构；子标题本身不是新章节，
    如果只按顶层切，父章节会变成空节，R3 就无从检查。
    """
    grouped = {}
    index = 0
    total = len(sections)
    while index < total:
        section = sections[index]
        primary = section.get("primary")
        if not primary:
            index += 1
            continue
        level = section.get("level") or 2
        bucket = grouped.setdefault(primary, {"title": section["title"], "lines": []})
        bucket["lines"].extend(section["lines"])
        cursor = index + 1
        while cursor < total and (sections[cursor].get("level") or 0) > level:
            child = sections[cursor]
            if child.get("primary") and child.get("primary") != primary:
                break  # 撞到另一个 kind 的章节，不是本节的子标题
            bucket["lines"].append("#" * max(3, (child.get("level") or 3)) + " " + child["title"])
            bucket["lines"].extend(child["lines"])
            cursor += 1
        index = cursor
    return grouped


# ---------------------------------------------------------------------------
# 词表：启发式
# ---------------------------------------------------------------------------

PARTICLES = set(
    "的地得了着过们于与和或就都也更最很将并且如若那这其该把被让使在到由为对从之但而却因故乃亦吧吗呢啊呀"
)

STOPWORDS = {
    "本质", "本质层", "本质关系", "思维", "逻辑", "结论", "判断", "东西", "事物",
    "层面", "角度", "视角", "方面", "内容", "情况", "问题", "方式", "关系",
}

RELATION_WORDS = {
    "是", "为", "属于", "依赖", "决定", "导致", "引起", "使得", "让", "使",
    "关系", "约束", "边界", "介于", "基于", "支撑", "源于", "来自", "等于",
    "不同于", "区别于", "之间", "关联", "耦合", "影响", "限制", "规定", "绑定",
    "交互", "作用", "机制", "构成", "组成", "包含", "包括", "形成", "产生",
    "依托", "映射", "转化", "取决于", "作用于", "受限于", "意味着", "体现了",
    "反映了", "源自", "派生", "演化为", "进化为", "决定于",
}

# 关系判定：多字词优先；单字词要求前面不是否定/转折字，避免把"不是""但是"当成关系。
_RELATION_ALTERNATIVES = sorted(
    (word for word in RELATION_WORDS if len(word) >= 2), key=len, reverse=True
) + ["是", "为", "让", "使"]
RELATION_RE = re.compile(
    r"(?<![不未没非无但而却或且])(" + "|".join(re.escape(word) for word in _RELATION_ALTERNATIVES) + r")"
)

# 分词连接词：用来把一句话切成实体候选片段。
CONNECTOR_MULTI = (
    "以及", "或者", "因为", "所以", "因此", "从而", "例如", "比如", "而且",
    "针对", "关于", "对于", "基于", "通过", "借助", "由于", "之间", "之上",
    "之中", "以下", "以上",
)
CONNECTOR_CHARS = set("与和及或在把被由从到为以对跟让使受则就都也更最很将并且如若那这其该")
SPLIT_RE = re.compile(
    "("
    + "|".join(
        [re.escape(word) for word in sorted(CONNECTOR_MULTI, key=len, reverse=True)]
        + [re.escape(char) for char in sorted(CONNECTOR_CHARS)]
    )
    + ")"
)

QUOTE_PAIRS = (("「", "」"), ("『", "』"), ("“", "”"), ("‘", "’"), ("《", "》"))
LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.+\-]{1,}")
LATIN_STOPWORDS = {
    "the", "and", "or", "of", "to", "in", "is", "are", "not", "for", "with",
    "on", "at", "by", "it", "this", "that", "as", "be", "an",
}

ENTITY_MAX_LEN = 12
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# 闭环五要素（同义词来自 SKILL.md 红线条款）
LOOP_ELEMENTS = (
    ("输入", ("输入", "起点")),
    ("变换", ("变换", "过程", "步骤")),
    ("产出", ("产出", "输出", "结果")),
    ("验证", ("验证", "核验", "验收")),
    ("沉淀", ("沉淀", "回写", "归档")),
)
WEAKEST_MARKERS = ("拿掉", "去掉", "移除", "砍掉", "最弱", "薄弱", "脆弱", "哪一环", "断链", "断了")

# 选型类比
ANALOGY_RE = re.compile(
    r"(?:类比|如同|好比|犹如|类似|相当于|analogy)\s*(?:[：:]|是|为|——|--|—)?\s*(?P<body>.+)",
    re.IGNORECASE | re.DOTALL,
)

ANCHOR_PATTERNS = (
    re.compile(r"https?://[^\s，。）)】]+"),
    re.compile(r"[A-Za-z0-9_\-./\\]+\.[A-Za-z0-9_]+:\d+"),
    re.compile(
        r"[A-Za-z0-9_\-./\\]*[A-Za-z0-9_\-]+\.(?:py|md|json|ya?ml|toml|ini|cfg|txt|log|sh|bat|ps1|"
        r"js|mjs|cjs|ts|tsx|jsx|vue|sql|csv|tsv|gz|zip|lock|xml|html)\b"
    ),
    re.compile(r"`[^`\n]+`"),
    re.compile(r"(?<![\u4e00-\u9fff])(?:证据|锚点|事实|来源|出处|依据|参考|实测|日志)\s*[:：]\s*\S"),
    re.compile(r"[《「『\"'][^》」』\"']*\d[^》」』\"']*[》」』\"']"),
    re.compile(
        r"\d+(?:\.\d+)?\s*(?:%|ms|秒|分钟|小时|天|条|个|次|倍|万|亿|元|人|台|行|KB|MB|GB|TB|qps|rps)",
        re.IGNORECASE,
    ),
    re.compile(r"第\s*\d+\s*行"),
)

SUCCESS_RE = re.compile(
    r"(验证成功|运行成功|执行成功|测试通过|验证通过|已通过|成功|validated-success|\bPASS\b)",
    re.IGNORECASE,
)
SUCCESS_PREFIX_NEGATIONS = (
    "不", "未", "没", "非", "无", "难以", "无法", "不能", "尚未", "未必", "并非", "没有", "避免", "排除",
)
SUCCESS_SUFFIX_STOP = ("率", "数", "量", "次", "条", "的", "了", "者")

INDEPENDENT_RE = re.compile(
    r"(独立核验|独立证据|独立验证|独立复核|independent\s+(?:verification|evidence|check|validation))",
    re.IGNORECASE,
)

PLACEHOLDER_EXACT = {
    "", "无", "n/a", "na", "tbd", "todo", "null", "none", "-", "—", "——",
    "()", "（）", "(无)", "（无）",
}


# ---------------------------------------------------------------------------
# 文本工具
# ---------------------------------------------------------------------------


def _strip_particles(text):
    """去掉首尾虚词，但保留至少一个字。"""
    value = (text or "").strip()
    changed = True
    while changed and value:
        changed = False
        if value and value[0] in PARTICLES:
            value = value[1:]
            changed = True
        if value and value[-1] in PARTICLES:
            value = value[:-1]
            changed = True
    return value


def _split_segments(text):
    return [segment for segment in SPLIT_RE.split(text) if segment and segment.strip()]


def _quoted_spans(text):
    spans = []
    for opener, closer in QUOTE_PAIRS:
        for match in re.finditer(re.escape(opener) + r"(.+?)" + re.escape(closer), text, flags=re.S):
            spans.append(match.group(1))
    for match in re.finditer(r"`([^`\n]+)`", text):
        spans.append(match.group(1))
    return spans


def _strip_quoted(text):
    result = text
    for opener, closer in QUOTE_PAIRS:
        result = re.sub(re.escape(opener) + r".+?" + re.escape(closer), " ", result, flags=re.S)
    result = re.sub(r"`[^`\n]+`", " ", result)
    return result


META_HEAD_RE = re.compile(r"^(?:核心)?本质(?:层)?\s*[：:是为]?\s*")
# 关系词既表达关系，也是实体之间的边界：切在它两侧，"A 决定 B" 才不会被当成一个事物。
RELATION_SPLIT_WORDS = sorted(
    [word for word in RELATION_WORDS if len(word) >= 2] + ["是", "为"], key=len, reverse=True
)


def _entity_parts(value, depth=0):
    """把片段按关系词切开，返回实体候选；空串、虚词、关系词本身都不算实体。"""
    value = _strip_particles(META_HEAD_RE.sub("", _strip_particles(value)))
    if len(value) < 2:
        return []
    if value in STOPWORDS or value in RELATION_WORDS:
        return []
    if depth < 2:
        for word in RELATION_SPLIT_WORDS:
            if word in value:
                left, right = value.split(word, 1)
                return _entity_parts(left, depth + 1) + _entity_parts(right, depth + 1)
    if len(value) > ENTITY_MAX_LEN or not CJK_RE.search(value):
        return []
    return [value]


def _plain_entities(text):
    entities = []
    for segment in _split_segments(text):
        entities.extend(_entity_parts(segment))
    for token in LATIN_TOKEN_RE.findall(text):
        lowered = token.lower()
        if lowered in LATIN_STOPWORDS or lowered.endswith("."):
            continue
        entities.append(token)
    return entities


def analyze_text(text):
    """启发式抽取 (entities, relations)。去重交给调用方。"""
    entities = []
    for span in _quoted_spans(text):
        entities.extend(_plain_entities(span))
    entities.extend(_plain_entities(_strip_quoted(text)))
    relations = RELATION_RE.findall(text)
    return entities, relations


def dedupe(values):
    seen = set()
    result = []
    for value in values:
        key = value.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(value.strip())
    return result


def excerpt(text, limit=160):
    flat = re.sub(r"\s+", " ", (text or "")).strip()
    if len(flat) <= limit:
        return flat
    return flat[:limit] + "..."


def violation(rule, section, detail, severity, text):
    return {
        "rule": rule,
        "section": section,
        "detail": detail,
        "severity": severity,
        "excerpt": excerpt(text),
    }


def is_placeholder(text):
    value = (text or "").strip()
    if value.lower() in PLACEHOLDER_EXACT:
        return True
    if value.startswith("无") or value.startswith("（无") or value.startswith("(无"):
        return True
    for marker in ("未记录", "待补", "待定", "未填写", "暂无"):
        if marker in value:
            return True
    return False


# ---------------------------------------------------------------------------
# Markdown 条目切分
# ---------------------------------------------------------------------------

META_CELLS = {"本质", "关系", "字段", "名称", "说明", "项", "序号", "要素", "内容", "类型", "备注", "所属"}


def _is_meta_cell(cell):
    value = _strip_particles(cell)
    return not value or value in META_CELLS or value in STOPWORDS


def split_entries(lines):
    """把章节正文切成条目：项目符号/编号/表格行/子标题各起一条，普通行做续行。"""
    entries = []
    current = None
    in_fence = False
    for raw in lines:
        text = raw.strip()
        if text.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not text:
            continue
        if TABLE_SEP_RE.match(text):
            continue
        if HEADING_RE.match(text):
            if current:
                entries.append(current)
            current = [re.sub(r"^#{1,6}\s*", "", text)]
            continue
        if TABLE_ROW_RE.match(text):
            if current:
                entries.append(current)
                current = None
            cells = [cell.strip() for cell in text.strip("|").split("|")]
            if all(_is_meta_cell(cell) for cell in cells):
                continue
            current = [" | ".join(cell for cell in cells if cell)]
            continue
        if BULLET_RE.match(text):
            if current:
                entries.append(current)
            current = [BULLET_RE.sub("", text)]
            continue
        if current is None:
            current = []
        current.append(text)
    if current:
        entries.append(current)
    return [entry for entry in ("\n".join(chunk).strip() for chunk in entries) if entry]


# ---------------------------------------------------------------------------
# 文档模型
# ---------------------------------------------------------------------------


def _empty_doc():
    return {
        "text": "",
        "sections": [],
        "essence": None,
        "choice": None,
        "loop": None,
        "conclusion": None,
        "success": None,
        "present": {kind: False for kind in REQUIRED_KINDS},
    }


def _loop_from_lines(lines):
    return {
        "lines": list(lines),
        "elements": {key: None for key, _synonyms in LOOP_ELEMENTS},
        "weakest_link": None,
        "explicit": False,
    }


def doc_from_markdown(text):
    sections = parse_sections(text)
    grouped = collect_by_kind(sections)
    doc = _empty_doc()
    doc["text"] = text
    doc["sections"] = sections
    if "essence" in grouped:
        doc["essence"] = [
            {"text": entry, "entities": None, "relation": None}
            for entry in split_entries(grouped["essence"]["lines"])
        ]
    if "choice" in grouped:
        doc["choice"] = [
            {"text": entry, "analogy": None} for entry in split_entries(grouped["choice"]["lines"])
        ]
    if "loop" in grouped:
        doc["loop"] = _loop_from_lines(grouped["loop"]["lines"])
    if "conclusion" in grouped:
        doc["conclusion"] = [
            {"text": entry, "anchor": None} for entry in split_entries(grouped["conclusion"]["lines"])
        ]
    for kind in REQUIRED_KINDS:
        doc["present"][kind] = kind in grouped
    return doc


CONTRACT_ALIASES = {
    "essence": ("essence", "essences", "chain", "levels", "本质", "本质链", "层级链"),
    "choice": ("choice", "choices", "selection", "selections", "选型"),
    "loop": ("loop", "closed_loop", "closedLoop", "闭环"),
    "conclusion": ("conclusion", "conclusions", "结论"),
    "success": ("success", "result", "结果", "验证结果"),
}
LOOP_KEY_ALIASES = {
    "输入": ("input", "输入", "起点"),
    "变换": ("transform", "transformation", "变换", "过程", "步骤"),
    "产出": ("output", "产出", "输出", "结果"),
    "验证": ("verify", "verification", "validation", "验证", "核验", "验收"),
    "沉淀": ("distill", "deposit", "archive", "沉淀", "回写", "归档"),
}
WEAKEST_KEY_ALIASES = ("weakest_link", "weakestLink", "weakest", "最弱一环", "最弱环节", "断点")


def _contract_lookup(contract, kind):
    holders = [contract]
    sections = contract.get("sections") if isinstance(contract, dict) else None
    if isinstance(sections, dict):
        holders.append(sections)
    for holder in holders:
        if not isinstance(holder, dict):
            continue
        for key in CONTRACT_ALIASES[kind]:
            if key in holder and holder[key] not in (None, "", [], {}):
                return holder[key]
    return None


def _as_entries(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    return []


def _parse_essence(value):
    entries = []
    for item in _as_entries(value):
        if isinstance(item, str):
            entries.append({"text": item, "entities": None, "relation": None})
            continue
        if not isinstance(item, dict):
            continue
        text = item.get("text") or item.get("statement") or item.get("content") or item.get("本质") or ""
        entities = item.get("entities") or item.get("事物") or item.get("objects")
        relation = item.get("relation") or item.get("关系")
        entries.append(
            {
                "text": str(text),
                "entities": [str(entity) for entity in entities] if isinstance(entities, list) else None,
                "relation": relation if isinstance(relation, str) else None,
            }
        )
    return entries or None


def _parse_choices(value):
    entries = []
    for item in _as_entries(value):
        if isinstance(item, str):
            entries.append({"text": item, "analogy": None})
            continue
        if not isinstance(item, dict):
            continue
        text = (
            item.get("text") or item.get("name") or item.get("title")
            or item.get("方案") or item.get("选型") or ""
        )
        analogy = item.get("analogy") or item.get("类比") or item.get("类比依据")
        entries.append({"text": str(text), "analogy": analogy if isinstance(analogy, str) else None})
    return entries or None


def _parse_loop(value):
    if not isinstance(value, dict):
        return None
    elements = {}
    for key, _synonyms in LOOP_ELEMENTS:
        found = None
        for alias in LOOP_KEY_ALIASES[key]:
            if alias in value and value[alias] not in (None, ""):
                found = value[alias]
                break
        elements[key] = found if isinstance(found, str) else None
    weakest = None
    for alias in WEAKEST_KEY_ALIASES:
        if alias in value and value[alias] not in (None, ""):
            weakest = value[alias]
            break
    flat_lines = []
    for key, _synonyms in LOOP_ELEMENTS:
        if elements.get(key):
            flat_lines.append(key + "：" + str(elements[key]))
    if weakest:
        flat_lines.append("最弱一环：" + str(weakest))
    return {
        "lines": flat_lines,
        "elements": elements,
        "weakest_link": weakest if isinstance(weakest, str) else None,
        "explicit": True,
    }


def _parse_conclusions(value):
    entries = []
    for item in _as_entries(value):
        if isinstance(item, str):
            entries.append({"text": item, "anchor": None})
            continue
        if not isinstance(item, dict):
            continue
        text = item.get("text") or item.get("statement") or item.get("结论") or ""
        anchor = item.get("anchor") or item.get("证据") or item.get("reference") or item.get("来源")
        entries.append({"text": str(text), "anchor": anchor if isinstance(anchor, str) else None})
    return entries or None


def _parse_success(value):
    if isinstance(value, str):
        return {"claimed": None, "verification": value, "explicit": True}
    if isinstance(value, bool):
        return {"claimed": value, "verification": None, "explicit": True}
    if not isinstance(value, dict):
        return None
    claimed = value.get("claimed")
    if not isinstance(claimed, bool):
        claimed = None
    verification = (
        value.get("independent_verification")
        or value.get("independentVerification")
        or value.get("independent_evidence")
        or value.get("独立核验")
        or value.get("独立证据")
        or value.get("verify")
    )
    if isinstance(verification, list):
        verification = "；".join(str(item) for item in verification if str(item).strip())
    if not isinstance(verification, str):
        verification = None
    if claimed is None:
        claimed = bool(verification and not is_placeholder(verification))
    return {"claimed": claimed, "verification": verification, "explicit": True}


def doc_from_contract(contract):
    if not isinstance(contract, dict):
        raise DataError("结构化契约必须是 JSON 对象")
    doc = _empty_doc()
    doc["text"] = json.dumps(contract, ensure_ascii=False, indent=2)
    essence = _contract_lookup(contract, "essence")
    if essence is not None:
        doc["essence"] = _parse_essence(essence)
    choice = _contract_lookup(contract, "choice")
    if choice is not None:
        doc["choice"] = _parse_choices(choice)
    loop = _contract_lookup(contract, "loop")
    if loop is not None:
        doc["loop"] = _parse_loop(loop)
    conclusion = _contract_lookup(contract, "conclusion")
    if conclusion is not None:
        doc["conclusion"] = _parse_conclusions(conclusion)
    success = _contract_lookup(contract, "success")
    if success is not None:
        doc["success"] = _parse_success(success)
    for kind in REQUIRED_KINDS:
        doc["present"][kind] = doc[kind] is not None
    return doc


def is_upstream_case_contract(contract):
    if not isinstance(contract, dict):
        return False
    if "sections" in contract:
        return False
    return "case_id" in contract or "outcome" in contract


def doc_from_case_contract(contract):
    """把 et_log.py 写的案例契约映射到本检查器的文档模型。"""
    doc = _empty_doc()
    doc["text"] = json.dumps(contract, ensure_ascii=False, indent=2)
    chain = contract.get("chain")
    if isinstance(chain, str) and chain.strip():
        levels = [item.strip() for item in re.split(r"→|->|=>", chain) if item.strip()]
        if levels:
            doc["essence"] = [{"text": level, "entities": None, "relation": None} for level in levels]
    outcomes = []
    for key in ("expected_result", "observed_result"):
        value = contract.get(key)
        if isinstance(value, str) and value.strip():
            outcomes.append({"text": value, "anchor": None})
    if outcomes:
        doc["conclusion"] = outcomes
    outcome = str(contract.get("outcome") or "")
    production = str(contract.get("production_result") or "")
    evidence = contract.get("independent_evidence")
    if isinstance(evidence, list):
        evidence_text = "；".join(str(item) for item in evidence if str(item).strip())
    elif isinstance(evidence, str):
        evidence_text = evidence
    else:
        evidence_text = None
    claimed = outcome == "validated-success" or production == "success"
    doc["success"] = {"claimed": claimed, "verification": evidence_text, "explicit": True}
    for kind in REQUIRED_KINDS:
        doc["present"][kind] = doc[kind] is not None
    return doc


def extract_contract_block(text):
    """优先取 ESSENCE-CASE 标记内的 JSON；否则取全文唯一的 json 代码块。"""
    marked = re.search(
        re.escape(CASE_BEGIN) + r"\s*```json\s*(\{.*?\})\s*```\s*" + re.escape(CASE_END),
        text,
        flags=re.S,
    )
    if marked:
        payload = marked.group(1)
    else:
        blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.S)
        if len(blocks) != 1:
            raise DataError("案例文件必须包含唯一的 JSON 契约块（或 ESSENCE-CASE 标记块）")
        payload = blocks[0]
    try:
        return json.loads(payload)
    except json.JSONDecodeError as exc:
        raise DataError("案例契约不是合法 JSON：%s" % exc)


def merge_docs(contract_doc, markdown_doc):
    """契约优先、正文补空：契约给了某类章节就用契约，否则用正文。"""
    merged = _empty_doc()
    merged["text"] = markdown_doc.get("text") or contract_doc.get("text") or ""
    merged["sections"] = markdown_doc.get("sections") or []
    for key in ("essence", "choice", "loop", "conclusion", "success"):
        merged[key] = contract_doc.get(key) if contract_doc.get(key) is not None else markdown_doc.get(key)
    for kind in REQUIRED_KINDS:
        merged["present"][kind] = bool(
            contract_doc.get("present", {}).get(kind) or markdown_doc.get("present", {}).get(kind)
        )
    return merged


# ---------------------------------------------------------------------------
# 规则检查
# ---------------------------------------------------------------------------


def _strip_essence_prefix(text):
    """去掉「本质：」「本质是」这类前缀，重复出现时逐层剥掉。"""
    current = text
    for _ in range(3):
        stripped = re.sub(r"^\s*(?:核心)?本质(?:层)?\s*[：:是为]?\s*", "", current)
        if stripped == current:
            break
        current = stripped
    return current


def check_essence(doc, violations, ran):
    statements = doc.get("essence")
    if statements is None:
        return
    ran.append(RULE_ESSENCE_ENTITIES)
    ran.append(RULE_ESSENCE_RELATION)
    for index, statement in enumerate(statements, start=1):
        raw_text = statement.get("text") or ""
        body = _strip_essence_prefix(raw_text)
        declared_entities = statement.get("entities")
        if declared_entities is None:
            entities, _ = analyze_text(body)
        else:
            entities = list(declared_entities)
        # 关系在原始句子上判定："本质是X" 的系词也算关系词，不能被前缀剥离吃掉。
        relations = RELATION_RE.findall(raw_text)
        distinct = dedupe(entities)
        if len(distinct) < 2:
            detail = "第 %d 条本质只指认了 %d 个事物（红线要求至少 2 个不同事物）" % (index, len(distinct))
            if distinct:
                detail += "；启发式识别到：" + "、".join(distinct)
            violations.append(violation(RULE_ESSENCE_ENTITIES, "本质", detail, BLOCKING, raw_text))
        declared_relation = statement.get("relation")
        if declared_relation is None:
            has_relation = bool(relations)
        else:
            has_relation = bool(declared_relation.strip())
        if not has_relation:
            detail = "第 %d 条本质没有可识别的关系指示词（是/属于/依赖/决定/导致/关系/约束/边界/介于…）" % index
            violations.append(violation(RULE_ESSENCE_RELATION, "本质", detail, BLOCKING, raw_text))


def _entry_name(text):
    head = re.split(r"[：:|。\n]", text, maxsplit=1)[0]
    return re.sub(r"\s+", "", head)


def _has_inline_analogy(text):
    for match in ANALOGY_RE.finditer(text):
        body = match.group("body").strip().lstrip("：:—－-*_ ").strip()
        head = re.split(r"[。；;]", body, maxsplit=1)[0].strip()
        if len(head) < 2 or is_placeholder(head):
            continue
        if not re.search(r"[\w\u4e00-\u9fff]", head):
            continue
        return True
    return False


def _analogy_section_lines(doc):
    grouped = collect_by_kind(doc.get("sections") or [])
    return grouped.get("analogy", {}).get("lines", [])


def check_analogy(doc, violations, ran):
    choices = doc.get("choice")
    if choices is None:
        return
    ran.append(RULE_ANALOGY_MISSING)
    fallback_lines = _analogy_section_lines(doc)
    for index, entry in enumerate(choices, start=1):
        text = entry.get("text") or ""
        declared = entry.get("analogy")
        if declared is not None:
            if declared.strip() and not is_placeholder(declared):
                continue
            violations.append(
                violation(RULE_ANALOGY_MISSING, "选型", "第 %d 条选型的类比字段为空" % index, BLOCKING, text)
            )
            continue
        if _has_inline_analogy(text):
            continue
        name = _entry_name(text)
        hit = False
        if len(name) >= 2:
            for line in fallback_lines:
                if name in re.sub(r"\s+", "", line) and _has_inline_analogy(line):
                    hit = True
                    break
        if hit:
            continue
        violations.append(
            violation(
                RULE_ANALOGY_MISSING,
                "选型",
                "第 %d 条选型没有类比依据（红线：每个架构选型必须给出一个类比，且类比正文非空）" % index,
                BLOCKING,
                text,
            )
        )


def _definition_style(lines, synonyms):
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        stripped = re.sub(r"^#{1,6}\s*", "", stripped)
        stripped = BULLET_RE.sub("", stripped).strip("*_ ")
        for synonym in synonyms:
            if not stripped.startswith(synonym):
                continue
            rest = stripped[len(synonym):].lstrip("*_ ")
            if not rest or rest[0] in "：:是为一—－-（(＝=":
                return True
    return False


def _loose_present(lines, synonyms, weakest_lines):
    for line in lines:
        if line.strip() in weakest_lines:
            continue
        if any(synonym in line for synonym in synonyms):
            return True
    return False


def check_loop(doc, violations, ran):
    loop = doc.get("loop")
    if loop is None:
        return
    ran.append(RULE_LOOP_INCOMPLETE)
    lines = loop.get("lines") or []
    weakest_lines = {line.strip() for line in lines if any(marker in line for marker in WEAKEST_MARKERS)}
    explicit = loop.get("explicit")

    if not explicit:
        strict = {key: _definition_style(lines, synonyms) for key, synonyms in LOOP_ELEMENTS}
        use_loose = not any(strict.values())
        present = {}
        for key, synonyms in LOOP_ELEMENTS:
            present[key] = _loose_present(lines, synonyms, weakest_lines) if use_loose else strict[key]
    else:
        present = {}
        for key, _synonyms in LOOP_ELEMENTS:
            value = (loop.get("elements") or {}).get(key)
            present[key] = bool(value and str(value).strip() and not is_placeholder(str(value)))

    synonyms_by_key = dict(LOOP_ELEMENTS)
    for key, _synonyms in LOOP_ELEMENTS:
        if present.get(key):
            continue
        detail = "闭环缺少要素「%s」（可接受同义词：%s）" % (key, "/".join(synonyms_by_key[key]))
        violations.append(violation(RULE_LOOP_INCOMPLETE, "闭环", detail, BLOCKING, "\n".join(lines)))

    weakest = loop.get("weakest_link")
    if explicit:
        has_weakest = bool(weakest and str(weakest).strip() and not is_placeholder(str(weakest)))
    else:
        has_weakest = bool(weakest_lines)
    if not has_weakest:
        violations.append(
            violation(
                RULE_LOOP_INCOMPLETE,
                "闭环",
                "闭环没有指明最弱一环（红线：必须写出「如果拿掉哪一环，闭环就断」）",
                BLOCKING,
                "\n".join(lines),
            )
        )


def find_anchor(text):
    for pattern in ANCHOR_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(0)
    return None


def check_anchor(doc, violations, ran):
    conclusions = doc.get("conclusion")
    if conclusions is None:
        return
    ran.append(RULE_MISSING_ANCHOR)
    for index, entry in enumerate(conclusions, start=1):
        text = entry.get("text") or ""
        declared = entry.get("anchor")
        if declared is None:
            hit = find_anchor(text)
        elif declared.strip() and not is_placeholder(declared):
            hit = declared.strip()
        else:
            hit = None
        if hit:
            continue
        violations.append(
            violation(
                RULE_MISSING_ANCHOR,
                "结论",
                "第 %d 条结论没有事实锚点（需 file:line、URL、命令输出、数据集、代码记号或显式「证据：」标签）" % index,
                BLOCKING,
                text,
            )
        )


def success_claims(text):
    text = text or ""
    claims = []
    for match in SUCCESS_RE.finditer(text):
        token = match.group(0)
        prefix = text[max(0, match.start() - 8): match.start()].strip()
        if any(negation in prefix for negation in SUCCESS_PREFIX_NEGATIONS):
            continue
        suffix = text[match.end(): match.end() + 2].strip()
        if suffix and suffix[0] in SUCCESS_SUFFIX_STOP:
            continue
        claims.append(token)
    return claims


def _is_evidence_value(value):
    """证据值必须有内容；只重复一句"成功了"而没有锚点的，不算证据。"""
    head = re.split(r"[。；;]", (value or "").strip(), maxsplit=1)[0].strip()
    if len(head) < 2 or is_placeholder(head):
        return False
    if success_claims(head) and not find_anchor(head):
        return False
    return True


def has_independent_evidence(text):
    text = text or ""
    for match in INDEPENDENT_RE.finditer(text):
        tail = text[match.end():]
        same_line = tail.split("\n", 1)[0].strip()
        if _is_evidence_value(same_line):
            return True
        rest = tail.split("\n", 1)[1] if "\n" in tail else ""
        for line in rest.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                break
            stripped = BULLET_RE.sub("", stripped).strip()
            if stripped and _is_evidence_value(stripped):
                return True
    return False


def check_success(doc, violations, ran):
    ran.append(RULE_UNVERIFIED_SUCCESS)
    explicit = doc.get("success")
    text = doc.get("text") or ""
    if explicit is not None:
        claimed = explicit.get("claimed")
        if claimed is False:
            return
        if claimed is None and not success_claims(text):
            return
        verification = explicit.get("verification")
        if verification and not is_placeholder(verification):
            return
        violations.append(
            violation(
                RULE_UNVERIFIED_SUCCESS,
                "全文",
                "报告声明成功，但没有独立核验引用（红线：禁止伪成功，流程 PASS 与自评不算独立证据）",
                BLOCKING,
                verification or text,
            )
        )
        return
    claims = success_claims(text)
    if not claims:
        return
    if has_independent_evidence(text):
        return
    position = text.find(claims[0])
    start = max(0, position - 60)
    violations.append(
        violation(
            RULE_UNVERIFIED_SUCCESS,
            "全文",
            "报告声明成功（例：%s），但没有独立核验引用（关键词：独立核验/独立证据/independent）" % claims[0],
            BLOCKING,
            text[start: position + 60],
        )
    )


def check_sections(doc, violations):
    present = doc.get("present") or {}
    for kind in REQUIRED_KINDS:
        if present.get(kind):
            continue
        synonyms = SECTION_SYNONYMS[kind]
        violations.append(
            violation(
                RULE_SECTION_ABSENT,
                KIND_LABELS[kind],
                "未找到%s章节（可接受标题同义词：%s），本章节相关红线无法核验"
                % (KIND_LABELS[kind], "/".join(synonyms)),
                WARNING,
                "",
            )
        )


# ---------------------------------------------------------------------------
# 编排
# ---------------------------------------------------------------------------


def run_checks(doc):
    violations = []
    ran = []
    check_sections(doc, violations)
    check_essence(doc, violations, ran)
    check_analogy(doc, violations, ran)
    check_loop(doc, violations, ran)
    check_anchor(doc, violations, ran)
    check_success(doc, violations, ran)
    return violations, ran


def render_result(source, mode, violations, ran):
    blocking = sum(1 for item in violations if item["severity"] == BLOCKING)
    warning = sum(1 for item in violations if item["severity"] == WARNING)
    return {
        "schema_version": SCHEMA_VERSION,
        "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": source,
        "mode": mode,
        "checks_run": ran,
        "violations": violations,
        "summary": {"blocking": blocking, "warning": warning, "passed": blocking == 0},
    }


def render_text(result):
    lines = []
    lines.append("红线检查：%s（模式 %s）" % (result.get("source"), result.get("mode")))
    summary = result.get("summary") or {}
    lines.append(
        "阻断 %s 项 / 警告 %s 项 / %s"
        % (
            summary.get("blocking", 0),
            summary.get("warning", 0),
            "通过" if summary.get("passed") else "未通过",
        )
    )
    lines.append("已执行规则：%s" % (", ".join(result.get("checks_run") or []) or "无"))
    if not result.get("violations"):
        lines.append("没有发现违规。")
        return "\n".join(lines)
    for index, item in enumerate(result["violations"], start=1):
        label = "阻断" if item["severity"] == BLOCKING else "警告"
        lines.append(
            "%d. [%s] %s（%s）：%s" % (index, label, item["rule"], item["section"], item["detail"])
        )
        if item.get("excerpt"):
            lines.append("   摘录：%s" % item["excerpt"])
    return "\n".join(lines)


def read_input(path):
    if path == "-":
        buffer = getattr(sys.stdin, "buffer", None)
        if buffer is not None:
            return buffer.read().decode("utf-8", "replace")
        return sys.stdin.read()
    target = Path(path)
    if not target.exists():
        raise DataError("输入文件不存在：" + path)
    if target.is_dir():
        raise DataError("输入路径是目录而不是文件：" + path)
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise DataError("无法读取输入文件：%s（%s）" % (path, exc))


def parse_json_input(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise DataError("JSON 解析失败：%s" % exc)


def build_doc(args):
    if args.json_path:
        contract = parse_json_input(read_input(args.json_path))
        if is_upstream_case_contract(contract):
            return doc_from_case_contract(contract), "json"
        return doc_from_contract(contract), "json"
    if args.case:
        text = read_input(args.case)
        contract = extract_contract_block(text)
        markdown_doc = doc_from_markdown(text)
        if is_upstream_case_contract(contract):
            contract_doc = doc_from_case_contract(contract)
        else:
            contract_doc = doc_from_contract(contract)
        return merge_docs(contract_doc, markdown_doc), "case"
    return doc_from_markdown(read_input(args.report)), "report"


def main() -> int:
    _force_safe_stdio()
    parser = argparse.ArgumentParser(
        description="思维质量红线检查器：把本质/选型/闭环/证据四条红线变成确定性筛查（启发式，不修改报告）"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--report", help="Markdown 思维报告路径；- 表示从 stdin 读取")
    group.add_argument("--case", help="案例 Markdown 路径，自动提取其中的 JSON 契约块；- 表示 stdin")
    group.add_argument("--json", dest="json_path", help="结构化契约 JSON 路径；- 表示 stdin")
    parser.add_argument("--format", choices=("json", "text"), default="json", help="输出格式，默认 json")
    parser.add_argument("--strict", action="store_true", help="把 warning 也当作阻断（退出码 2）")
    args = parser.parse_args()

    if args.json_path:
        source, mode = args.json_path, "json"
    elif args.case:
        source, mode = args.case, "case"
    else:
        source, mode = args.report, "report"

    try:
        doc, mode = build_doc(args)
        violations, ran = run_checks(doc)
    except DataError as exc:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": source,
            "mode": mode,
            "checks_run": [],
            "error": str(exc),
            "violations": [],
            "summary": {"blocking": 0, "warning": 0, "passed": False},
        }
        if args.format == "text":
            print("红线检查：%s" % source)
            print("数据错误：%s" % exc)
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1

    result = render_result(source, mode, violations, ran)
    if args.format == "text":
        print(render_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))

    if result["summary"]["blocking"]:
        return 2
    if args.strict and result["summary"]["warning"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
