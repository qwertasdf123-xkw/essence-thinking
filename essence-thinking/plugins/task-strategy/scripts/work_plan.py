"""Read-only scheduling over assessed tests and host-reported resources."""
import re


def schedule(items, states, blockers, runtime=None):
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
    if remaining and min(remaining) < 10:
        return dict(mode="wait", reason="额度低于 10%，恢复后重新读取看板与额度", ready=[])
    if blockers:
        return dict(mode="review", reasons=blockers, ready=[])
    ready, waiting = [], {}
    for key, status in states.items():
        if status == "已核验":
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
        ready.append(dict(id=key, status=status, probe=test["probe"], reject=test["reject"],
                          role=role, model=model, tools=candidates[:4],
                          abilities=["Strip", "Stack", "Consolidate"] if status == "核验失败"
                          else ["Explore", "Consolidate"] if status == "依据变化，重验" else ["Consolidate"]))
    return dict(mode="plan" if ready else "review" if waiting else "check-coverage",
                ready=ready, waiting=waiting, quotaChecked=bool(remaining))
