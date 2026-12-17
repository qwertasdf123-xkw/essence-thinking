#!/usr/bin/env python3
"""确定性进化门禁：校验案例证据并评估晋升资格。

本脚本只判断证据与流程条件，不判断语义真理，也不会修改模式或 Skill。
candidate → shadow → canary → active；canary/active 需用户批准或有效事前委托，protocol 只能逐次人工批准。

门禁采用统计口径而不是单纯计数：支持案例数量下限 + Wilson 置信下界 + 独立来源分组
（context 与任务来源双重去重）+ 反例解决率 + 护栏指标；回归报告提供基线逐案例结果时
再做配对 McNemar 检验。非行为类修订走同一套证据与授权检查，只豁免负例与生产成功两项。
"""
import argparse
import datetime
import hashlib
import json
import math
import re
import sys
from pathlib import Path

OUTCOMES = {"validated-success", "validated-failure", "unverified", "abandoned"}
PRODUCTION_RESULTS = {"success", "failure", "not-observed"}
MODES = {"baseline", "shadow", "canary", "production"}
BEHAVIORAL_KINDS = {"pattern", "route", "trigger", "protocol"}
NONBEHAVIORAL_KIND = "nonbehavioral"
NEXT_STATE = {"candidate": "shadow", "shadow": "canary", "canary": "active"}
TIERS = {"legacy", "smoke", "related", "full"}

DEFAULT_Z = 1.96
DEFAULT_ALPHA = 0.05

DEFAULT_GATE_POLICY = {
    "min_support_n": 3,
    "p_min": 0.30,
    "min_contexts": 2,
    "min_negative_cases": 1,
    "require_production_success": True,
    "min_resolution_rate": 1.0,
    "z": DEFAULT_Z,
    "alpha": DEFAULT_ALPHA,
    "allow_net_improvement": False,
    "min_score": None,
}
GATE_POLICY_KEYS = tuple(DEFAULT_GATE_POLICY) + ("guardrails",)

# Windows 保留设备名：CON、PRN、AUX、NUL、COM1..COM9、LPT1..LPT9（含以其结尾的名字）。
WINDOWS_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{index}" for index in range(1, 10)}
    | {f"LPT{index}" for index in range(1, 10)}
)

EVIDENCE_SCORE_WEIGHTS = {
    "sample_adequacy": 20,
    "statistical_confidence": 25,
    "context_diversity": 15,
    "counterexample_coverage": 15,
    "regression_tier": 10,
    "evidence_completeness": 10,
    "authorization": 5,
}
TIER_SCORES = {"full": 1.0, "related": 0.6, "smoke": 0.3, "legacy": 0.1}

# 同源分组：先取任务文本，再做小写、去日期、去数字、去标点、去停用词。
ORIGIN_TEXT_FIELDS = (
    "task", "task_text", "task_summary", "task_statement",
    "expected_result", "observed_result", "context",
)
_DATE_RE = re.compile(
    r"\d{4}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*日?"
    r"|\d{1,2}\s*[:：]\s*\d{2}(?:\s*[:：]\s*\d{2})?"
)
_PUNCT_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)
_ZH_STOPWORDS = (
    "的", "了", "是", "在", "和", "与", "或", "也", "都", "就", "而", "及", "对",
    "把", "被", "从", "到", "为", "这", "那", "个", "并", "但", "如", "果", "因",
    "所", "其", "之", "不", "没", "会", "能", "要", "可", "应", "该", "我", "你",
    "他", "她", "它", "们", "很", "更", "最", "再", "又", "只", "还", "些",
    "么", "呢", "吧", "啊", "已", "经", "用", "一个", "一种", "一些", "什么",
    "怎么", "如何", "以及", "然后", "因此", "所以", "但是", "因为", "如果",
    "已经", "可以", "需要", "应该", "进行", "非常", "真的", "只是", "而且",
)
_EN_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "was", "were", "be", "been", "this", "that", "these",
    "those", "it", "its", "as", "by", "at", "from", "not", "no", "we",
    "you", "they", "i", "he", "she", "them", "his", "her", "their",
    "case", "cases", "run", "runs", "id", "again", "once", "first", "second",
    "third", "same", "new", "task", "tasks",
}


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


# ---------------------------------------------------------------- 统计原语


def wilson_lower_bound(k, n, z=DEFAULT_Z):
    """Wilson 置信区间下界（成功率的保守估计，k 成功 / n 样本）。

    规范公式：lower = (p + z^2/(2n) - z*sqrt(p(1-p)/n + z^2/(4n^2))) / (1 + z^2/n)，
    其中 p = k/n。实现使用完全等价的展开式，避免 p = 0 时的浮点残差，
    因此 k = 0 时精确返回 0.0。n <= 0 时返回 0.0。
    """
    if n is None or n <= 0:
        return 0.0
    n = int(n)
    k = max(0, min(int(k), n))
    z = float(z)
    p = k / n
    numerator = 2.0 * n * p + z * z - z * math.sqrt(4.0 * n * p * (1.0 - p) + z * z)
    denominator = 2.0 * n + 2.0 * z * z
    lower = numerator / denominator
    if lower <= 0.0:
        return 0.0
    if lower >= 1.0:
        return 1.0
    return lower


def exact_mcnemar_p(b, c):
    """单侧精确 McNemar 检验：P(X <= c)，X ~ Binomial(b + c, 0.5)。

    b = 基线失败且候选通过的数量，c = 基线通过但候选失败的数量。
    b + c = 0 时返回 1.0（无不一致样本，没有证据支持净改进）。
    """
    b = int(b)
    c = int(c)
    if b < 0 or c < 0:
        raise ValueError("McNemar 的 b、c 必须是非负整数")
    n = b + c
    if n == 0:
        return 1.0
    c = min(c, n)
    total = sum(math.comb(n, k) for k in range(c + 1))
    return total / float(2 ** n)


def _normalize_text(text):
    """把任务文本归一化：小写、去日期、去数字、去标点、去停用词。"""
    text = str(text or "").lower()
    text = _DATE_RE.sub(" ", text)
    text = re.sub(r"\d+", " ", text)
    text = _PUNCT_RE.sub(" ", text)
    for word in _ZH_STOPWORDS:
        text = text.replace(word, " ")
    tokens = [token for token in text.split() if token and token not in _EN_STOPWORDS]
    return " ".join(tokens)


def origin_text(case):
    """取用于同源分组的任务文本：显式 task 字段优先，其次预期／观察结果，最后 context。"""
    for field in ORIGIN_TEXT_FIELDS:
        value = case.get(field)
        if isinstance(value, (list, tuple)):
            value = " ".join(str(item) for item in value)
        if value:
            return str(value)
    return ""


def origin_key(case):
    """同源分组键：同一任务的多次运行必须折叠成同一个来源组。

    任务文本经过归一化后取摘要；因此只在日期、编号、标点上不同的重复运行会落到同一组，
    用来防止"同一任务反复自评"被当成交叉验证。
    """
    normalized = _normalize_text(origin_text(case))
    if not normalized:
        return "origin-empty"
    return "origin-" + hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- 策略解析


def resolve_gate_policy(regression, policy):
    """解析门禁阈值：回归报告 gate_policy > 委托策略 gate > 默认值。"""
    resolved = dict(DEFAULT_GATE_POLICY)
    resolved["guardrails"] = []
    sources = {key: "default" for key in DEFAULT_GATE_POLICY}
    layers = []
    if isinstance(policy, dict) and isinstance(policy.get("gate"), dict):
        layers.append(("delegated-policy", policy["gate"]))
    if isinstance(regression, dict) and isinstance(regression.get("gate_policy"), dict):
        layers.append(("regression-report", regression["gate_policy"]))
    for source, layer in layers:
        for key, value in layer.items():
            if key not in GATE_POLICY_KEYS:
                continue
            resolved[key] = value
            sources[key] = source
    return resolved, sources


def evaluate_guardrails(metrics, gate_policy):
    """按策略声明的 guardrails 判定护栏指标。

    返回 (ok, reasons)。策略未声明 guardrails 时退化为今天的口径：指标必须存在且非空。
    """
    reasons = []
    metrics = metrics if isinstance(metrics, dict) else {}
    guardrails = (gate_policy or {}).get("guardrails") or []
    if not guardrails:
        if not metrics:
            reasons.append("回归报告缺少护栏指标（metrics 为空）")
        return (not reasons), reasons
    for rule in guardrails:
        if not isinstance(rule, dict):
            reasons.append(f"护栏规则格式非法：{rule}")
            continue
        metric = rule.get("metric")
        op = rule.get("op")
        value = rule.get("value")
        if not metric or op not in {">=", "<=", "==", "!=", "in"}:
            reasons.append(f"护栏规则非法：{rule}")
            continue
        if metric not in metrics:
            reasons.append(f"护栏指标缺失：{metric}")
            continue
        actual = metrics[metric]
        if not _guardrail_holds(actual, op, value):
            reasons.append(f"护栏指标不达标：{metric}={actual} 未满足 {op} {value}")
    return (not reasons), reasons


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _guardrail_holds(actual, op, expected):
    if op == "in":
        if not isinstance(expected, (list, tuple, set)):
            return False
        return actual in expected
    if op == "==":
        return _values_equal(actual, expected)
    if op == "!=":
        return not _values_equal(actual, expected)
    if not _is_number(actual) or not _is_number(expected):
        return False
    if op == ">=":
        return actual >= expected
    if op == "<=":
        return actual <= expected
    return False


def _values_equal(actual, expected):
    if _is_number(actual) and _is_number(expected):
        return abs(float(actual) - float(expected)) <= 1e-9
    if isinstance(actual, bool) != isinstance(expected, bool):
        return False
    return actual == expected


# ---------------------------------------------------------------- 证据评分


def evidence_score(metrics):
    """把证据指标折算成 0..100 分，并给出每项的取值、权重与说明。"""
    min_support_n = max(1, int(metrics.get("min_support_n") or DEFAULT_GATE_POLICY["min_support_n"]))
    min_contexts = max(1, int(metrics.get("min_contexts") or DEFAULT_GATE_POLICY["min_contexts"]))
    p_min = float(metrics.get("p_min") or 0.0)
    support_n = int(metrics.get("support_n") or 0)
    wilson = float(metrics.get("wilson") or 0.0)
    contexts = int(metrics.get("contexts") or 0)
    resolution_rate = float(metrics.get("resolution_rate", 1.0))
    tier = metrics.get("tier", "legacy")
    completeness = float(metrics.get("completeness") or 0.0)
    approval_source = metrics.get("approval_source", "not-required")
    target = metrics.get("target", "shadow")

    components = {}

    def add(name, value, detail):
        ratio = max(0.0, min(1.0, float(value)))
        components[name] = {
            "value": round(ratio, 4),
            "weight": EVIDENCE_SCORE_WEIGHTS[name],
            "detail": detail,
        }
        return EVIDENCE_SCORE_WEIGHTS[name] * ratio

    total = 0.0
    total += add("sample_adequacy", support_n / min_support_n,
                 f"支持案例 {support_n}，下限 {min_support_n}")
    total += add("statistical_confidence", (wilson / p_min) if p_min > 0 else 1.0,
                 f"Wilson 下界 {wilson:.4f}，阈值 {p_min:.2f}")
    total += add("context_diversity", contexts / min_contexts,
                 f"独立来源组 {contexts}，下限 {min_contexts}")
    total += add("counterexample_coverage", resolution_rate,
                 f"反例解决率 {resolution_rate:.2f}")
    total += add("regression_tier", TIER_SCORES.get(tier, 0.1),
                 f"回归层级 {tier}")
    total += add("evidence_completeness", completeness,
                 f"证据完整率 {completeness:.2f}")
    if target not in {"canary", "active"}:
        auth_value, auth_detail = 1.0, "当前状态无需生产授权"
    elif approval_source == "explicit-user":
        auth_value, auth_detail = 1.0, "用户明确批准"
    elif approval_source == "delegated-policy":
        auth_value, auth_detail = 0.8, "有效的事前委托策略"
    else:
        auth_value, auth_detail = 0.0, "缺少用户批准或有效委托"
    total += add("authorization", auth_value, auth_detail)

    return {"score": int(round(max(0.0, min(100.0, total)))), "components": components}


# ---------------------------------------------------------------- 案例与契约读取


def read_json(path):
    """读取纯 JSON，或双通读 Markdown 中的唯一 JSON 契约块。"""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.S)
            if len(blocks) != 1:
                raise ValueError(f"Markdown 必须且只能包含一个 JSON 契约块：{path}")
            return json.loads(blocks[0])
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取结构化契约：{path}：{exc}") from exc


def load_cases(path):
    cases = {}
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise ValueError(f"无法读取案例库：{path}：{exc}") from exc
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"案例库第 {number} 行不是合法 JSON：{exc}") from exc
        errors = validate_case(case)
        if errors:
            raise ValueError(f"案例库第 {number} 行无效：{'；'.join(errors)}")
        case_id = case["case_id"]
        if case_id in cases:
            raise ValueError(f"案例 ID 重复：{case_id}")
        cases[case_id] = case
    return cases


def validate_case(case):
    errors = []
    required = {
        "case_id", "context", "mode", "process_verdict", "outcome",
        "expected_result", "observed_result", "independent_evidence",
        "negative_checks", "production_result",
    }
    missing = required - set(case)
    if missing:
        return [f"缺字段：{sorted(missing)}"]
    if case["outcome"] not in OUTCOMES:
        errors.append("outcome 非法")
    if case["production_result"] not in PRODUCTION_RESULTS:
        errors.append("production_result 非法")
    if case["mode"] not in MODES:
        errors.append("mode 非法")
    if case["outcome"] in {"validated-success", "validated-failure"}:
        if not case["expected_result"] or not case["observed_result"]:
            errors.append("已验证结果必须有预期与实际观察")
        if not case["independent_evidence"]:
            errors.append("已验证结果必须有独立核验，流程 PASS 不算独立核验")
    if case["production_result"] == "success" and case["outcome"] != "validated-success":
        errors.append("生产 success 与任务结果冲突")
    if case["production_result"] == "failure" and case["outcome"] == "validated-success":
        errors.append("生产 failure 与 validated-success 冲突")
    return errors


def require_fields(data, fields, label):
    missing = set(fields) - set(data)
    if missing:
        raise ValueError(f"{label} 缺字段：{sorted(missing)}")


def case_verified(case, kind):
    """验证口径：行为类要求 validated-success；非行为类允许 validated-success 或 unverified，但必须有独立证据。"""
    if not case.get("independent_evidence"):
        return False
    if kind in BEHAVIORAL_KINDS:
        return case["outcome"] == "validated-success"
    if kind == NONBEHAVIORAL_KIND:
        return bool(case["independent_evidence"]) and case["outcome"] in {"validated-success", "unverified"}
    return False


def baseline_outcome_map(regression):
    """提取基线逐案例结果：baseline_passed_case_ids / baseline_failed_case_ids 与 baseline_outcomes 映射。"""
    baseline = {}
    for case_id in regression.get("baseline_passed_case_ids") or []:
        baseline[case_id] = "pass"
    for case_id in regression.get("baseline_failed_case_ids") or []:
        baseline[case_id] = "fail"
    outcomes = regression.get("baseline_outcomes") or {}
    if isinstance(outcomes, dict):
        for case_id, value in outcomes.items():
            if value in {"pass", "fail"}:
                baseline[case_id] = value
    return baseline


def paired_counts(baseline, passed, failed):
    """配对计数：b = 基线失败且候选通过；c = 基线通过但候选失败。"""
    b = len({cid for cid, result in baseline.items() if result == "fail" and cid in passed})
    c = len({cid for cid, result in baseline.items() if result == "pass" and cid in failed})
    return b, c


# ---------------------------------------------------------------- 门禁评估


def evaluate(proposal, cases, regression, human_approved=False, policy=None):
    """评估晋升资格。

    规则集（阈值可由 gate_policy 覆盖）：
    1. 支持案例数量 >= min_support_n；
    2. 验证成功率的 Wilson 下界 >= p_min；
    3. 独立来源：min(不同 context 数, 不同任务来源组数) >= min_contexts；
    4. 负例数量 >= min_negative_cases（仅行为类），每个负例必须是验证成功、有 negative_checks 且进入通过的回归集；
    5. 至少一个支持案例有生产 success（仅行为类，且 require_production_success 为真时）；
    6. 反例解决率 resolved/total >= min_resolution_rate；
    7. canary/active 必须是 full 回归，且需要用户批准或有效委托；
    8. 护栏指标满足策略声明的 guardrails；
    9. 启用净改进时，失败案例只在配对 McNemar 检验通过时才可容忍。
    """
    require_fields(
        proposal,
        ["proposal_id", "kind", "state", "target", "scope", "support_case_ids",
         "negative_case_ids", "counterexample_case_ids", "counterexample_resolutions",
         "expected_effect", "guardrail_metrics", "rollback_to"],
        "提案",
    )
    require_fields(
        regression,
        ["suite_id", "baseline", "candidate", "verdict", "passed_case_ids", "failed_case_ids", "metrics"],
        "回归报告",
    )
    kind = proposal["kind"]
    state = proposal["state"]
    if kind not in BEHAVIORAL_KINDS | {NONBEHAVIORAL_KIND}:
        raise ValueError(f"未知提案类型：{kind}")
    if state not in NEXT_STATE:
        raise ValueError(f"当前状态不可晋升：{state}")
    if not proposal["rollback_to"]:
        raise ValueError("必须声明 rollback_to")

    gate_policy, policy_sources = resolve_gate_policy(regression, policy)
    behavioral = kind in BEHAVIORAL_KINDS

    reasons = []
    notes = []

    # 非行为类修订直接面向 active；目标必须在分层回归检查之前确定，
    # 否则 "candidate -> shadow" 的旧目标会绕过 full 回归要求。
    target = NEXT_STATE[state] if behavioral else "active"

    if kind in BEHAVIORAL_KINDS:
        versions = [regression[key] for key in ("baseline", "candidate")]
        if (not all(isinstance(x, str) and x.strip() for x in versions)
                or versions[0].strip() == versions[1].strip()):
            reasons.append("行为回归需可区分的基线与候选标识")
        for obj, key in [(proposal, "support_case_ids"), (proposal, "negative_case_ids"),
                         (regression, "passed_case_ids"), (regression, "failed_case_ids"),
                         (regression, "selected_case_ids")]:
            ids = obj.get(key, [])
            if not isinstance(ids, list) or any(not isinstance(x, str) or not x.strip() for x in ids):
                raise ValueError(f"{key} 必须为非空标识组成的列表")
            if len(ids) != len(set(ids)):
                reasons.append(f"{key} 包含重复案例")
        if set(proposal["support_case_ids"]) & set(proposal["negative_case_ids"]):
            reasons.append("需要独立负例，支持与负例的案例 ID 不可重用")
    passed = set(regression["passed_case_ids"])
    failed = set(regression["failed_case_ids"])
    tier = regression.get("tier", "legacy")
    if tier not in TIERS:
        raise ValueError(f"未知回归层级：{tier}")

    # 分层回归必须记录 selected_case_ids；legacy 也不能静默跳过一致性核对。
    if "selected_case_ids" not in regression:
        if passed or failed:
            reasons.append("回归报告缺少 selected_case_ids，无法核对所选案例与实际通过／失败案例的一致性")
        elif tier != "legacy":
            raise ValueError("分层回归必须记录 selected_case_ids")
        else:
            notes.append("legacy 回归层级且无通过／失败案例记录：豁免 selected_case_ids 一致性核对")
    else:
        selected = set(regression["selected_case_ids"])
        if selected != passed | failed:
            reasons.append("selected_case_ids 必须等于实际通过／失败案例的并集")

    if target in {"canary", "active"} and tier != "full":
        reasons.append(f"进入 {target} 必须使用 full 回归，{tier} 不能替代完整证据")
    if regression["verdict"] != "pass":
        reasons.append("回归报告 verdict 不是 pass")
    if not regression["baseline"] or not regression["candidate"] or not regression["suite_id"]:
        reasons.append("回归必须绑定基线、候选版本和测试集")

    # 配对比较：基线逐案例结果存在时才做净改进检验。
    baseline = baseline_outcome_map(regression)
    b, c = paired_counts(baseline, passed, failed)
    paired = {
        "available": bool(baseline),
        "b": b,
        "c": c,
        "p_value": round(exact_mcnemar_p(b, c), 6) if baseline else None,
        "alpha": gate_policy["alpha"],
        "allow_net_improvement": bool(gate_policy["allow_net_improvement"]),
        "tolerance": None,
        "skipped_reason": None,
    }
    if not baseline:
        paired["skipped_reason"] = "回归报告未提供基线逐案例结果（baseline_passed_case_ids / baseline_failed_case_ids / baseline_outcomes）"
        notes.append("回归报告未提供基线逐案例结果，配对 McNemar 检验已跳过")
    if failed:
        if gate_policy["allow_net_improvement"] and baseline:
            if c <= b and paired["p_value"] <= gate_policy["alpha"]:
                paired["tolerance"] = "net-improvement"
                notes.append(
                    f"净改进统计检验通过：b={b}，c={c}，p={paired['p_value']:.4f} <= alpha={gate_policy['alpha']}，"
                    f"允许保留 {len(failed)} 个失败案例"
                )
            else:
                reasons.append(
                    f"净改进统计检验未通过：b={b}，c={c}，p={paired['p_value']:.4f}，"
                    f"要求 c <= b 且 p <= alpha={gate_policy['alpha']}"
                )
        else:
            reasons.append(f"回归仍有失败案例：{sorted(failed)}")

    # 支持案例
    support_ids = list(dict.fromkeys(proposal["support_case_ids"]))
    negative_ids = list(dict.fromkeys(proposal["negative_case_ids"]))
    support = []
    for case_id in support_ids:
        case = cases.get(case_id)
        if not case:
            reasons.append(f"支持案例不存在：{case_id}")
            continue
        support.append(case)
        if not case_verified(case, kind):
            reasons.append(f"支持案例未通过验证口径：{case_id}（{case['outcome']}）")
        if case_id not in passed:
            reasons.append(f"支持案例未进入通过的回归集：{case_id}")

    support_n = len(support_ids)
    min_support_n = int(gate_policy["min_support_n"])
    if support_n < min_support_n:
        reasons.append(f"支持案例数量不足：{support_n} < {min_support_n}")

    verified_n = sum(1 for case in support if case_verified(case, kind))
    wilson = wilson_lower_bound(verified_n, support_n, gate_policy["z"])
    p_min = float(gate_policy["p_min"])
    if wilson < p_min:
        reasons.append(
            f"成功率的 Wilson 下界不足：{wilson:.3f} < {p_min:.2f}（验证成功 {verified_n}/{support_n}）"
        )

    # 独立来源：context 数与任务来源组数取小，同源样本不算交叉验证。
    verified_support = [case for case in support if case_verified(case, kind)]
    contexts = {case["context"].strip() for case in verified_support if case["context"].strip()}
    def family(case):
        f = case.get("source_family")
        return f.strip().casefold() if isinstance(f,str) else ""

    families = {family(c) for c in support if family(c)}
    if behavioral and target in {"canary", "active"}:
        pairs = {(c["context"].strip(),family(c)) for c in support
                 if isinstance(c.get("context"),str) and c["context"].strip() and family(c)}
        if not any(a != b and f != g for a,f in pairs for b,g in pairs):
            reasons.append("需跨场景且跨原始来源组的支持证据")
        if not any(family(cases.get(i,{})) and family(cases.get(i,{})) not in families for i in negative_ids):
            reasons.append("至少一个独立负例需来自支持集之外的来源组")

    origins = {origin_key(case) for case in verified_support}
    effective_contexts = min(len(contexts), len(origins))
    min_contexts = int(gate_policy["min_contexts"])
    if effective_contexts < min_contexts:
        reasons.append(
            f"独立来源不足：context {len(contexts)} 个、任务来源组 {len(origins)} 组，"
            f"取小 {effective_contexts} < {min_contexts}，同源样本不算交叉验证"
        )

    # 负例：仅行为类要求。
    if behavioral:
        min_negative_cases = int(gate_policy["min_negative_cases"])
        if len(negative_ids) < min_negative_cases:
            reasons.append(f"负例数量不足：{len(negative_ids)} < {min_negative_cases}")
        for case_id in negative_ids:
            case = cases.get(case_id)
            if not case:
                reasons.append(f"负例案例不存在：{case_id}")
                continue
            if case["outcome"] != "validated-success":
                reasons.append(f"负例必须验证其预期防护行为成功：{case_id}")
            if not case["negative_checks"]:
                reasons.append(f"负例没有记录实际 negative_checks：{case_id}")
            if case_id not in passed:
                reasons.append(f"负例未进入通过的回归集：{case_id}")
    else:
        notes.append("非行为类修订豁免负例要求（不改变触发、路由、推理或输出行为）")

    # 生产成功观察：仅行为类要求，除非策略关闭该要求。
    production_success = any(case["production_result"] == "success" for case in support)
    if not behavioral:
        notes.append("非行为类修订豁免生产成功观察要求")
    elif not gate_policy["require_production_success"]:
        notes.append("策略 require_production_success=False，豁免生产成功观察要求")
    elif not production_success:
        reasons.append(
            f"至少一个支持案例必须有真实使用／生产 success 观察（当前 {len(support)} 个支持案例中 0 个有生产成功记录）"
        )

    required_mode = {"shadow": "shadow", "canary": "canary"}.get(state)
    if required_mode and not any(case["mode"] == required_mode for case in support):
        reasons.append(f"{state} 晋升前至少需要一个 {required_mode} 模式支持案例")

    # 反例解决率
    resolutions = proposal["counterexample_resolutions"]
    resolved = 0
    total = 0
    for old_id in proposal["counterexample_case_ids"]:
        total += 1
        old_case = cases.get(old_id)
        if not old_case:
            reasons.append(f"历史反例不存在：{old_id}")
            continue
        if old_case["outcome"] != "validated-failure":
            reasons.append(f"历史反例必须是 validated-failure：{old_id}")
            continue
        new_id = resolutions.get(old_id)
        if not new_id:
            reasons.append(f"历史反例尚未被新证据解决：{old_id}")
            continue
        new_case = cases.get(new_id)
        if not new_case or new_case["outcome"] != "validated-success":
            reasons.append(f"反例解决案例缺失或未验证成功：{old_id} → {new_id}")
        elif new_id not in passed:
            reasons.append(f"反例解决案例未通过回归：{new_id}")
        else:
            resolved += 1
    resolution_rate = 1.0 if total == 0 else resolved / total
    min_resolution_rate = float(gate_policy["min_resolution_rate"])
    if resolution_rate < min_resolution_rate:
        reasons.append(
            f"反例解决率 {resolved}/{total} = {resolution_rate:.2f} < {min_resolution_rate:.2f}"
        )

    # 护栏指标
    guard_ok, guard_reasons = evaluate_guardrails(regression.get("metrics"), gate_policy)
    reasons.extend(guard_reasons)

    # 授权：行为类与非行为类走同一套检查。
    approval_source = "not-required"
    if target in {"canary", "active"}:
        delegated, policy_errors = policy_allows(policy, proposal, target)
        if human_approved:
            approval_source = "explicit-user"
        elif delegated:
            approval_source = "delegated-policy"
        else:
            reasons.extend(policy_errors)
            reasons.append(f"进入 {target} 需要用户明确批准或有效的事前委托策略")

    # 证据评分
    complete_n = 0
    for case_id in support_ids:
        case = cases.get(case_id)
        if case and case.get("independent_evidence") and case_id in passed:
            complete_n += 1
    completeness = complete_n / support_n if support_n else 0.0
    score_report = evidence_score({
        "support_n": support_n,
        "min_support_n": min_support_n,
        "wilson": wilson,
        "p_min": p_min,
        "contexts": effective_contexts,
        "min_contexts": min_contexts,
        "resolution_rate": resolution_rate,
        "tier": tier,
        "completeness": completeness,
        "approval_source": approval_source,
        "target": target,
    })
    min_score = gate_policy.get("min_score")
    if min_score is not None and score_report["score"] < int(min_score):
        reasons.append(f"证据评分不足：{score_report['score']} < {int(min_score)}")

    eligible = not reasons
    if behavioral:
        note = "门禁通过只表示具备晋升资格，不证明模式为真理；脚本不会自动修改本体。"
    else:
        note = (
            "仅适用于不改变触发、路由、推理、示例语义或输出行为的修订；"
            "非行为类修订同样受支持案例、统计下界、独立来源、full 回归与授权检查约束，"
            "只豁免负例与生产成功两项。门禁通过只表示具备晋升资格，不证明模式为真理。"
        )

    return {
        "eligible": eligible,
        "proposal_id": proposal["proposal_id"],
        "current_state": state,
        "recommended_state": target if eligible else state,
        "auto_apply_allowed": eligible and not behavioral,
        "experiment_allowed": eligible and target == "shadow",
        "approval_source": approval_source,
        "human_approval_required": target in {"canary", "active"} and approval_source != "delegated-policy",
        "reasons": reasons,
        "notes": notes,
        "evidence_summary": {
            "support_cases": support_n,
            "verified_support_cases": verified_n,
            "verified_rate": round(verified_n / support_n, 6) if support_n else 0.0,
            "wilson_lower_bound": round(wilson, 6),
            "independent_contexts": len(contexts),
            "independent_origins": len(origins),
            "effective_contexts": effective_contexts,
            "negative_cases": len(negative_ids),
            "known_counterexamples": total,
            "resolved_counterexamples": resolved,
            "counterexample_resolution_rate": round(resolution_rate, 6),
            "production_success_observed": production_success,
            "regression_tier": tier,
            "regression_selected_cases": len(regression.get("selected_case_ids", passed | failed)),
            "paired_baseline_available": bool(baseline),
            "paired_b": b,
            "paired_c": c,
            "paired_p_value": paired["p_value"],
            "kind": kind,
            "target": target,
        },
        "gate_policy": gate_policy,
        "gate_policy_sources": policy_sources,
        "evidence_score": score_report,
        "paired_test": paired,
        "note": note,
    }


def policy_allows(policy, proposal, target):
    """校验用户事前委托；引擎不能为自己签发或扩大授权。"""
    if policy is None:
        return False, []
    errors = []
    required = {
        "policy_id", "delegated_by", "user_confirmation", "expires_at",
        "allowed_kinds", "allowed_targets", "allowed_transitions",
    }
    missing = required - set(policy)
    if missing:
        return False, [f"委托策略缺字段：{sorted(missing)}"]
    if policy["delegated_by"] != "user" or policy["user_confirmation"] != "explicit":
        errors.append("委托策略必须来自用户显式授权")
    try:
        expires = datetime.datetime.fromisoformat(policy["expires_at"].replace("Z", "+00:00"))
        if expires.tzinfo is None:
            raise ValueError("缺少时区")
        if expires <= datetime.datetime.now(datetime.timezone.utc):
            errors.append("委托策略已过期")
    except (ValueError, AttributeError) as exc:
        errors.append(f"委托策略 expires_at 非法：{exc}")
    if proposal["kind"] not in policy["allowed_kinds"]:
        errors.append(f"委托策略未覆盖类型：{proposal['kind']}")
    transition = f"{proposal['state']}->{target}"
    if transition not in policy["allowed_transitions"]:
        errors.append(f"委托策略未覆盖转换：{transition}")
    target_name = proposal["target"]
    if not any(target_name == allowed or (allowed.endswith("*") and target_name.startswith(allowed[:-1]))
               for allowed in policy["allowed_targets"]):
        errors.append(f"委托策略未覆盖目标：{target_name}")
    if proposal["kind"] == "protocol":
        errors.append("协议类生产晋升只能逐次人工批准，不接受委托")
    return not errors, errors


# ---------------------------------------------------------------- 回归落盘


def is_reserved_windows_name(name):
    """判断文件名是否是 Windows 保留设备名（CON、PRN、AUX、NUL、COM1..9、LPT1..9 及其结尾形式）。"""
    stem = str(name).split(".")[0].strip().upper()
    if not stem:
        return False
    if stem in WINDOWS_RESERVED_NAMES:
        return True
    tail = re.split(r"[-_\s]+", stem)[-1]
    return tail in WINDOWS_RESERVED_NAMES


def unique_report_path(directory, slug):
    """回归报告永不覆盖历史：同名文件已存在时追加时间戳后缀。"""
    path = directory / f"{slug}.md"
    if not path.exists():
        return path
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = directory / f"{slug}-{stamp}.md"
    index = 2
    while candidate.exists():
        candidate = directory / f"{slug}-{stamp}-{index}.md"
        index += 1
    return candidate


def record_regression(regression, workspace):
    """把回归写成 Wiki 中的人机双通读报告；门禁可直接回读此文件。

    保留原始失败，不覆盖历史：同名报告已存在时写入带时间戳后缀的新文件。
    """
    require_fields(
        regression,
        ["suite_id", "baseline", "candidate", "tier", "selected_case_ids",
         "verdict", "passed_case_ids", "failed_case_ids", "metrics"],
        "回归报告",
    )
    if regression["tier"] not in {"smoke", "related", "full"}:
        raise ValueError("回归报告 tier 必须是 smoke、related 或 full")
    selected = set(regression["selected_case_ids"])
    actual = set(regression["passed_case_ids"]) | set(regression["failed_case_ids"])
    if selected != actual:
        raise ValueError("selected_case_ids 必须等于实际通过／失败案例的并集；不得把计划写成已执行")
    root = Path(workspace) / ".essence"
    directory = root / "wiki" / "regressions"
    directory.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^0-9A-Za-z_.\-\u4e00-\u9fff]+", "-", regression["suite_id"]).strip("-")
    if not slug:
        raise ValueError("suite_id 无法形成有效文件名")
    if is_reserved_windows_name(slug):
        slug = f"suite-{slug}"
    path = unique_report_path(directory, slug)
    metrics = "\n".join(f"| {key} | {value} |" for key, value in regression["metrics"].items()) or "| 无 | — |"
    selected = "\n".join(f"- `{item}`" for item in regression["selected_case_ids"]) or "- 无"
    passed = "\n".join(f"- `{item}`" for item in regression["passed_case_ids"]) or "- 无"
    failed = "\n".join(f"- `{item}`" for item in regression["failed_case_ids"]) or "- 无"
    contract = json.dumps(regression, ensure_ascii=False, indent=2)
    text = f"""# 可回放回归：{regression['suite_id']}

- 基线：{regression['baseline']}
- 候选：{regression['candidate']}
- 层级：{regression['tier']}
- 判定：{regression['verdict']}

## 这次验证回答了什么

候选是否在指定案例集上保持真实任务成功，并降低目标假阳性；通过不等于普适真理，生产反例仍可触发降级。

## 护栏指标

| 指标 | 结果 |
|---|---|
{metrics}

## 本次选择案例

{selected}

## 通过案例

{passed}

## 失败案例

{failed}

## 重审条件

出现新的 validated-failure、生产结果回退、适用场景超出已验证 context，或护栏指标不可接受时，必须重审。

## 机器可读契约

<!-- ESSENCE-REGRESSION-BEGIN -->
```json
{contract}
```
<!-- ESSENCE-REGRESSION-END -->
"""
    path.write_text(text, encoding="utf-8")
    moc = root / "wiki" / "moc" / "moc-evolution.md"
    moc.parent.mkdir(parents=True, exist_ok=True)
    existing = moc.read_text(encoding="utf-8") if moc.exists() else "# 进化过程索引\n\n## 思维案例\n（暂无）\n"
    links = [f"- [{item.stem}](../regressions/{item.name})" for item in sorted(directory.glob('*.md'), reverse=True)]
    section = "## 可回放回归\n" + ("\n".join(links) or "（暂无）")
    if re.search(r"## 可回放回归\n.*?(?=\n## |\Z)", existing, flags=re.S):
        existing = re.sub(r"## 可回放回归\n.*?(?=\n## |\Z)", section + "\n", existing, count=1, flags=re.S)
    else:
        existing = existing.rstrip() + "\n\n" + section + "\n"
    moc.write_text(existing, encoding="utf-8")
    return path


def main():
    _force_safe_stdio()
    parser = argparse.ArgumentParser(description="本质思维证据、Wiki 回归与晋升门禁")
    sub = parser.add_subparsers(dest="command", required=True)
    validate_parser = sub.add_parser("validate-case", help="校验 JSONL 案例库")
    validate_parser.add_argument("--cases", required=True)
    eval_parser = sub.add_parser("evaluate", help="评估 candidate/shadow/canary 晋升资格")
    eval_parser.add_argument("--proposal", required=True)
    eval_parser.add_argument("--cases", required=True)
    eval_parser.add_argument("--regression", required=True, help="纯 JSON 或 Wiki 双通读回归 Markdown")
    eval_parser.add_argument("--human-approved", action="store_true", help="仅在用户明确批准后使用")
    eval_parser.add_argument("--policy", help="用户事前签署的委托策略；引擎不得自行生成授权")
    record_parser = sub.add_parser("record-regression", help="将回归 JSON 写成 Wiki 双通读报告")
    record_parser.add_argument("--workspace", required=True)
    record_parser.add_argument("--regression", required=True)
    args = parser.parse_args()
    try:
        if args.command == "validate-case":
            cases = load_cases(args.cases)
            print(json.dumps({"valid": True, "cases": len(cases)}, ensure_ascii=False, indent=2))
            return 0
        if args.command == "record-regression":
            path = record_regression(read_json(args.regression), args.workspace)
            print(f"Wiki 回归报告已写入：{path}")
            return 0
        proposal = read_json(args.proposal)
        regression = read_json(args.regression)
        policy = read_json(args.policy) if args.policy else None
        cases = load_cases(args.cases)
        result = evaluate(proposal, cases, regression, args.human_approved, policy)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["eligible"] else 2
    except ValueError as exc:
        print(json.dumps({"eligible": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    except Exception as exc:  # 数据错误：任何未预期异常都给出明确信息，而不是裸 traceback
        print(json.dumps(
            {"eligible": False, "error": f"数据处理失败：{type(exc).__name__}：{exc}"},
            ensure_ascii=False, indent=2,
        ))
        return 1


if __name__ == "__main__":
    sys.exit(main())
