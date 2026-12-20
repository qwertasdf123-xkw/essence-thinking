#!/usr/bin/env python3
"""编译、校验和重路由 essence-thinking 任务策略契约。

场景选择与置信度默认由任务文本计算得出：脚本对全部场景的 keywords/signals/anti_signals
打分，按分数分布推导置信度；调用方显式传入 --scene/--confidence 时按 provided 记录来源。
契约写入来源信息（schema 版本、技能版本、策略文件 sha256、生成者、token 估算），
并可用校准样本收缩 ESSENCE 深度。
"""
import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ESSENCE_ORDER = ["Explore", "Strip", "Stack", "Extract", "Network", "Consolidate", "Evolve"]
LEVEL_ORDER = ["L0", "L1", "L2", "L3"]
PLUGIN_DIR = Path(__file__).resolve().parent.parent
STRATEGY_DIR = PLUGIN_DIR / "strategies"
SKILL_ROOT = PLUGIN_DIR.parent.parent
VERSION_FILE = SKILL_ROOT / "VERSION"

GENERATED_BY = "task-strategy/scripts/strategy.py"
CONTRACT_SCHEMA_VERSION = 2
SCENE_TOKEN_BUDGET = 500
CONTRACT_TOKEN_BUDGET = 1500
SCORE_SATURATION = 3.0
WEIGHT_KEYWORD = 1.0
WEIGHT_SIGNAL = 0.6
WEIGHT_ANTI_SIGNAL = -1.0
CONFIDENCE_HIGH_SCORE = 0.60
CONFIDENCE_HIGH_MARGIN = 0.15
CONFIDENCE_MEDIUM_SCORE = 0.30
CALIBRATE_TARGET = 0.60
CALIBRATE_MIN_SAMPLES = 3
OUTCOME_SUCCESS = "validated-success"
OUTCOME_FAILURE = "validated-failure"
MEASURED_OUTCOMES = {OUTCOME_SUCCESS, OUTCOME_FAILURE}
CONTRACT_REQUIRED = {
    "route_id", "task", "scene", "essence_path", "wiki_view", "retrieval",
    "verification", "reroute_when", "budget", "status", "revision", "history",
}
CONTRACT_ALLOWED = CONTRACT_REQUIRED | {
    "cognitive_input","capabilities","context_items","active_context_ids","project_revision","inquiry",
    "schema_version", "clarification_required", "strategy_version",
    "strategies_sha256", "generated_by", "estimated_tokens", "scene_selection",
    "calibration",
}
CONTRACT_PROVENANCE = (
    "schema_version", "strategy_version", "strategies_sha256", "generated_by", "estimated_tokens",
)
TRIM_ORDER = (
    ("retrieval", "strategy"),
    ("verification", "required_evidence"),
    ("wiki_view", "drill_down_when"),
)
CJK_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
CJK_RUN_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
LATIN_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9+#_-]*")


def unique(items):
    return list(dict.fromkeys(items))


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


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取 JSON：{path}：{exc}") from exc


def skill_version():
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "unknown"
    except OSError:
        return "unknown"


def strategy_path(name):
    return STRATEGY_DIR / f"{name}.json"


def file_sha256(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError as exc:
        raise ValueError(f"无法读取文件：{path}：{exc}") from exc


def load_strategy(name):
    path = strategy_path(name)
    if not path.is_file():
        available = ", ".join(p.stem for p in sorted(STRATEGY_DIR.glob("*.json")))
        raise ValueError(f"未知场景 '{name}'；可选：{available}")
    data = load_json(path)
    validate_strategy(data, path)
    return data


def load_all_strategies():
    strategies = {}
    for path in sorted(STRATEGY_DIR.glob("*.json")):
        data = load_json(path)
        validate_strategy(data, path)
        strategies[path.stem] = data
    if not strategies:
        raise ValueError(f"策略目录为空：{STRATEGY_DIR}")
    return strategies


def validate_strategy(data, path="策略", require_consolidate=True):
    required = {"essence_path", "wiki", "retrieval", "verification", "reroute_when"}
    missing = required - set(data)
    if missing:
        raise ValueError(f"{path} 缺字段：{sorted(missing)}")
    path_set = set(data["essence_path"])
    required_stages = {"Explore", "Consolidate"} if require_consolidate else {"Explore"}
    if not path_set <= set(ESSENCE_ORDER) or not required_stages <= path_set:
        raise ValueError(f"{path} 的 essence_path 缺少必需阶段或使用非法阶段")
    if data["essence_path"] != [s for s in ESSENCE_ORDER if s in path_set]:
        raise ValueError(f"{path} 的 ESSENCE 阶段顺序错误")
    if data["wiki"].get("max_level") not in LEVEL_ORDER:
        raise ValueError(f"{path} 的 Wiki 层级非法")
    if not data["retrieval"].get("stop_when"):
        raise ValueError(f"{path} 必须声明检索停止条件")
    if not data["verification"].get("required_evidence"):
        raise ValueError(f"{path} 必须声明证据要求")
    for field in ("keywords", "signals", "anti_signals"):
        values = data.get(field, [])
        if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
            raise ValueError(f"{path} 的 {field} 必须是字符串列表")


# ---------------------------------------------------------------- 场景评分


def tokenize(text):
    """把任务文本切成拉丁词与中文二元组，作为场景匹配的词表。"""
    tokens = set()
    for match in LATIN_PATTERN.finditer(text or ""):
        token = match.group(0).lower().strip("._-")
        if token:
            tokens.add(token)
    for run in CJK_RUN_PATTERN.findall(text or ""):
        if len(run) == 1:
            tokens.add(run)
            continue
        for index in range(len(run) - 1):
            tokens.add(run[index:index + 2])
    return tokens


def normalize_text(text):
    return re.sub(r"\s+", "", (text or "").lower())


def match_entry(entry, tokens, normalized):
    """中文条目按子串或二元组匹配，拉丁条目按词集合匹配。"""
    value = (entry or "").strip()
    if not value:
        return False
    if CJK_PATTERN.search(value):
        if value.lower() in normalized:
            return True
        bigrams = [value[index:index + 2] for index in range(len(value) - 1)]
        return bool(bigrams) and all(item in tokens for item in bigrams)
    words = [word for word in re.split(r"[^a-z0-9]+", value.lower()) if word]
    return bool(words) and all(word in tokens for word in words)


def score_scenes(task_text, strategies):
    """对全部场景打分，返回按分数降序、同分按场景名升序的列表。"""
    tokens = tokenize(task_text)
    normalized = normalize_text(task_text)
    ranked = []
    for name in sorted(strategies):
        data = strategies[name]
        matched = []
        raw = 0.0
        for entry in data.get("keywords") or []:
            if match_entry(entry, tokens, normalized):
                matched.append(f"keyword:{entry}")
                raw += WEIGHT_KEYWORD
        for entry in data.get("signals") or []:
            if match_entry(entry, tokens, normalized):
                matched.append(f"signal:{entry}")
                raw += WEIGHT_SIGNAL
        for entry in data.get("anti_signals") or []:
            if match_entry(entry, tokens, normalized):
                matched.append(f"anti:{entry}")
                raw += WEIGHT_ANTI_SIGNAL
        score = max(0.0, min(1.0, raw / SCORE_SATURATION))
        ranked.append({
            "scene": name,
            "score": round(score, 4),
            "raw": round(raw, 4),
            "matched": matched,
        })
    ranked.sort(key=lambda item: (-item["score"], item["scene"]))
    return ranked


def score_details(ranked, primary):
    scores = {item["scene"]: item["score"] for item in ranked}
    primary_score = scores.get(primary, 0.0)
    others = [item["score"] for item in ranked if item["scene"] != primary]
    best_other = max(others) if others else 0.0
    return {
        "primary_score": round(primary_score, 4),
        "best_other": round(best_other, 4),
        "margin": round(primary_score - best_other, 4),
    }


def compute_confidence(ranked, primary):
    """由分数分布推导置信度；无可用信号时抛错，要求调用方显式表态。"""
    details = score_details(ranked, primary)
    if details["primary_score"] <= 0:
        raise ValueError(
            f"无法计算置信度：场景 '{primary}' 在任务文本中没有任何关键词命中；"
            "请显式传入 --confidence，或改用与任务匹配的 --scene"
        )
    if details["primary_score"] >= CONFIDENCE_HIGH_SCORE and details["margin"] >= CONFIDENCE_HIGH_MARGIN:
        level = "high"
    elif details["primary_score"] >= CONFIDENCE_MEDIUM_SCORE:
        level = "medium"
    else:
        level = "low"
    return level, details


# ---------------------------------------------------------------- 预算估算


def estimate_tokens(text):
    """粗略 token 估算：中文按 2 字符 1 token，拉丁按词计，其余字符按 4 字符 1 token。"""
    if not text:
        return 0
    cjk = len(CJK_PATTERN.findall(text))
    latin_words = len(LATIN_PATTERN.findall(text))
    other = len(re.sub(r"[\s\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaffA-Za-z0-9+#._-]", "", text))
    return int(math.ceil(cjk / 2 + latin_words * 1.3 + other / 4))


def estimate_contract_tokens(contract):
    return estimate_tokens(json.dumps(contract, ensure_ascii=False, indent=2))


def trim_to_budget(contract, max_tokens):
    """按固定顺序裁剪：检索策略 → 证据要求 → 下钻条件，每类至少保留 1 项。"""
    trimmed = []
    for group, key in TRIM_ORDER:
        items = contract.get(group, {}).get(key)
        if not isinstance(items, list) or len(items) <= 1:
            continue
        while len(items) > 1 and estimate_contract_tokens(contract) > max_tokens:
            removed = items.pop()
            trimmed.append(f"{group}.{key}={removed}")
    return trimmed


def stamp_estimated_tokens(contract):
    """把最终契约的 token 估算写回契约本身（迭代到稳定）。"""
    contract["estimated_tokens"] = 0
    for _ in range(4):
        tokens = estimate_contract_tokens(contract)
        if contract["estimated_tokens"] == tokens:
            break
        contract["estimated_tokens"] = tokens
    return contract


# ---------------------------------------------------------------- 校准


def load_cases(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"无法读取案例文件：{path}：{exc}") from exc
    records = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"案例文件第 {lineno} 行不是合法 JSON：{exc}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"案例文件第 {lineno} 行不是 JSON 对象")
        records.append(record)
    return records


def wilson_lower(successes, total, z=1.96):
    """Wilson 置信区间下界（95%），小样本下仍保守。"""
    if total <= 0:
        return 0.0
    ratio = successes / total
    denominator = 1 + z * z / total
    center = ratio + z * z / (2 * total)
    margin = z * math.sqrt(ratio * (1 - ratio) / total + z * z / (4 * total * total))
    return max(0.0, (center - margin) / denominator)


def attribute_scene(record, primary, task, route_id):
    """案例归属：显式 scene 优先，其次按 route_id、task 归到主场景。"""
    scene = record.get("scene")
    if isinstance(scene, str) and scene.strip():
        return scene.strip()
    record_route = record.get("route_id")
    if record_route and route_id and record_route == route_id:
        return primary
    record_task = record.get("task")
    if record_task and task and record_task == task:
        return primary
    return None


def stage_subset(record, stages):
    recorded = record.get("stages")
    if not isinstance(recorded, list):
        return False
    return set(stages) <= set(recorded)


def candidate_paths(declared):
    """允许收缩到的候选路径：声明路径中仍含 Explore 与 Consolidate 的前缀，短在前。"""
    candidates = []
    for size in range(1, len(declared) + 1):
        prefix = declared[:size]
        if "Explore" in prefix and "Consolidate" in prefix:
            candidates.append(prefix)
    return candidates


def calibrate_scene(cases, declared, target, min_samples):
    """挑最短且证据下界仍达标的 essence_path；无达标者回落到声明路径。"""
    depths = []
    for prefix in candidate_paths(declared):
        evidence = [case for case in cases if stage_subset(case, prefix)]
        successes = sum(1 for case in evidence if case.get("outcome") == OUTCOME_SUCCESS)
        total = sum(1 for case in evidence if case.get("outcome") in MEASURED_OUTCOMES)
        depths.append({
            "depth": len(prefix),
            "path": prefix,
            "n": total,
            "successes": successes,
            "wilson_lower": round(wilson_lower(successes, total), 4),
        })
    chosen = declared
    for item in depths:
        if item["n"] >= min_samples and item["wilson_lower"] >= target:
            chosen = item["path"]
            break
    successes = sum(1 for case in cases if case.get("outcome") == OUTCOME_SUCCESS)
    total = sum(1 for case in cases if case.get("outcome") in MEASURED_OUTCOMES)
    return chosen, {
        "n": total,
        "successes": successes,
        "rate": round(successes / total, 4) if total else 0.0,
        "wilson_lower": round(wilson_lower(successes, total), 4),
        "depth": len(chosen),
        "path": chosen,
        "declared_path": declared,
        "applied": chosen != declared,
        "depths": depths,
    }


def build_calibration(records, primary, secondaries, strategies, task, route_id,
                      target, min_samples, cases_path):
    used = [primary] + [name for name in secondaries if name != primary]
    buckets = {}
    for record in records:
        scene = attribute_scene(record, primary, task, route_id)
        if scene is None or scene not in strategies:
            continue
        buckets.setdefault(scene, []).append(record)
    scenes = {}
    paths = {}
    for name in used:
        cases = buckets.get(name, [])
        if not cases:
            continue
        declared = strategies[name]["essence_path"]
        chosen, stats = calibrate_scene(cases, declared, target, min_samples)
        paths[name] = chosen
        scenes[name] = stats
    block = {
        "source": str(cases_path),
        "cases_sha256": file_sha256(cases_path),
        "target": target,
        "min_samples": min_samples,
        "scenes": scenes,
    }
    return block, paths


# ---------------------------------------------------------------- 契约编译


def new_route_id(task):
    digest = hashlib.sha256(task.encode("utf-8")).hexdigest()[:8]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"route-{stamp}-{digest}"


def resolve_secondary(args, previous, primary):
    """附属场景：显式给出的去重；缺省或为空时继承已有契约的附属场景。"""
    if getattr(args, "clear_secondary", False):
        raw = []
    elif not args.secondary:
        previous_scene = previous.get("scene", {}) if previous else {}
        raw = list(previous_scene.get("secondary") or [])
    else:
        raw = list(args.secondary)
    return unique(name for name in raw if name != primary)


def matched_labels(item):
    return [entry.split(":", 1)[1] for entry in item.get("matched", []) if ":" in entry]


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def update_context(previous, delta):
    """Apply explicit per-key changes. Never infer a deletion from omission."""
    current = dict(previous or {})
    if not isinstance(delta, dict):
        raise ValueError("context delta must be an object")
    for key, entry in delta.items():
        if not nonempty(key) or not isinstance(entry, dict) or not nonempty(entry.get("anchor")):
            raise ValueError("context needs an id and anchor")
        if key in current:
            if entry.get("replaces") != current[key]["anchor"] or not nonempty(entry.get("reason")):
                raise ValueError("context change needs replaces and reason: " + key)
        elif "replaces" in entry or entry.get("retired"):
            raise ValueError("unknown context id: " + key)
        if entry.get("retired") is True:
            current[key] = entry
            continue
        if entry.get("kind") not in ("goal","constraint","preference","assumption","question","test","use"):
            raise ValueError("invalid context kind: " + key)
        if not nonempty(entry.get("text")):
            raise ValueError("missing context text: " + key)
        if entry["kind"] == "use":
            if not nonempty(entry.get("level")) or not isinstance(entry.get("roles"), list) or not entry["roles"] or not all(nonempty(x) for x in entry["roles"]):
                raise ValueError("use needs a target level and admissible roles")
        current[key] = entry
    return current


# This is a bounded language heuristic, not an authority classifier.
MEASURE=re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(分钟|小时|毫秒|秒|天|次|件|人|%|ms\b|seconds?\b|minutes?\b|hours?\b|days?\b|GB\b|MB\b)',re.I)
OBS=re.compile(r'实测|实际|本次|这一笔|观测|测得|样本|上次|observed|measured|sampled',re.I)
RULE=re.compile(r'阈值|上限|下限|时限|限额|配额|不得超过|必须|一律|硬性|超时标准|判定标准|才判|即判|视为|判为|threshold|deadline|\bmust\b|\blimit\b',re.I)
QUALIFIED=re.compile(r'(?:没有|缺少|缺乏|无)(?:独立|有效|正式)?(?:规则|规范|规定|文件|依据|授权|证据)|不得(?:当作|作为|视为|用作)|不构成|不升格|不表示|不意味着|(?:标注|表述|记录|标记)为(?:观察值|实测值)|未知|未定|未证|未明确|待核|待确认|待定|未提供|无法|不等于|并非|不能|不是|不代表|假设|仅为|尚无|无依据|未见|不应|未规定|不可|推测|不据此|unknown|not (?:a |the )?(?:limit|threshold)|unconfirmed',re.I)

def evidence_text(root, name, digest):
    if not isinstance(name,str) or Path(name).suffix.lower() not in ('.txt','.md','.rst','.csv'):
        return ''
    try:
        path=(root/name).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            return ''
        with path.open('rb') as stream:
            raw=stream.read(262145)
        if len(raw)>262144 or hashlib.sha256(raw).hexdigest()!=digest:
            return ''
        return raw.decode('utf-8-sig')
    except (ValueError,OSError,RuntimeError):
        return ''

def measurements(text):
    alternative_depth=0
    for line_no,line in enumerate(text.splitlines(),1):
        heading=re.match(r"^(#{1,6})\s+(.+)",line.strip())
        if heading:
            depth=len(heading[1])
            if depth<=alternative_depth:
                alternative_depth=0
            if not alternative_depth and heading[2].casefold() in {
                    'alternatives considered','rejected alternatives','未采纳方案','已否决方案'}:
                alternative_depth=depth
        if alternative_depth:
            continue
        for clause in re.split(r'[。；;！？!?]',line):
            for m in MEASURE.finditer(clause):
                left=clause[max(0,m.start()-26):m.start()]
                right=clause[m.end():m.end()+20]
                # Keep a denial attached to its own claim, not a later assertion.
                left=re.split(r'[，,](?:但|然而|同时|仍|另|却)',left)[-1]
                right=re.split(r'[，,](?:但|然而|同时|仍|另|却)',right)[0]
                window=left+m.group()+right
                yield line_no, ''.join(m.groups()).lower(),window,left

def observation_risks(root, sources):
    observed=set()
    governed=set()
    for name,digest in list(sources.items())[:24]:
        for _,value,context,_ in measurements(evidence_text(root,name,digest)):
            if OBS.search(context):
                observed.add(value)
            elif RULE.search(context) and not QUALIFIED.search(context):
                governed.add(value)
    return observed-governed

# Direct assignments are stronger evidence than nearby words. A weak
# match never vetoes delivery or hides a later explicit assignment.
ASSIGNMENT=re.compile(r'(?:'+RULE.pattern+r')[\s:：=|*]*(?:为|是|is\b)?[\s:：=|*]*$',re.I)

def check_strength(root,sources,files,rows,attention=None):
    # A value may legitimately occur both as a measurement and as a rule.
    risks=observation_risks(root,{n:files.get(n,h) for n,h in sources.items()})
    if not risks:
        return
    for row in rows:
        if row['kind'] in ('norm','decision') and row['source'] in sources:
            risks.difference_update(value for _,value,_,_ in measurements(row['quote']))
    for name in [n for n in files if n not in sources][:24]:
        for line,value,context,left in measurements(evidence_text(root,name,files[name])):
            if value in risks and RULE.search(context) and not QUALIFIED.search(context):
                if not ASSIGNMENT.search(left):
                    if attention is not None and not attention:
                        attention.append(f'{name}:{line} {value} 与要求在附近出现。仅当混淆会改变行动或验收时核对，否则无需改写。')
                    continue
                raise ValueError(f'{name}:{line} 请复核 {value}。观察值不足以证明约束。若无独立规则，改成实际记录并注明规则未知，检查关联措辞再验收。若有规则，用已登记的原文与 judgments 核对。')


def check_judgment(row, root=None, files=None):
    """Review a declared warrant, never infer authority from vocabulary or frequency."""
    supports = {"fact": {"observation", "record"},
                "inference": {"observation", "record", "requirement", "approval"},
                "norm": {"requirement"}, "decision": {"approval"}}
    if not isinstance(row, dict) or row.get("kind") not in tuple(supports):
        return ["kind 必须是 fact/inference/norm/decision"]
    kind = row["kind"]
    problems = []
    fields = ["claim", "scope", "basis", "source", "quote"]
    if kind in ("norm", "decision"):
        fields.append("authority")
    if kind == "inference":
        fields.extend(["alternative", "test"])
    for key in fields:
        if not nonempty(row.get(key)) or len(row[key]) > 600:
            problems.append("缺少有效 " + key)
    if row.get("basis") not in tuple(supports[kind]):
        problems.append("依据类型不足。事实需 observation/record，规范需 requirement，决定需 approval；否则缩小结论")
    if row.get("conflict") is not False:
        problems.append("冲突尚未排除，不能作确定结论")
    if kind=="inference" and row.get("alternative")==row.get("claim"):
        problems.append("另一解释必须有区别")
    if root is not None and not problems:
        src = row["source"]
        if src not in files:
            problems.append("source 必须是本次 paths 中已核对的原文")
        else:
            try:
                path = (root/src).resolve()
                if not path.is_relative_to(root.resolve()) or not path.is_file():
                    raise ValueError
                with path.open("rb") as f:
                    data = f.read(2*1024*1024+1)
                if len(data)>2*1024*1024 or hashlib.sha256(data).hexdigest()!=files[src]:
                    problems.append("原文超过 2 MiB 或已变化，请换用稳定的可核片段")
                elif row["quote"] not in data.decode("utf-8-sig").replace("\r\n","\n"):
                    problems.append("quote 未在 source 中逐字找到")
            except (OSError,ValueError,RuntimeError):
                problems.append("无法核对原文")
    return problems


def review_context(contract, claims):
    entries = {k:v for k,v in contract.get("context_items",{}).items() if not v.get("retired")}
    if not isinstance(claims,list) or not claims:
        raise ValueError("need a nonempty list of claims")
    issues = []
    if not any(v["kind"] == "goal" for v in entries.values()):
        issues.append("missing-goal")
    if contract.get("clarification_required"):
        issues.append("clarification-required")
    for i,row in enumerate(claims):
        if not isinstance(row,dict):
            raise ValueError("claim must be an object")
        def issue(code):
            issues.append(f"{i}:{code}")
        if "judgment" in row:
            for problem in check_judgment(row["judgment"]):
                issue(problem)
            if isinstance(row["judgment"],dict) and row["judgment"].get("claim")!=row.get("claim"):
                issue("judgment-claim-mismatch")
        rule = entries.get(row.get("use"), {})
        if rule.get("kind") != "use":
            issue("undefined-use")
            continue
        if row.get("level") != rule["level"]:
            issue("wrong-level")
        if not nonempty(row.get("claim")):
            issue("missing-claim")
        checks = row.get("checks")
        for k, v in entries.items():
            if v["kind"] in ("goal","constraint","test"):
                c = checks.get(k) if isinstance(checks,dict) else None
                if not isinstance(c,dict) or c.get("anchor") != v["anchor"] or not nonempty(c.get("basis")) or c.get("pass") is not True:
                    issue("unverified-" + k)
        if rule.get("distinct"):
            ends = row.get("canonical_ids")
            if not isinstance(ends,list) or len(ends)!=2 or not all(nonempty(x) for x in ends) or ends[0].strip()==ends[1].strip():
                issue("identity-unresolved-or-duplicate")
        refs = row.get("evidence")
        if not isinstance(refs,list) or not any(
            isinstance(ref,dict) and ref.get("role") in rule["roles"]
            and ref.get("level")==rule["level"] and nonempty(ref.get("anchor"))
            and nonempty(ref.get("basis")) for ref in refs):
            issue("no-applicable-evidence")
        if row.get("conflict") is not False:
            issue("conflict-not-cleared")
    return {"revision":contract["revision"],"issues":issues,
            "status":"review" if issues else "needs-independent-verification"}



def compile_contract(args):
    previous = load_json(args.contract) if args.contract else None
    if previous:
        validate_contract(previous)
    task = args.task or (previous and previous.get("task"))
    if not task:
        raise ValueError("首次编译必须提供 --task")

    route_id = previous["route_id"] if previous else new_route_id(task)
    strategies = load_all_strategies()
    ranked = score_scenes(task, strategies)

    primary = args.scene or (previous and previous.get("scene", {}).get("primary"))
    scene_source = "provided"
    if not primary:
        top = ranked[0]
        if top["score"] <= 0:
            raise ValueError(
                "无法自动选择场景：任务文本没有命中任何场景关键词；"
                "请显式传入 --scene 或 --confidence"
            )
        primary = top["scene"]
        scene_source = "computed"
    available = ", ".join(sorted(strategies))
    if primary not in strategies:
        raise ValueError(f"未知场景 '{primary}'；可选：{available}")

    secondary = resolve_secondary(args, previous, primary)
    for name in secondary:
        if name not in strategies:
            raise ValueError(f"未知场景 '{name}'；可选：{available}")

    used = [primary] + secondary
    for name in used:
        payload = json.dumps(strategies[name], ensure_ascii=False)
        tokens = estimate_tokens(payload)
        if tokens > SCENE_TOKEN_BUDGET:
            raise ValueError(
                f"场景 '{name}' 超出单场景预算 {SCENE_TOKEN_BUDGET} tok（实测 {tokens} tok）；"
                "请精简该场景 JSON"
            )

    calibration = {}
    calibrated_paths = {}
    if args.calibrate:
        if not args.cases:
            raise ValueError("--calibrate 需要同时提供 --cases <cases.jsonl>")
        records = load_cases(args.cases)
        calibration, calibrated_paths = build_calibration(
            records, primary, secondary, strategies, task, route_id,
            args.calibrate_target, args.calibrate_min_samples, args.cases,
        )

    essence_paths = {
        name: calibrated_paths.get(name, strategies[name]["essence_path"]) for name in used
    }
    stages = unique(stage for name in used for stage in essence_paths[name])
    stages = [stage for stage in ESSENCE_ORDER if stage in stages]
    max_level = max((strategies[name]["wiki"]["max_level"] for name in used), key=LEVEL_ORDER.index)
    strongest = max((strategies[name] for name in used), key=lambda d: d["verification"].get("strength", 0))

    if args.confidence:
        confidence = args.confidence
        confidence_source = "provided"
        details = score_details(ranked, primary)
    else:
        confidence, details = compute_confidence(ranked, primary)
        confidence_source = "computed"

    rationale = args.rationale or (previous and previous.get("scene", {}).get("rationale"))
    if previous and args.reason:
        rationale = args.reason
    if not rationale:
        if scene_source == "computed":
            hits = matched_labels(ranked[0])[:3]
            rationale = (
                "由场景评分自动选择（命中：" + "、".join(hits) +
                "）；调用方未提供理由，需在报告中补齐仍未知的事实。"
            )
        else:
            raise ValueError("必须提供 --rationale（重路由时也可用 --reason）")

    old_mocs = previous["wiki_view"]["mocs"] if previous else []
    old_sources = previous["retrieval"]["sources"] if previous else []
    previous_budget = previous.get("budget", {}) if previous else {}
    max_tokens = int(
        args.budget_tokens
        or previous_budget.get("max_tokens")
        or (12000 if getattr(args,"project",None) else CONTRACT_TOKEN_BUDGET)
    )
    direct = primary == "fact" and not secondary
    profile = strategies[primary].get("budget_profile", "default")
    if profile == "minimal" and not direct:
        profile = "default"
    explicit_budget = args.budget or (previous or {}).get("budget", {}).get("override")
    delta = load_json(getattr(args,"context_delta",None)) if getattr(args,"context_delta",None) else {}
    items = update_context((previous or {}).get("context_items"), delta)
    project = None
    if getattr(args,"project",None):
        if getattr(args,"context_delta",None):
            raise ValueError("项目上下文请通过 board.py 更新")
        project = load_json(getattr(args,"project",None))
        items = project["context_items"]
    elif previous and previous.get("project_revision") is not None:
        raise ValueError("项目重路由需重新传 --project")
    contract = {
        "project_revision": project["revision"] if project else None,
        "context_items": items,
        "active_context_ids": [k for k,v in items.items() if not v.get("retired")],
        "schema_version": CONTRACT_SCHEMA_VERSION,
        "route_id": route_id,
        "task": task,
        "scene": {
            "primary": primary,
            "secondary": secondary,
            "confidence": confidence,
            "confidence_source": confidence_source,
            "scene_source": scene_source,
            "rationale": rationale,
        },
        "essence_path": stages,
        "wiki_view": {
            "entry": "L0",
            "mocs": unique(old_mocs + args.moc),
            "max_level": max_level,
            "drill_down_when": unique(x for name in used for x in strategies[name]["wiki"]["drill_down_when"]),
        },
        "retrieval": {
            "strategy": unique(x for name in used for x in strategies[name]["retrieval"]["strategy"]),
            "sources": unique(old_sources + args.source),
            "stop_when": unique(x for name in used for x in strategies[name]["retrieval"]["stop_when"]),
        },
        "verification": {
            "profile": strongest["verification"]["profile"],
            "required_evidence": unique(x for name in used for x in strategies[name]["verification"]["required_evidence"]),
        },
        "reroute_when": unique(x for name in used for x in strategies[name]["reroute_when"]),
        "budget": {
            "profile": explicit_budget or profile, "override": explicit_budget,
            "max_tokens": max_tokens,
            "trimmed": False,
            "trimmed_count": 0,
        },
        "status": "tentative",
        "revision": previous["revision"] + 1 if previous else 0,
        "inquiry": {"mode":"clarify" if confidence=="low" else ("direct" if direct else "adaptive")},
        "history": previous["history"] if previous else [],
        "clarification_required": False,
        "strategy_version": skill_version(),
        "strategies_sha256": {name: file_sha256(strategy_path(name)) for name in used},
        "generated_by": f"{GENERATED_BY}@{skill_version()}",
        "scene_selection": {
            "source": scene_source,
            "confidence_source": confidence_source,
            "thresholds": {
                "high": CONFIDENCE_HIGH_SCORE,
                "high_margin": CONFIDENCE_HIGH_MARGIN,
                "medium": CONFIDENCE_MEDIUM_SCORE,
                "saturation": SCORE_SATURATION,
            },
            "details": details,
            "scores": select_scores(ranked, primary),
        },
    }
    if calibration:
        contract["calibration"] = calibration
    if previous:
        contract["history"] = previous["history"] + [{
            "revision": previous["revision"],
            "scene": previous["scene"],
            "snapshot": {k:v for k,v in previous.items() if k!="history"},
            "reason": args.reason or "重新编译策略",
            "at": datetime.now(timezone.utc).isoformat(),
        }]
    if confidence == "low":
        contract.update({
            "essence_path": ["Explore", "Strip"],
            "clarification_required": True,
            "reroute_when": unique(contract["reroute_when"] + ["补足关键事实或用户澄清后重新编译"]),
        })
        contract["wiki_view"]["max_level"] = "L0"
        contract["retrieval"]["strategy"] = ["只确认任务边界与缺失事实"]
        contract["retrieval"]["stop_when"] = ["先补足关键事实；不做重型检索"]
        contract["verification"]["profile"] = "clarification-first"
        contract["verification"]["required_evidence"] = ["已确认的事实", "仍缺失的关键事实"]
    if not items and not project:
        for key in ("context_items","project_revision","active_context_ids"):
            contract.pop(key,None)
    # Keep essence_path as legacy compatibility metadata, never as an execution queue.
    focus_path=getattr(args,'cognition',None)
    if focus_path or max_tokens>=CONTRACT_TOKEN_BUDGET or (project and 'cognition' in project) or (previous and 'cognitive_input' in previous):
        import runpy
        cognitive=runpy.run_path(str(Path(__file__).with_name("cognition.py")))
        choose,update=cognitive["choose"],cognitive["update"]
        state=(project if project is not None else {}).get("cognition",(previous or {}).get("cognitive_input",{}))
        if focus_path or state:
            state=update(state,load_json(focus_path) if focus_path else {})
            contract["cognitive_input"]=state
        else:
            defaults={"fact":["facts"],"design":["design"],"research":["facts","alternative"],
                      "diagnosis":["facts","check"],"assembly":["design","check"],"analysis":["boundary","alternative"],
                      "retrospective":["check"],"learning":["pattern"],"algorithm":["design","check"]}
            state=update({},{"needs":unique(n for scene in used for n in defaults.get(scene,["boundary"]))})
        if confidence=="low":
            state=update(state,{"needs":unique(state['needs']+['facts','boundary'])})
        contract["capabilities"]=choose(state)
    if not explicit_budget:
        contract["budget"].pop("override",None)
    trimmed = trim_to_budget(contract, max_tokens)
    contract["budget"]["trimmed"] = bool(trimmed)
    contract["budget"]["trimmed_count"] = len(trimmed)
    if trimmed:
        print("预算裁剪：" + "；".join(trimmed), file=sys.stderr)
    stamp_estimated_tokens(contract)
    if contract["estimated_tokens"] > max_tokens:
        raise ValueError(
            f"契约超过预算：实测 {contract['estimated_tokens']} tok > 预算 {max_tokens} tok，"
            "且已无可裁剪项；请减少 --secondary/--source，或提高 --budget-tokens"
        )
    validate_contract(contract, strict_provenance=True)
    return contract


def select_scores(ranked, primary, limit=3, matched_limit=5):
    """契约只记录前几名与主场景的命中，避免把全部评分塞进上下文。"""
    picked = []
    seen = set()
    for item in ranked[:limit]:
        picked.append({
            "scene": item["scene"],
            "score": item["score"],
            "matched": item["matched"][:matched_limit],
        })
        seen.add(item["scene"])
    if primary not in seen:
        for item in ranked:
            if item["scene"] == primary:
                picked.append({
                    "scene": item["scene"],
                    "score": item["score"],
                    "matched": item["matched"][:matched_limit],
                })
                break
    return picked


def validate_contract(data, strict_provenance=False):
    if not isinstance(data, dict):
        raise ValueError("任务策略契约必须是 JSON 对象")
    unknown = set(data) - CONTRACT_ALLOWED
    if unknown:
        raise ValueError(f"契约含未知顶层字段：{sorted(unknown)}")
    missing = CONTRACT_REQUIRED - set(data)
    if missing:
        raise ValueError(f"契约缺字段：{sorted(missing)}")
    scene = data.get("scene") or {}
    if scene.get("confidence") not in {"low", "medium", "high"}:
        raise ValueError("confidence 必须为 low/medium/high")
    for key in ("confidence_source", "scene_source"):
        value = scene.get(key)
        if value is not None and value not in {"computed", "provided"}:
            raise ValueError(f"scene.{key} 必须为 computed/provided")
    budget = data.get("budget")
    if not isinstance(budget, dict) or "profile" not in budget:
        raise ValueError("契约 budget 必须声明 profile")
    if strict_provenance:
        absent = [key for key in CONTRACT_PROVENANCE if key not in data]
        if absent:
            raise ValueError(f"契约缺来源字段：{absent}")
    validate_strategy({
        "essence_path": data["essence_path"],
        "wiki": data["wiki_view"],
        "retrieval": data["retrieval"],
        "verification": data["verification"],
        "reroute_when": data["reroute_when"],
    }, "任务策略契约", require_consolidate=not data.get("clarification_required", False))


def main(argv=None):
    _force_safe_stdio()
    ap = argparse.ArgumentParser(description="任务策略契约编译器")
    ap.add_argument("--list", action="store_true", help="列出全部场景")
    ap.add_argument("--contract", help="已有契约；提供后执行重路由")
    ap.add_argument("--task")
    ap.add_argument("--scene", help="主场景名；缺省时由任务文本评分自动选择")
    ap.add_argument("--secondary", nargs="*", default=None,
                    help="附属场景；缺省或为空时继承已有契约的附属场景")
    ap.add_argument("--clear-secondary", action="store_true", help="清空继承的附属场景")
    ap.add_argument("--confidence", choices=["low", "medium", "high"],
                    help="缺省时由分数分布计算")
    ap.add_argument("--rationale")
    ap.add_argument("--reason", help="重路由原因")
    ap.add_argument("--moc", action="append", default=[])
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--budget", help="预算档位名")
    ap.add_argument("--budget-tokens", type=int, default=None,
                    help=f"契约 token 预算（默认 {CONTRACT_TOKEN_BUDGET}）")
    ap.add_argument("--calibrate", action="store_true", help="用案例样本校准 ESSENCE 深度")
    ap.add_argument("--cases", help="案例样本 JSONL（由 scripts/et_log.py 产出）")
    ap.add_argument("--calibrate-target", type=float, default=CALIBRATE_TARGET,
                    help="校准目标成功率（默认 0.60）")
    ap.add_argument("--calibrate-min-samples", type=int, default=CALIBRATE_MIN_SAMPLES,
                    help="校准所需最少样本数（默认 3）")
    ap.add_argument("--out")
    ap.add_argument("--cognition",help="本轮认知缺口 JSON，按字段覆盖。历史路径仅作兼容")
    ap.add_argument("--project", help="最新 .essence/project.json")
    ap.add_argument("--context-delta", help="有依据的上下文更新 JSON")
    ap.add_argument("--review-claims", help="只读检查候选判断 JSON，配合 --contract")
    args = ap.parse_args(argv)
    if args.review_claims:
        if not args.contract or args.context_delta or args.out:
            ap.error("review requires --contract without --context-delta or --out")
        try:
            saved = load_json(args.contract)
            validate_contract(saved)
            if saved.get("project_revision") is not None or args.project:
                if not args.project:
                    raise ValueError("缺少项目看板")
                project = load_json(args.project)
                if saved.get("project_revision") != project["revision"] or saved["context_items"] != project["context_items"]:
                    raise ValueError("看板已更新，重新编译后再核验")
            verdict = review_context(saved, load_json(args.review_claims))
            print(json.dumps(verdict, ensure_ascii=False))
            return int(bool(verdict["issues"]))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            ap.error(str(exc))
    try:
        if args.list:
            for path in sorted(STRATEGY_DIR.glob("*.json")):
                data = load_json(path)
                print(f"{path.stem}: {data.get('description', '')}")
            return 0
        if args.contract and not args.reason:
            ap.error("重路由必须提供 --reason")
        contract = compile_contract(args)
        rendered = json.dumps(contract, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(rendered, encoding="utf-8")
            print(
                f"[OK] {out}｜{contract['scene']['primary']}｜revision {contract['revision']}"
                f"｜{' + '.join(contract.get('capabilities',{}).get('active',contract['essence_path']))}｜{contract['estimated_tokens']} tok"
            )
        else:
            print(rendered, end="")
        return 0
    except ValueError as exc:
        print(f"策略编译失败：{exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"策略编译失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
