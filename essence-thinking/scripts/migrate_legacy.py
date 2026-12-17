#!/usr/bin/env python3
"""migrate_legacy.py — 把 v1.2 及更早的进化库迁到 v1.5.0 证据 schema。

旧库的问题：v1.1.x 的 et_log.py 给每条新模式直接写 "状态：active"，
既没有来源案例，也没有支持/反例与晋升门禁——这是"自评闭环"的产物。
v1.5.0 的语义是：只有 active 可作为可靠复用依据；没有独立核验的模式
最多只能是 hypothesis。

迁移不做两件事：
- 不编造独立核验。历史日志没有独立核验，就不写 independent_evidence。
- 不静默降级或静默保留。降级会被记录在迁移报告里，并保留原文件备份；
  想让某条模式继续可用，必须由人显式 --attest 具名核验。

用法：
  python scripts/migrate_legacy.py --workspace <项目>              # 预演
  python scripts/migrate_legacy.py --workspace <项目> --apply      # 落盘
  python scripts/migrate_legacy.py --workspace <项目> --apply \
      --attest "命令行先判沙箱=已用 echo 复测，零输出可复现"
"""
import argparse
import datetime
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import et_log as core  # noqa: E402  复用同一份契约与索引逻辑


def _force_safe_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def parse_legacy_log(path: Path) -> dict:
    """解析旧版思维日志：日期/触发/阶段/本质链/红队判定/新模式。"""
    text = path.read_text(encoding="utf-8")
    fields = {}
    for m in re.finditer(r"^-\s*([^：:\n]+)[：:]\s*(.*)$", text, flags=re.M):
        fields.setdefault(m.group(1).strip(), m.group(2).strip())
    heading = ""
    match = re.search(r"^#\s+(.*)$", text, flags=re.M)
    if match:
        heading = match.group(1).strip()
    anchors = sorted(set(re.findall(r"[\w./\\-]+\.(?:py|ps1|mjs|js|ts|json|md|yml|yaml):\d+(?:-\d+)?", text)))
    # 非 file:line 形式的事实引用也算线索：反引号代码标识、十六进制码、带单位的测量值
    markers = sorted(set(re.findall(r"`[^`\n]{2,40}`", text)))
    markers += sorted(set(re.findall(r"0x[0-9A-Fa-f]{4,}", text)))
    markers += sorted(set(re.findall(r"\d+(?:\.\d+)?\s*(?:ms|秒|分钟|MB|GB|KB|%|次|条|行)", text)))
    return {
        "path": path,
        "stem": path.stem,
        "date": fields.get("日期", path.stem[:10]),
        "task": fields.get("触发") or heading.replace("思维日志：", "").strip(),
        "stages": [s.strip() for s in fields.get("阶段轨迹", "").split(",") if s.strip() and s.strip() != "（未记录）"],
        "chain": fields.get("本质层级链", ""),
        "verdict": fields.get("红队判定", "NOT_RUN"),
        "patterns": [p.strip() for p in re.split(r"[|｜、]", fields.get("新模式", "")) if p.strip() and p.strip() != "无"],
        "anchors": anchors,
        "evidence_markers": markers,
        "revision": fields.get("框架修订", ""),
    }


def case_id_for(log: dict) -> str:
    digest = hashlib.md5(f"{log['stem']}|{log['task']}".encode("utf-8")).hexdigest()
    return f"case-mig-{digest[:12]}"


def parse_source_and_date(title: str) -> tuple:
    """旧格式标题：### <名>｜来源：<slug>｜提出：<YYYY-MM-DD>。"""
    source = re.search(r"来源：\s*([^｜|]+)", title)
    proposed = re.search(r"提出：\s*([0-9-]{8,10})", title)
    return (source.group(1).strip() if source else ""), (proposed.group(1) if proposed else "")


def similarity_match(pattern: dict, logs: list, date: str = "", margin: float = 1.3):
    """slug 对不上时按内容相似度兜底：BM25 打分且要求明显领先，否则不猜。"""
    if not logs:
        return None
    text = " ".join([
        pattern["name"],
        pattern["fields"].get("适用条件", ""),
        pattern["fields"].get("本质", ""),
        pattern["fields"].get("复用方式", ""),
    ])
    query = core.tokenize(text)
    docs = [core.tokenize(log["task"] + " " + log["chain"][:1500]) for log in logs]
    scores = core.bm25_scores(docs, query)
    ranked = sorted(zip(scores, [log["stem"] for log in logs]), key=lambda x: -x[0])
    best_score, best_stem = ranked[0]
    second_score = ranked[1][0] if len(ranked) > 1 else 0.0
    if best_score <= 0:
        return None
    # 领先不足 margin 视为歧义：宁可判"无来源"，也不张冠李戴
    if second_score > 0 and best_score < second_score * margin:
        return None
    return next(log for log in logs if log["stem"] == best_stem)


def similarity_match_scoped(pattern: dict, logs: list, date: str):
    """先只在与提出日期同日的日志里找；当天没有日志才放宽到全库，且要求更严（2 倍领先）。"""
    same_day = [log for log in logs if date and log["stem"].startswith(date)]
    if same_day:
        return similarity_match(pattern, same_day, date, margin=1.3), (same_day and "similarity-same-day")
    hit = similarity_match(pattern, logs, date, margin=2.0)
    return hit, "similarity-wide"


def match_log_for_pattern(pattern: dict, logs: list):
    """返回 (log, method)。method ∈ {slug, date, similarity, none}，写进报告以便审计。"""
    source, date = parse_source_and_date(pattern["title"])
    if not source:
        source = pattern["fields"].get("来源", "")
    slug = re.sub(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-", "", source).strip()
    if slug:
        hits = [log for log in logs if slug in log["stem"]]
        if len(hits) == 1:
            return hits[0], "slug"
        if len(hits) > 1:
            exact = [log for log in hits if date and log["stem"].startswith(date)]
            if len(exact) == 1:
                return exact[0], "slug"
            return None, "none"
    # 没有 slug 命中时才退回日期；同一天多个日志视为歧义，不按日期猜
    if date:
        same = [log for log in logs if log["stem"].startswith(date)]
        if len(same) == 1:
            return same[0], "date"
    by_similarity, method = similarity_match_scoped(pattern, logs, date)
    if by_similarity is not None:
        return by_similarity, method
    return None, "none"


def build_case(log: dict, attestation: str) -> dict:
    """历史日志 -> 案例契约。没有独立核验就如实写 unverified。"""
    return {
        "schema_version": 2,
        "case_id": case_id_for(log),
        "created_at": f"{log['date']}T00:00:00+00:00",
        "skill_version": core.skill_version(),
        "task": log["task"],
        "trigger": log["task"],
        "context": "legacy-migration",
        "activation": "explicit",
        "mode": "baseline",
        "route_id": None,
        "stages": log["stages"],
        "process_verdict": log["verdict"] if log["verdict"] in {"PASS", "REVISE", "REJECT"} else "NOT_RUN",
        "outcome": "validated-success" if attestation else "unverified",
        "expected_result": "",
        "observed_result": log["chain"][:400] if log["chain"] else "",
        "independent_evidence": [f"人工核验：{attestation}"] if attestation else [],
        "negative_checks": [],
        "production_result": "not-observed",
        "false_positive_type": "none",
        "user_correction": "",
        "pattern_hits": [],
        "report_level": "brief",
        "report_path": "",
        "cost": {"tokens": 0, "latency_ms": 0, "unintended_writes": 0},
        "legacy_source": log["stem"],
        "legacy_anchors": log["anchors"],
        "legacy_evidence_markers": log["evidence_markers"],
    }


class ArgsShim:
    """build_case_report 需要的最小属性集。"""

    def __init__(self, case: dict):
        self.task = case["task"]
        self.chain = ""
        self.patterns = []
        self.revision = ""


def render_patterns(header: str, entries: list) -> str:
    out = [header.rstrip(), ""]
    for entry in entries:
        out.append(f"### {entry['title']}")
        for label in ("适用条件", "本质", "复用方式"):
            if entry["fields"].get(label):
                out.append(f"- {label}：{entry['fields'][label]}")
        out.append(f"- 状态：{entry['status']}")
        out.append(f"- 来源案例：{entry['source_case'] or '无'}")
        out.append(f"- 支持案例：{entry['support_case'] or '无'}")
        out.append(f"- 反例案例：{entry['counter_case'] or '无'}")
        out.append(f"- 晋升门禁：{entry['gate']}")
        out.append("")
    return "\n".join(out)


def main() -> int:
    _force_safe_stdio()
    parser = argparse.ArgumentParser(description="把旧进化库迁到 v1.5.0 证据 schema")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--apply", action="store_true", help="真正写盘（默认只预演）")
    parser.add_argument("--attest", action="append", default=[], help="人工核验具名：<模式名>=<核验说明>（可重复）")
    args = parser.parse_args()

    workspace = Path(args.workspace)
    root = workspace / ".essence"
    if not root.is_dir():
        print(f"错误：未找到进化库：{root}", file=sys.stderr)
        return 2
    logs_dir = root / "logs"
    patterns_file = root / "patterns.md"
    if not patterns_file.exists():
        print(f"错误：缺少模式库：{patterns_file}", file=sys.stderr)
        return 2

    attestations = {}
    for item in args.attest:
        if "=" not in item:
            print(f"错误：--attest 需要 <模式名>=<核验说明>：{item}", file=sys.stderr)
            return 2
        name, note = item.split("=", 1)
        attestations[name.strip()] = note.strip()

    # 迁移报告自身也写在文件系统里：必须排除，否则第二次运行会把自己的报告当成历史日志重新摄入
    logs = [
        parse_legacy_log(p)
        for p in sorted(logs_dir.glob("*.md"))
        if not p.stem.endswith("legacy-migration")
    ] if logs_dir.is_dir() else []
    raw = patterns_file.read_text(encoding="utf-8")
    parts = re.split(r"^###\s+", raw, flags=re.M)
    header = parts[0]
    patterns = core.parse_patterns(raw)

    plan_entries = []
    case_by_log = {log["stem"]: build_case(log, "") for log in logs}

    for pattern in patterns:
        log, match_method = match_log_for_pattern(pattern, logs)
        case = case_by_log.get(log["stem"]) if log else None
        # 核验按"模式名"具名（也兼容按日志 stem 指定）；两种键都要能点到同一个案例，
        # 否则会出现"模式自称有支持案例、案例却是 unverified"的自评闭环。
        note = attestations.get(pattern["name"]) or (attestations.get(log["stem"]) if log else None)
        if note and case:
            case["outcome"] = "validated-success"
            case["independent_evidence"] = [f"人工核验（{pattern['name']}）：{note}"]
        attested = bool(note)
        source_case = case["case_id"] if case else ""
        if attested and case:
            status = "candidate"
            support = case["case_id"]
            gate = "候选：已具名人工核验；未过 evolution-gate（需 2 个独立 context、full 回归与实际负例）"
        elif case and (case["legacy_anchors"] or case["legacy_evidence_markers"]):
            # 历史日志带事实锚点 -> 有"验证成功线索"，但 outcome 仍是 unverified：
            # 是线索级候选，不是已核验支持，更不是定理。
            status = "candidate"
            support = ""
            gate = "线索级候选：历史日志含事实锚点但 outcome=unverified；需独立核验、实际负例与 full 回归才能升 active"
        elif case:
            status = "hypothesis"
            support = ""
            gate = "未通过：历史日志无事实锚点，不能作为经验复用（--attest 可具名核验后升为 candidate）"
        else:
            status = "hypothesis"
            support = ""
            gate = "未通过：找不到可回溯的来源日志，不得作为经验复用"
        plan_entries.append({
            "name": pattern["name"],
            "title": pattern["title"],
            "fields": pattern["fields"],
            "status": status,
            "source_case": source_case,
            "support_case": support,
            "counter_case": "",
            "gate": gate,
            "match_method": match_method,
            "matched_log": log["stem"] if log else "",
        })

    migrated_cases = [c for c in case_by_log.values() if c["outcome"] == "validated-success"]
    print(f"模式条目：{len(plan_entries)}")
    print(f"历史日志 -> 案例：{len(case_by_log)}（其中人工核验 {len(migrated_cases)} 条为 validated-success，其余 unverified）")
    print("状态变化：")
    for entry in plan_entries:
        old = entry["fields"].get("状态", "（缺字段）")
        flag = "" if old == entry["status"] else "  <-- 变更"
        print(f"  - {entry['name']}：{old} -> {entry['status']}{flag}")
    if not args.apply:
        print("\n（预演模式，未写盘；加 --apply 落盘）")
        return 0

    paths = core.ensure_tree(workspace)
    backup_dir = root / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(patterns_file, backup_dir / f"patterns-{stamp}.md")

    written = []
    for log in logs:
        case = case_by_log[log["stem"]]
        filename = f"{log['date']}-{core.slugify(log['task'])}-{case['case_id']}.md"
        path = paths["cases_dir"] / filename
        case["report_path"] = str(path.relative_to(paths["root"]))
        path.write_text(core.build_case_report(ArgsShim(case), log["date"], case), encoding="utf-8")
        written.append(path)

    patterns_file.write_text(render_patterns(header, plan_entries), encoding="utf-8")
    total = core.sync_case_index(paths)
    core.sync_evolution_moc(paths)
    if paths["evolution"].exists():
        core.update_evolution(paths["evolution"], f"legacy 迁移：{len(plan_entries)} 条模式迁到证据 schema（{len(written)} 个历史案例）")

    report = [
        f"# 旧库迁移报告 · {datetime.date.today().isoformat()}",
        "",
        f"- 模式条目：{len(plan_entries)}（active {sum(1 for e in plan_entries if e['status'] == 'active')}，"
        f"candidate {sum(1 for e in plan_entries if e['status'] == 'candidate')}，"
        f"hypothesis {sum(1 for e in plan_entries if e['status'] == 'hypothesis')}）",
        f"- 历史案例：{len(written)}（validated-success {len(migrated_cases)}，unverified {len(written) - len(migrated_cases)}）",
        f"- 案例索引：{paths['cases']}（共 {total} 条）",
        f"- 备份：{backup_dir / f'patterns-{stamp}.md'}",
        "",
        "## 逐条状态",
        "",
    ]
    report += [
        f"- {e['name']}：{e['status']}（来源案例 {e['source_case'] or '无'}；匹配方式 {e['match_method']}"
        f"{'→' + e['matched_log'] if e['matched_log'] else ''}）"
        for e in plan_entries
    ]
    report += ["", "## 未做的事", "",
               "- 未编造任何独立核验：没有 --attest 的历史日志一律记为 unverified。",
               "- 未把任何模式直接升到 active：晋升只能走 evolution-gate。",
               "- 未删除历史：原模式库已备份到 .essence/backups/。"]
    reports_dir = root / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"{datetime.date.today().isoformat()}-legacy-migration.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\n已写入：{len(written)} 个案例，{len(plan_entries)} 条模式已迁 schema，备份 {backup_dir / f'patterns-{stamp}.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
