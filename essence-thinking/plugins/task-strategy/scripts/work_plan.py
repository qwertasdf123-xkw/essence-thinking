"""Read-only scheduling over assessed tests and host-reported resources."""
import re


def paused_tests(state, states):
    """Compare the two most recent observations of each still-failing test."""
    failed = {k for k, status in states.items() if status == "核验失败"}
    paused = {}
    for change in reversed(state["history"][-64:]):
        if not failed:
            break
        for key, prior in change.get("prior_evidence", {}).items():
            if key not in failed:
                continue
            failed.remove(key)
            current = state["evidence"][key]
            if prior and prior.get("passed") is False and all(
                prior.get(k) == current.get(k)
                for k in ("signature", "files", "observed", "counter_result", "independent", "contrast")
            ):
                paused[key] = "同一反例没有新证据。暂停重复实验，换独立依据或能区分解释的样本。"
    return paused


def resources(runtime):
    if not isinstance(runtime, (type(None), dict)):
        raise ValueError("runtime 应为对象")
    runtime = runtime or {}
    models = runtime.get("models", {})
    tools = runtime.get("tools", [])
    if not isinstance(models, dict) or not isinstance(tools, list) or not all(
        isinstance(v, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,160}", v) for v in [*models, *tools]
    ) or not all(isinstance(roles, list) and all(r in ("reasoning", "coding", "visual") for r in roles)
                 for roles in models.values()):
        raise ValueError("请提供宿主模型能力与可用工具名")
    remaining = runtime.get("remaining", [])
    if not isinstance(remaining, list) or not all(type(n) in (int, float) and 0 <= n <= 100 for n in remaining):
        raise ValueError("remaining 需要各窗口剩余百分比")
    resets = []
    usage = runtime.get("usage")
    if "usage" in runtime:
        if "remaining" in runtime or not isinstance(usage, dict):
            raise ValueError("usage 应为宿主额度对象，与 remaining 二选一")
        buckets = usage.get("rateLimitsByLimitId") or {}
        if not isinstance(buckets, dict):
            raise ValueError("无效的额度窗口")
        bucket = buckets.get("codex") or usage.get("rateLimits") or {}
        if not isinstance(bucket, dict) or bucket.get("limitId", "codex") != "codex":
            raise ValueError("需要 Codex 额度窗口")
        for key in ("primary", "secondary"):
            window = bucket.get(key)
            if window is None:
                continue
            used = window.get("usedPercent")
            if type(used) not in (float, int) or not 0 <= used <= 100:
                raise ValueError("额度窗口缺少有效 usedPercent")
            remaining.append(100 - used)
            if used > 90:
                resets.append(window.get("resetsAt"))
        if not remaining or (min(remaining) >= 10 and usage.get("ordinaryUsageAllowed") is False):
            return models, tools, remaining, dict(mode="wait", reason="宿主未确认额度可用，请重新查询", ready=[],
                                                  quotaChecked=bool(remaining))
    wait = None
    if remaining and min(remaining) < 10:
        wait = dict(mode="wait", reason="额度低于 10%，恢复后重新读取看板与额度", ready=[], quotaChecked=True)
        if resets and all(type(t) is int and t > 0 for t in resets):
            wait["retryAt"] = max(resets)
    return models, tools, remaining, wait


def schedule(items, states, blockers, runtime=None, *, paused=None):
    models, tools, remaining, wait = resources(runtime)
    if wait:
        return wait
    if blockers:
        return dict(mode="review", reasons=blockers, ready=[], quotaChecked=bool(remaining))
    ready, waiting = [], {}
    for key, status in states.items():
        if status == "已核验":
            continue
        if paused and key in paused:
            waiting[key] = paused[key]
            continue
        if status not in ("待核验", "核验失败", "依据变化，重验"):
            waiting[key] = status
            continue
        test = items[key]
        visual = bool(re.search(r"浏览器|截图|界面|browser|screenshot", test["probe"], re.I))
        review = status != "待核验" or test.get("final")
        role = "visual" if visual else "reasoning" if review else "coding"
        model = next((name for name, roles in models.items() if role in roles), None)
        channel = r"browser_snapshot|browser_take_screenshot|view_image|cua_repl" if visual else r"exec_command|shell_command|pwsh|bash"
        candidates = [name for name in tools if re.search(r"(?:^|__)(?:" + channel + r")(?:__js)?$", name)]
        ready.append(dict(id=key, status=status, expected=test["expected"], probe=test["probe"], reject=test["reject"],
                          role=role, model=model, tools=candidates[:4],
                          abilities=["Strip", "Stack", "Consolidate"] if status == "核验失败"
                          else ["Explore", "Consolidate"] if status == "依据变化，重验" else ["Consolidate"]))
    return dict(mode="plan" if ready else "review" if waiting else "check-coverage",
                ready=ready, waiting=waiting, quotaChecked=bool(remaining))
