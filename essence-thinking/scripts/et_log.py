#!/usr/bin/env python3
"""et_log.py — 生成双通读思维报告、案例索引与进化候选。

- PASS 只表示流程通过，不代表真实成功。
- wiki/cases/*.md 是案例事实源；cases.jsonl 是派生运行索引。
- validated-success / validated-failure 必须有预期、观察和独立核验。
- 新模式只创建 hypothesis 或 candidate，绝不直接成为 active。
"""
import argparse
import datetime
import json
import math
import re
import sys
import uuid
from pathlib import Path

CASE_BEGIN = "<!-- ESSENCE-CASE-BEGIN -->"
CASE_END = "<!-- ESSENCE-CASE-END -->"
SNAPSHOT_TEMPLATE = """# 快照：{project} · {date}
## 当前阶段
{task}（红队判定：{verdict}；结果：{outcome}；案例：{case_id}）
报告：{report_path}
## 框架版本
{version}
## 活跃主题
- [进化过程索引](../moc/moc-evolution.md)
## 最近本质判断
- {date}：{chain}
## 下一步
（待补充）
"""


def slugify(text: str, limit: int = 40) -> str:
    s = re.sub(r"\s+", "-", text.strip())
    s = re.sub(r"[\\/:*?\"<>|]", "", s)
    return s[:limit].strip("-") or "task"


def skill_version() -> str:
    try:
        return (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def ensure_tree(workspace: Path) -> dict:
    root = workspace / ".essence"
    wiki = root / "wiki"
    paths = {
        "root": root,
        "logs": root / "logs",
        "patches": root / "patches",
        "wiki": wiki,
        "cases_dir": wiki / "cases",
        "regressions_dir": wiki / "regressions",
        "moc": wiki / "moc" / "moc-evolution.md",
        "snapshot": wiki / "snapshots" / "latest.md",
        "patterns": root / "patterns.md",
        "evolution": root / "evolution.md",
        "cases": root / "cases.jsonl",
    }
    for key in ("logs", "patches", "cases_dir", "regressions_dir"):
        paths[key].mkdir(parents=True, exist_ok=True)
    (wiki / "inbox").mkdir(parents=True, exist_ok=True)
    (wiki / "snapshots").mkdir(parents=True, exist_ok=True)
    paths["moc"].parent.mkdir(parents=True, exist_ok=True)
    if not paths["patterns"].exists():
        paths["patterns"].write_text(
            "# 共性模式库\n\n只有 active 模式可作为可靠复用依据；candidate/hypothesis 均需继续验证。\n",
            encoding="utf-8",
        )
    if not paths["evolution"].exists():
        paths["evolution"].write_text(
            "# 进化总账\n\n- 模式总数：0（active 0）\n- 候选模式数：0\n- 假设模式数：0\n"
            "- 思维日志数：0\n- 元模式数：0\n- 框架修订次数：0\n\n## 修订历史\n\n（暂无）\n",
            encoding="utf-8",
        )
    return paths


def unique_log_path(logs: Path, date: str, slug: str) -> Path:
    candidate = logs / f"{date}-{slug}.md"
    i = 2
    while candidate.exists():
        candidate = logs / f"{date}-{slug}-{i}.md"
        i += 1
    return candidate


def validate_result(args) -> None:
    if args.outcome in {"validated-success", "validated-failure"}:
        missing = []
        if not args.expected_result:
            missing.append("--expected-result")
        if not args.observed_result:
            missing.append("--observed-result")
        if not args.independent_evidence:
            missing.append("--independent-evidence")
        if missing:
            raise ValueError(f"{args.outcome} 缺少：{', '.join(missing)}")
    if args.production_result == "success" and args.outcome != "validated-success":
        raise ValueError("生产结果为 success 时，任务结果必须是 validated-success")
    if args.outcome == "validated-success" and args.production_result == "failure":
        raise ValueError("生产结果 failure 与 validated-success 冲突")
    if args.outcome == "validated-success" and args.false_positive_type != "none":
        raise ValueError("validated-success 不能同时声明假阳性")
    if args.false_positive_type == "execution" and args.outcome != "validated-failure":
        raise ValueError("execution 假阳性必须对应 validated-failure，不能只凭流程感受判定")
    for field in ("tokens", "latency_ms", "unintended_writes"):
        if getattr(args, field) < 0:
            raise ValueError(f"--{field.replace('_', '-')} 不能为负数")


def build_case(args, created_at: str) -> dict:
    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    level = args.report_level
    if level == "auto":
        level = "brief" if args.activation == "skipped" or len(stages) <= 3 else "full"
    return {
        "schema_version": 2,
        "case_id": args.case_id or f"case-{uuid.uuid4().hex[:12]}",
        "created_at": created_at,
        "skill_version": skill_version(),
        "task": args.task,
        "trigger": args.trigger or args.task,
        "context": args.context,
        "source_family": getattr(args,"source_family",""),
        "activation": args.activation,
        "mode": args.mode,
        "route_id": args.route_id or None,
        "stages": stages,
        "process_verdict": args.verdict or "NOT_RUN",
        "outcome": args.outcome,
        "expected_result": args.expected_result,
        "observed_result": args.observed_result,
        "independent_evidence": args.independent_evidence,
        "negative_checks": args.negative_check,
        "production_result": args.production_result,
        "false_positive_type": args.false_positive_type,
        "user_correction": args.user_correction,
        "pattern_hits": args.hits,
        "report_level": level,
        "report_path": "",
        "cost": {
            "tokens": args.tokens,
            "latency_ms": args.latency_ms,
            "unintended_writes": args.unintended_writes,
        },
    }


def bullets(items, empty="无"):
    return "\n".join(f"- {item}" for item in items) if items else f"- {empty}"


def build_case_report(args, date: str, case: dict) -> str:
    chain = args.chain.replace("|", " → ") if args.chain else "（未记录）"
    patterns = "、".join(args.patterns) if args.patterns else "无"
    common_contract = (
        f"{CASE_BEGIN}\n```json\n{json.dumps(case, ensure_ascii=False, indent=2)}\n```\n{CASE_END}\n"
    )
    if case["report_level"] == "brief":
        return f"""# 思维简报：{args.task}

- 案例：{case['case_id']}｜版本：{case['skill_version']}｜日期：{date}
- 流程判定：{case['process_verdict']}｜真实结果：{case['outcome']}
- 核心理解：{chain}
- 预期／实际：{case['expected_result'] or '未记录'}／{case['observed_result'] or '未记录'}
- 独立证据：{'；'.join(case['independent_evidence']) or '无，故不得视为验证成功'}
- 本次学习：{patterns}；未证明的内容仍保留为假设。
- 下一步：{args.revision or '按未解决问题继续观察，不自动晋升。'}

## 机器可读契约
{common_contract}"""
    return f"""# 思维报告：{args.task}

> 案例 `{case['case_id']}`｜版本 `{case['skill_version']}`｜日期 `{date}`｜模式 `{case['activation']}/{case['mode']}`

## 一、目标、约束与预期

- 用户请求：{case['trigger']}
- 独立场景：{case['context']}
- 预期结果：{case['expected_result'] or '（未记录；因此不能声明验证成功）'}

## 二、思考结构

- 实际阶段：{' → '.join(case['stages']) or '（未记录）'}
- 本质层级链：{chain}
- 路由 ID：{case['route_id'] or '无'}
- 关键关系与推理摘要：（由执行者补充；只写可审计摘要，不堆砌思维流水）

## 三、替代解释与辩证取舍

- 命中模式：{'、'.join(case['pattern_hits']) or '无'}
- 用户纠正：{case['user_correction'] or '无'}
- 正评、攻击与取舍：（由执行者补充；不能只保留支持当前结论的材料）

## 四、真实结果核验

| 项目 | 记录 |
|---|---|
| 流程判定 | {case['process_verdict']}（不等于真实成功） |
| 任务结果 | {case['outcome']} |
| 实际观察 | {case['observed_result'] or '（未记录）'} |
| 生产观察 | {case['production_result']} |
| 假阳性类型 | {case['false_positive_type']} |
| 成本 | tokens={case['cost']['tokens']}，latency_ms={case['cost']['latency_ms']}，unintended_writes={case['cost']['unintended_writes']} |

### 独立核验
{bullets(case['independent_evidence'], '无；保持 unverified，不得补造证据')}

### 实际负例检查
{bullets(case['negative_checks'], '未执行；晋升前必须补充')}

## 五、什么被支持、什么被推翻、什么仍未证明

- 支持：仅由上述独立证据支持的范围，不外推到其他场景。
- 推翻：{case['observed_result'] if case['outcome'] == 'validated-failure' else '本次没有已验证推翻，不代表不存在反例。'}
- 未证明：单次结果、同源重复和未执行负例均不能证明普适性。

## 六、本次学习与进化

- 新假设／候选：{patterns}
- 流程修正：{args.revision or '无'}
- 状态规则：成功最多形成 candidate；失败形成反例或 hypothesis；不直接修改生产本体。

## 七、下一次如何做得更好

- 重放本次负例，并补充一个可能推翻当前理解的新案例。
- 若涉及候选模式，记录基线、候选版本、回归集和回滚目标。
- 下一次评审触发器：（由执行者补充）

## 八、机器可读契约

以下结构化块是本报告的事实源。正文负责解释，结构化块负责恢复与回归；二者冲突时回查外部原始证据。

{common_contract}"""


def write_case_report(paths: dict, args, date: str, case: dict) -> Path:
    filename = f"{date}-{slugify(args.task)}-{case['case_id']}.md"
    path = paths["cases_dir"] / filename
    case["report_path"] = str(path.relative_to(paths["root"]))
    path.write_text(build_case_report(args, date, case), encoding="utf-8")
    return path


def extract_case(text: str, path: Path) -> dict:
    match = re.search(
        re.escape(CASE_BEGIN) + r"\s*```json\s*(\{.*?\})\s*```\s*" + re.escape(CASE_END),
        text,
        flags=re.S,
    )
    if not match:
        raise ValueError(f"案例报告缺少结构化契约：{path}")
    case = json.loads(match.group(1))
    if not case.get("case_id"):
        raise ValueError(f"案例报告缺 case_id：{path}")
    return case


def sync_case_index(paths: dict) -> int:
    # 兼容 v1.3：保留尚无 Markdown 报告的旧事件；新报告覆盖同 case_id 的投影。
    cases = {}
    if paths["cases"].exists():
        for line in paths["cases"].read_text(encoding="utf-8").splitlines():
            if line.strip():
                old = json.loads(line)
                cases[old["case_id"]] = old
    seen_reports = set()
    for path in sorted(paths["cases_dir"].glob("*.md")):
        case = extract_case(path.read_text(encoding="utf-8"), path)
        if case["case_id"] in seen_reports:
            raise ValueError(f"不同案例报告使用相同 case_id：{case['case_id']}")
        seen_reports.add(case["case_id"])
        cases[case["case_id"]] = case
    ordered = sorted(cases.values(), key=lambda c: (c.get("created_at", ""), c["case_id"]))
    paths["cases"].write_text(
        "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in ordered),
        encoding="utf-8",
    )
    return len(ordered)


def sync_evolution_moc(paths: dict) -> None:
    case_links = []
    for path in sorted(paths["cases_dir"].glob("*.md"), reverse=True):
        case = extract_case(path.read_text(encoding="utf-8"), path)
        case_links.append(f"- [{case['created_at'][:10]} · {case['task']}](../cases/{path.name})｜{case['outcome']}｜`{case['case_id']}`")
    regression_links = [
        f"- [{path.stem}](../regressions/{path.name})"
        for path in sorted(paths["regressions_dir"].glob("*.md"), reverse=True)
    ]
    text = "# 进化过程索引\n\n## 思维案例\n" + ("\n".join(case_links) or "（暂无）")
    text += "\n\n## 可回放回归\n" + ("\n".join(regression_links) or "（暂无）")
    text += "\n\n## 当前模式\n\n- [共性模式库](../../patterns.md)（只把 active 当可靠复用依据）\n"
    paths["moc"].write_text(text + "\n", encoding="utf-8")


def build_log(args, date: str, case: dict) -> str:
    chain = args.chain.replace("|", " → ") if args.chain else "（未记录）"
    return f"""# 思维日志：{args.task}
- 日期：{date}
- 案例 ID：{case['case_id']}
- 双通读报告：{case['report_path']}
- 路由 ID：{case['route_id'] or '无'}
- 激活／运行模式：{case['activation']}／{case['mode']}
- 阶段轨迹：{args.stages or '（未记录）'}
- 本质层级链：{chain}
- 红队流程判定：{args.verdict or '（未记录）'}（不等于真实结果）
- 任务结果：{case['outcome']}
- 预期结果：{case['expected_result'] or '（未记录）'}
- 实际观察：{case['observed_result'] or '（未记录）'}
- 独立核验：{'、'.join(case['independent_evidence']) or '无'}
- 负例检查：{'、'.join(case['negative_checks']) or '无'}
- 生产观察：{case['production_result']}
- 假阳性类型：{case['false_positive_type']}
- 用户纠正：{case['user_correction'] or '无'}
- 新模式：{'、'.join(args.patterns) or '无'}
- 框架修订：{args.revision or '无'}
"""


def append_patterns(patterns_file: Path, titles: list, date: str, task: str, case: dict) -> int:
    if not titles:
        return 0
    state = "candidate" if case["outcome"] == "validated-success" else "hypothesis"
    with patterns_file.open("a", encoding="utf-8") as f:
        for title in titles:
            f.write(
                f"\n### {title}｜来源：{date}-{slugify(task)}｜提出：{date}\n"
                f"- 适用条件：（待补；未补齐前不得复用）\n- 本质：（待补，必须含关系）\n"
                f"- 复用方式：（待补）\n- 状态：{state}\n- 来源案例：{case['case_id']}\n"
                f"- 来源报告：{case['report_path']}\n"
                f"- 支持案例：{case['case_id'] if state == 'candidate' else '无'}\n"
                f"- 反例案例：{case['case_id'] if case['outcome'] == 'validated-failure' else '无'}\n"
                f"- 晋升门禁：未通过；不得当作定理或可靠经验\n"
            )
    return len(titles)


def pattern_counts(patterns_file: Path) -> dict:
    text = patterns_file.read_text(encoding="utf-8")
    return {
        "total": len(re.findall(r"^###\s", text, flags=re.M)),
        "active": len(re.findall(r"状态：\s*active\b", text)),
        "candidate": len(re.findall(r"状态：\s*candidate\b", text)),
        "hypothesis": len(re.findall(r"状态：\s*hypothesis\b", text)),
    }


def update_evolution(evo_file: Path, revision: str | None) -> None:
    text = evo_file.read_text(encoding="utf-8")
    text = re.sub(r"(思维日志数：)(\d+)", lambda m: f"{m.group(1)}{int(m.group(2)) + 1}", text)
    if revision:
        text = re.sub(r"(框架修订次数：)(\d+)", lambda m: f"{m.group(1)}{int(m.group(2)) + 1}", text)
    counts = pattern_counts(evo_file.parent / "patterns.md")
    text = re.sub(r"模式总数：\d+（active \d+）", f"模式总数：{counts['total']}（active {counts['active']}）", text)
    for field, key in (("候选模式数", "candidate"), ("假设模式数", "hypothesis")):
        if re.search(rf"{field}：\d+", text):
            text = re.sub(rf"{field}：\d+", f"{field}：{counts[key]}", text)
        else:
            text = text.replace("\n- 思维日志数：", f"\n- {field}：{counts[key]}\n- 思维日志数：", 1)
    if revision:
        date = datetime.date.today().isoformat()
        text = text.replace("## 修订历史\n\n（暂无）\n", "## 修订历史\n")
        text += f"\n- {date}：{revision}\n"
    evo_file.write_text(text, encoding="utf-8")


def replace_section(text: str, heading: str, body: str) -> str:
    pattern = rf"(## {re.escape(heading)}\n)(.*?)(?=\n## |\Z)"
    if re.search(pattern, text, flags=re.S):
        # 用函数做替换，绝不用 f-string 当替换模板：body 里含 Windows 反斜杠路径
        # （wiki\cases\...）时，\c 会被当成非法转义，re.sub 直接抛 PatternError。
        return re.sub(pattern, lambda m: m.group(1) + body + "\n", text, count=1, flags=re.S)
    return text.rstrip() + f"\n\n## {heading}\n{body}\n"


def refresh_snapshot(snapshot: Path, workspace: Path, args, date: str, case: dict) -> None:
    chain = args.chain.replace("|", " → ") if args.chain else "（未记录）"
    verdict = args.verdict or "（未记录）"
    current = f"{args.task}（红队判定：{verdict}；结果：{case['outcome']}；案例：{case['case_id']}）\n报告：{case['report_path']}"
    if snapshot.exists():
        text = snapshot.read_text(encoding="utf-8")
        text = re.sub(
            r"# 快照：.*? · \d{4}-\d{2}-\d{2}",
            lambda m: f"# 快照：{workspace.name} · {date}",
            text,
            count=1,
        )
        text = replace_section(text, "当前阶段", current)
        text = replace_section(text, "框架版本", skill_version())
        match = re.search(r"## 最近本质判断\n(.*?)(?=\n## |\Z)", text, flags=re.S)
        old = [line for line in match.group(1).strip().splitlines() if line.strip()] if match else []
        text = replace_section(text, "最近本质判断", "\n".join([f"- {date}：{chain}"] + old[:4]))
        if "moc-evolution.md" not in text:
            if "## 活跃主题" in text:
                text = text.replace("## 活跃主题", "## 活跃主题\n- [进化过程索引](../moc/moc-evolution.md)", 1)
            else:
                text += "\n## 活跃主题\n- [进化过程索引](../moc/moc-evolution.md)\n"
        snapshot.write_text(text, encoding="utf-8")
    else:
        snapshot.write_text(SNAPSHOT_TEMPLATE.format(
            project=workspace.name, date=date, task=args.task, verdict=verdict,
            outcome=case["outcome"], case_id=case["case_id"], report_path=case["report_path"],
            version=skill_version(), chain=chain,
        ), encoding="utf-8")


def append_patch(patches_dir: Path, task: str, proposals: list, date: str, case: dict) -> Path:
    path = patches_dir / f"{date}.md"
    if not path.exists():
        path.write_text(f"# 本体补丁提案 · {date}\n\n所有提案先进入门禁；不得直接修改生产本体。\n", encoding="utf-8")
    existing = len(re.findall(r"^### PATCH-", path.read_text(encoding="utf-8"), flags=re.M))
    with path.open("a", encoding="utf-8") as f:
        for i, proposal in enumerate(proposals, start=existing + 1):
            f.write(
                f"\n### PATCH-{date}-{i}｜类型：（待判定：nonbehavioral/pattern/route/trigger/protocol）\n"
                f"- 来源：{date}-{slugify(task)}\n- 来源案例：{case['case_id']}\n"
                f"- 来源报告：{case['report_path']}\n- 现状：（待补）\n- 提案：{proposal}\n"
                f"- 新证据／负例／生产结果：{case['outcome']}／{len(case['negative_checks'])} 项／{case['production_result']}\n"
                f"- 影响面：（待补）\n- 回滚目标：（待补）\n- 状态：candidate\n"
            )
    return path


def _force_safe_stdio() -> None:
    """Windows 上 stdout 默认按码页（cp936）编码：中文与符号会让整条命令崩掉。

    分流处理，避免用一种毛病换另一种：
    - 管道（被 Agent/CI 抓取）：改 UTF-8，调用方本来按 UTF-8 解码。
    - 真控制台：保留原码页，只把不可编码字符降级为 '?'。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def tokenize(text: str) -> list:
    """确定性分词：拉丁词 + 中文二元组（不引第三方库）。"""
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9_]+", lowered)
    for run in re.findall(r"[\u4e00-\u9fff]+", lowered):
        if len(run) == 1:
            tokens.append(run)
            continue
        tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def bm25_scores(doc_tokens: list, query_tokens: list, k1: float = 1.5, b: float = 0.75) -> list:
    """标准 BM25 打分：返回与 doc_tokens 等长的分数列表。"""
    total = len(doc_tokens)
    if total == 0:
        return []
    df = {}
    for toks in doc_tokens:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    avgdl = sum(len(t) for t in doc_tokens) / total
    query = set(query_tokens)
    scores = []
    for toks in doc_tokens:
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        dl = len(toks) or 1
        score = 0.0
        for q in query:
            f = tf.get(q, 0)
            if not f:
                continue
            idf = math.log(1 + (total - df[q] + 0.5) / (df[q] + 0.5))
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avgdl))
        scores.append(score)
    return scores


def parse_patterns(text: str) -> list:
    """把 patterns.md 拆成条目：{'name','title','fields','body'}。"""
    entries = []
    for part in re.split(r"^###\s+", text, flags=re.M)[1:]:
        lines = part.splitlines()
        title = lines[0].strip()
        body = "\n".join(lines[1:])
        fields = {}
        for m in re.finditer(r"^-\s*([^：:\n]+)[：:]\s*(.*)$", body, flags=re.M):
            fields[m.group(1).strip()] = m.group(2).strip()
        entries.append({
            "name": title.split("｜")[0].strip(),
            "title": title,
            "fields": fields,
            "body": body,
        })
    return entries


def parse_pattern_index(text: str) -> dict:
    """解析旧版触发词索引（patterns.index.md）：模式名 → 触发词列表。"""
    mapping = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2 or "触发词" in cells[0]:
            continue
        name = cells[1].split("｜")[0].strip()
        words = [w.strip() for w in re.split(r"[、,，/]", cells[0]) if w.strip()]
        if name and words:
            mapping.setdefault(name, []).extend(words)
    return mapping


def trigger_boost(task_text: str, task_bigrams: set, words: list) -> float:
    """触发词命中加成：精确命中权重高，只命中二元组则给弱加成。"""
    boost = 0.0
    for word in words:
        if not word:
            continue
        if word in task_text:
            boost += 2.0 if len(word) >= 3 else 1.0
            continue
        word_bigrams = set(word[i:i + 2] for i in range(len(word) - 1)) or {word}
        overlap = len(word_bigrams & task_bigrams)
        if overlap:
            boost += 0.5 * overlap / max(len(word_bigrams), 1)
    return boost


def run_load(workspace: Path, args) -> int:
    """只读加载入口：L0 snapshot + 检索到的模式 + 主题清单。不写盘。"""
    root = workspace / ".essence"
    if not root.is_dir():
        print(f"未找到进化库：{root}（本任务不阻塞）")
        return 0
    snapshot_path = root / "wiki" / "snapshots" / "latest.md"
    patterns_path = root / "patterns.md"
    index_path = root / "patterns.index.md"
    moc_dir = root / "wiki" / "moc"

    snapshot = snapshot_path.read_text(encoding="utf-8") if snapshot_path.exists() else ""
    entries = parse_patterns(patterns_path.read_text(encoding="utf-8")) if patterns_path.exists() else []
    index = parse_pattern_index(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}

    query = args.task or ""
    query_tokens = tokenize(query)
    query_bigrams = set(t for t in query_tokens if len(t) == 2)
    docs = [tokenize(f"{e['name']} {e['fields'].get('本质', '')} {e['fields'].get('适用条件', '')} {e['body']}") for e in entries]
    scores = bm25_scores(docs, query_tokens)
    ranked = []
    for entry, base in zip(entries, scores):
        boost = trigger_boost(query, query_bigrams, index.get(entry["name"], []))
        total = base + boost
        if total > 0:
            ranked.append({
                "name": entry["name"],
                "title": entry["title"],
                "score": round(total, 4),
                "bm25": round(base, 4),
                "trigger_boost": round(boost, 4),
                "status": entry["fields"].get("状态", "（未标注）"),
                "condition": entry["fields"].get("适用条件", ""),
                "essence": entry["fields"].get("本质", ""),
                "reuse": entry["fields"].get("复用方式", ""),
                "source": entry["fields"].get("来源", ""),
                "source_case": entry["fields"].get("来源案例", ""),
            })
    ranked.sort(key=lambda r: (-r["score"], r["name"]))
    ranked = ranked[: max(args.k, 0)]

    mocs = sorted(p.name for p in moc_dir.glob("*.md")) if moc_dir.is_dir() else []
    budget = max(args.budget, 0)
    snapshot_budget = int(budget * 0.6)
    snapshot_out = snapshot[:snapshot_budget] if snapshot_budget else ""

    if args.format == "json":
        print(json.dumps({
            "schema_version": 1,
            "workspace": str(workspace),
            "query": query,
            "budget_chars": budget,
            "snapshot": snapshot_out,
            "patterns": ranked,
            "mocs": mocs,
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"# 进化库加载（只读）· {workspace}")
    print(f"## L0 snapshot（{len(snapshot_out)}/{len(snapshot)} 字）")
    print(snapshot_out.strip() or "（无 snapshot）")
    print(f"\n## 命中模式（BM25 + 触发词加成，top {len(ranked)}）")
    if not ranked:
        print("（无命中；说明库里没有可复用的相关模式，或任务描述过短）")
    for i, item in enumerate(ranked, 1):
        print(f"{i}. {item['name']}｜score={item['score']}（bm25={item['bm25']} + 触发词={item['trigger_boost']}）｜状态={item['status']}")
        if item["condition"]:
            print(f"   适用条件：{item['condition']}")
        if item["essence"]:
            print(f"   本质：{item['essence']}")
        if item["reuse"]:
            print(f"   复用方式：{item['reuse']}")
    print("\n## 主题（MOC）")
    print("\n".join(f"- {name}" for name in mocs) or "（无）")
    return 0


def make_parser():
    p = argparse.ArgumentParser(description="写入双通读思维报告与证据驱动进化库；--load 为只读检索入口")
    p.add_argument("--workspace", required=True)
    p.add_argument("--task")
    p.add_argument("--load", action="store_true", help="只读加载：L0 snapshot + 按任务检索到的模式 + 主题清单；不写盘")
    p.add_argument("--budget", type=int, default=2000, help="--load 时返回内容的字符预算（默认 2000）")
    p.add_argument("--k", type=int, default=3, help="--load 时返回的模式条数上限（默认 3）")
    p.add_argument("--format", choices=["text", "json"], default="text", help="--load 输出格式")
    p.add_argument("--trigger", default="")
    p.add_argument("--stages", default="")
    p.add_argument("--chain", default="")
    p.add_argument("--verdict", choices=["PASS", "REVISE", "REJECT"], default=None)
    p.add_argument("--hits", nargs="*", default=[])
    p.add_argument("--patterns", nargs="*", default=[])
    p.add_argument("--revision", default="")
    p.add_argument("--no-snapshot", action="store_true")
    p.add_argument("--patch", nargs="*", default=[])
    p.add_argument("--case-id")
    p.add_argument("--route-id")
    p.add_argument("--source-family",default="")
    p.add_argument("--context", default="default")
    p.add_argument("--activation", choices=["explicit", "auto", "skipped"], default="explicit")
    p.add_argument("--mode", choices=["baseline", "shadow", "canary", "production"], default="production")
    p.add_argument("--outcome", choices=["validated-success", "validated-failure", "unverified", "abandoned"], default="unverified")
    p.add_argument("--production-result", choices=["success", "failure", "not-observed"], default="not-observed")
    p.add_argument("--expected-result", default="")
    p.add_argument("--observed-result", default="")
    p.add_argument("--independent-evidence", action="append", default=[])
    p.add_argument("--negative-check", action="append", default=[])
    p.add_argument("--false-positive-type", choices=["none", "activation", "execution", "pattern", "route", "promotion"], default="none")
    p.add_argument("--user-correction", default="")
    p.add_argument("--tokens", type=int, default=0)
    p.add_argument("--latency-ms", type=int, default=0)
    p.add_argument("--unintended-writes", type=int, default=0)
    p.add_argument("--report-level", choices=["auto", "brief", "full"], default="auto")
    p.add_argument("--dry-run", action="store_true")
    return p


def main() -> int:
    _force_safe_stdio()
    args = make_parser().parse_args()
    workspace = Path(args.workspace)
    if not workspace.is_dir():
        print(f"错误：工作区不存在：{workspace}", file=sys.stderr)
        return 1
    if args.load:
        try:
            return run_load(workspace, args)
        except (ValueError, OSError) as exc:
            print(f"只读加载失败：{exc}", file=sys.stderr)
            return 2
    if not args.task:
        print("错误：写入模式必须给 --task（只读加载请用 --load）", file=sys.stderr)
        return 2
    try:
        validate_result(args)
        now = datetime.datetime.now(datetime.timezone.utc)
        date = now.date().isoformat()
        case = build_case(args, now.isoformat())
        if args.dry_run:
            print(json.dumps(case, ensure_ascii=False, indent=2))
            return 0
        paths = ensure_tree(workspace)
        report_path = write_case_report(paths, args, date, case)
        log_path = unique_log_path(paths["logs"], date, slugify(args.task))
        log_path.write_text(build_log(args, date, case), encoding="utf-8")
        total_cases = sync_case_index(paths)
        sync_evolution_moc(paths)
        added = append_patterns(paths["patterns"], args.patterns, date, args.task, case)
        update_evolution(paths["evolution"], args.revision or None)
        if not args.no_snapshot:
            refresh_snapshot(paths["snapshot"], workspace, args, date, case)
        if args.patch:
            patch_path = append_patch(paths["patches"], args.task, args.patch, date, case)
            print(f"补丁候选已追加：{patch_path}（{len(args.patch)} 条，未晋升）")
        print(f"双通读报告已写入：{report_path}")
        print(f"日志已写入：{log_path}")
        print(f"案例派生索引已刷新：{paths['cases']}（共 {total_cases} 条）")
        print(f"新模式候选／假设追加：{added} 条（active 0 条）")
        print(f"进化总账已更新：{paths['evolution']}")
        if not args.no_snapshot:
            print(f"snapshot 已刷新：{paths['snapshot']}")
        return 0
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"结果证据或报告契约校验失败：{exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"进化库写入失败：{exc}。主任务不应因此中断；可用 --dry-run 保留事件。", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
