#!/usr/bin/env python3
"""确定性进化门禁：校验案例证据并评估晋升资格。

本脚本只判断证据与流程条件，不判断语义真理，也不会修改模式或 Skill。
candidate → shadow → canary → active；canary/active 需用户批准或有效事前委托，protocol 只能逐次人工批准。
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

OUTCOMES = {"validated-success", "validated-failure", "unverified", "abandoned"}
PRODUCTION_RESULTS = {"success", "failure", "not-observed"}
MODES = {"baseline", "shadow", "canary", "production"}
BEHAVIORAL_KINDS = {"pattern", "route", "trigger", "protocol"}
NEXT_STATE = {"candidate": "shadow", "shadow": "canary", "canary": "active"}


def read_json(path):
    """读取纯 JSON，或双通读 Markdown 中的唯一 JSON 契约块。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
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
        lines = Path(path).read_text(encoding="utf-8").splitlines()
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


def evaluate(proposal, cases, regression, human_approved=False, policy=None):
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
    if kind not in BEHAVIORAL_KINDS | {"nonbehavioral"}:
        raise ValueError(f"未知提案类型：{kind}")
    if state not in NEXT_STATE:
        raise ValueError(f"当前状态不可晋升：{state}")
    if not proposal["rollback_to"]:
        raise ValueError("必须声明 rollback_to")

    reasons = []
    target = NEXT_STATE[state]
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
    if tier not in {"legacy", "smoke", "related", "full"}:
        raise ValueError(f"未知回归层级：{tier}")
    if tier != "legacy":
        if "selected_case_ids" not in regression:
            raise ValueError("分层回归必须记录 selected_case_ids")
        selected = set(regression["selected_case_ids"])
        if selected != passed | failed:
            reasons.append("selected_case_ids 必须等于实际通过／失败案例的并集")
    if target in {"canary", "active"} and tier != "full":
        reasons.append("进入 canary/active 必须使用 full 回归，smoke/related/legacy 不能替代完整证据")
    if regression["verdict"] != "pass":
        reasons.append("回归报告 verdict 不是 pass")
    if failed:
        reasons.append(f"回归仍有失败案例：{sorted(failed)}")
    if not regression["baseline"] or not regression["candidate"] or not regression["suite_id"]:
        reasons.append("回归必须绑定基线、候选版本和测试集")

    if kind == "nonbehavioral":
        if target != "active":
            # 非行为修订无需经过行为影子阶段，直接评估是否可进入 active。
            target = "active"
        return {
            "eligible": not reasons,
            "proposal_id": proposal["proposal_id"],
            "current_state": state,
            "recommended_state": target if not reasons else state,
            "auto_apply_allowed": not reasons,
            "human_approval_required": False,
            "reasons": reasons,
            "note": "仅适用于不改变触发、路由、推理、示例语义或输出行为的修订。",
        }

    support_ids = list(dict.fromkeys(proposal["support_case_ids"]))
    negative_ids = list(dict.fromkeys(proposal["negative_case_ids"]))
    if len(support_ids) < 2:
        reasons.append("行为类候选至少需要两个 validated-success 支持案例")
    if not negative_ids:
        reasons.append("至少需要一个实际执行的负例案例")

    support = []
    for case_id in support_ids:
        case = cases.get(case_id)
        if not case:
            reasons.append(f"支持案例不存在：{case_id}")
            continue
        support.append(case)
        if case["outcome"] != "validated-success":
            reasons.append(f"支持案例未验证成功：{case_id}（{case['outcome']}）")
        if case_id not in passed:
            reasons.append(f"支持案例未进入通过的回归集：{case_id}")

    contexts = {case["context"].strip() for case in support
                if case["outcome"] == "validated-success" and isinstance(case["context"], str)
                and case["context"].strip()}
    def family(case):
        f = case.get("source_family")
        return f.strip().casefold() if isinstance(f,str) else ""

    families = {family(c) for c in support if family(c)}
    if target in {"canary", "active"}:
        pairs = {(c["context"].strip(),family(c)) for c in support
                 if isinstance(c.get("context"),str) and c["context"].strip() and family(c)}
        if not any(a != b and f != g for a,f in pairs for b,g in pairs):
            reasons.append("需跨场景且跨原始来源组的支持证据")
        if not any(family(cases.get(i,{})) and family(cases.get(i,{})) not in families for i in negative_ids):
            reasons.append("至少一个独立负例需来自支持集之外的来源组")
    if len(contexts) < 2:
        reasons.append("支持案例至少覆盖两个独立 context，防止同源噪音被当成普适定理")
    if not any(case["production_result"] == "success" for case in support):
        reasons.append("至少一个支持案例必须有真实使用／生产 success 观察")

    required_mode = {"shadow": "shadow", "canary": "canary"}.get(state)
    if required_mode and not any(case["mode"] == required_mode for case in support):
        reasons.append(f"{state} 晋升前至少需要一个 {required_mode} 模式支持案例")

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

    resolutions = proposal["counterexample_resolutions"]
    for old_id in proposal["counterexample_case_ids"]:
        old_case = cases.get(old_id)
        if not old_case:
            reasons.append(f"历史反例不存在：{old_id}")
            continue
        if old_case["outcome"] != "validated-failure":
            reasons.append(f"历史反例必须是 validated-failure：{old_id}")
        new_id = resolutions.get(old_id)
        if not new_id:
            reasons.append(f"历史反例尚未被新证据解决：{old_id}")
            continue
        new_case = cases.get(new_id)
        if not new_case or new_case["outcome"] != "validated-success":
            reasons.append(f"反例解决案例缺失或未验证成功：{old_id} → {new_id}")
        elif new_id not in passed:
            reasons.append(f"反例解决案例未通过回归：{new_id}")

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

    return {
        "eligible": not reasons,
        "proposal_id": proposal["proposal_id"],
        "current_state": state,
        "recommended_state": target if not reasons else state,
        "auto_apply_allowed": False,
        "experiment_allowed": not reasons and target == "shadow",
        "approval_source": approval_source,
        "human_approval_required": target in {"canary", "active"} and approval_source != "delegated-policy",
        "reasons": reasons,
        "evidence_summary": {
            "support_cases": len(support_ids),
            "independent_contexts": len(contexts),
            "source_families": len(families),
            "negative_cases": len(negative_ids),
            "known_counterexamples": len(proposal["counterexample_case_ids"]),
            "production_success_observed": any(case["production_result"] == "success" for case in support),
            "regression_tier": tier,
            "regression_selected_cases": len(regression.get("selected_case_ids", passed | failed)),
        },
        "note": "门禁通过只表示具备晋升资格，不证明模式为真理；脚本不会自动修改本体。",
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


def record_regression(regression, workspace):
    """把回归写成 Wiki 中的人机双通读报告；门禁可直接回读此文件。"""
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
    path = directory / f"{slug}.md"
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


if __name__ == "__main__":
    sys.exit(main())
