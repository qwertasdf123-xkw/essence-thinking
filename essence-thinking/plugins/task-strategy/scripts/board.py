"""Project board. No model calls. One writer per project."""
import argparse, hashlib, json, os, sys, tempfile
from pathlib import Path
from work_plan import schedule,paused_tests,resources
from board_store import board_base, list_boards, writer
from project_wiki import reconcile,descendants
from method_feedback import validate as validate_feedback, project_feedback
from cognition import choose,effective_needs
from strategy import update_context, nonempty, load_json, check_judgment, check_strength


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# Populated only inside a single locked host refresh. Never reuse across calls.
_read_cache = None

def begin_refresh():
    global _read_cache
    _read_cache = {}

def stamp(p):
    st = p.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

def documents(root, paths):
    require(isinstance(paths,list) and paths and all(nonempty(x) for x in paths), "需要本地依据文件")
    result = {}
    for item in paths:
        p = (root / item).resolve()
        require(p.is_relative_to(root.resolve()) and p.is_file(), "依据缺失或不在工作区 " + item)
        key = (p, stamp(p))
        if _read_cache is not None and key in _read_cache:
            result[item] = _read_cache[key]
            continue
        with p.open("rb") as f:
            h = hashlib.sha256()
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
            result[item] = h.hexdigest()
        require(stamp(p)==key[1], "读取期间依据发生变化 " + item)
        if _read_cache is not None:
            _read_cache[key] = result[item]
    return result


def active(s):
    return {k:v for k,v in s["context_items"].items() if not v.get("retired")}


def assess(root, s, reasons=None):
    items = active(s)
    tasks = {k:v for k,v in items.items() if v["kind"]=="test"}
    goals = [k for k,v in items.items() if v["kind"]=="goal"]
    flags = [] if goals else ["缺少最终目标"]
    if s.get("pendingChanges"):flags.append("需求变更待核对，暂停沿用旧决定")
    focus=s.get("cognition",{})
    veto=choose(focus)["blockedMaterials"]
    if veto:flags.append("用途越界 "+", ".join(veto))
    if effective_needs(focus) & {"facts","boundary"}:
        flags.append("先解决缺失事实或范围，再清除对应 needs")
    if not tasks:
        flags.append("尚未定义验收")
    used, stack, status, signatures = set(), set(), {}, {}
    def visit(k):
        if k in status:
            return
        require(k not in stack, "循环依赖 " + k)
        stack.add(k)
        t = tasks[k]
        deps = t.get("depends",[])
        require(isinstance(deps,list) and all(nonempty(x) for x in deps), "depends 应为 ID 列表")
        used.update(deps)
        missing = []
        for d in deps:
            if d in tasks:
                visit(d)
                if status[d] != "已核验":
                    missing.append(d)
            elif d not in items or items[d]["kind"] in ("question","assumption"):
                missing.append(d)
        stack.remove(k)
        sig = digest([t,{d:signatures.get(d,items.get(d)) for d in goals+deps}])
        if t.get("final") and (focus.get("materials") or focus.get("probe")):
            sig=digest([sig,focus.get("materials",{}),focus.get("probe")])
        ev = s["evidence"].get(k)
        state = "待核验"
        if not goals or not all(nonempty(t.get(x)) for x in ("expected","reject","probe")):
            state = "标准未定"
        elif missing:
            state = "前提未满足 " + ", ".join(missing)
        elif ev:
            try:
                current = documents(root,list(ev["files"]))
            except (OSError,ValueError):
                current = None
            if ev["signature"] != sig or current != ev["files"]:
                state = "依据变化，重验"
                if reasons is not None:
                    reasons[k] = ("要求或依赖已变" if ev["signature"] != sig else
                                  "依据不可读，结论未知" if current is None else "依据内容已变")
            else:
                state = "已核验" if ev["passed"] else "核验失败"
        status[k] = state
        signatures[k] = digest([sig,ev]) if state=="已核验" else sig
    for k in tasks:
        visit(k)
    finals = [k for k,t in tasks.items() if t.get("final") is True]
    covered = set()
    def mark(k):
        if k in tasks and k not in covered:
            covered.add(k)
            for d in tasks[k].get("depends",[]):
                mark(d)
    for k in finals:
        mark(k)
    if not finals:
        flags.append("缺少最终验收项")
    elif set(tasks)-covered:
        flags.append("最终验收未覆盖 " + ", ".join(sorted(set(tasks)-covered)))
    for k,v in items.items():
        if v["kind"] in ("constraint","use") and k not in used:
            flags.append("约束未分配验收 " + k)
    return status, signatures, flags


def mismatch(c):
    """A prediction is explicit. Equal observations alone have no verdict."""
    import math
    require(isinstance(c,dict) and set(c)=={'change','measure','before','after','expect'},
            'contrast 只填 change, measure, before, after, expect')
    require(all(isinstance(c[k],str) and c[k].strip() and len(c[k])<=180 for k in ('change','measure'))
            and c['expect'] in ('same','different'),'描述单一改动和观测项，expect 用 same 或 different')
    require(all(type(c[k]) in (int,float) and abs(c[k])<=2**53 and math.isfinite(c[k]) for k in ('before','after')),
            '只接受可比较的有限数值，带噪声观测请先按既定判据归类')
    return (c['before']==c['after']) != (c['expect']=='same')


def trial_filter(root):
    # Historical trials are candidates only when their original inputs still match.
    budget = 8 * 1024 * 1024
    checked = {}
    def eligible(row):
        nonlocal budget
        files = row.get("files")
        if not isinstance(files,dict) or not files:return False
        for f, expected in files.items():
            try:
                if f not in checked:
                    p = (root/f).resolve()
                    if not p.is_relative_to(root) or not p.is_file() or len(checked)>=64:return False
                    size = p.stat().st_size
                    if size>budget:return False
                    budget -= size
                    checked[f] = documents(root,[f])[f]
                if checked[f]!=expected:return False
            except (ValueError,OSError,TypeError):
                checked[f] = None
                return False
        return True
    return eligible


def route_review(s,states,eligible=None):
    # Reuse the existing versioned evidence. Only the same task, contract,
    # intervention and measurement may inherit a prior counterexample.
    for k in sorted(states,key=lambda key:states[key]!='核验失败'):
        if states[k] not in ('核验失败','已核验'):continue
        ev=s['evidence'].get(k,{})
        c=ev.get('contrast')
        if not c:continue
        def related(x):
            return (x and x.get('signature')==ev.get('signature') and x.get('contrast')
                    and all(x['contrast'].get(a)==c[a] for a in ('measure','change','expect')))
        history=[h.get('prior_evidence',{}).get(k) for h in s['history'][-64:]]
        old=[x for x in history if related(x) and (eligible is None or eligible(x))]
        misses=[x for x in old if mismatch(x['contrast'])]
        if mismatch(c):
            same=bool(old and old[-1]['contrast']==c and old[-1].get('files')==ev.get('files')
                      and all(old[-1].get(key)==ev.get(key) for key in ('counter_result','independent','observed')))
            message=('暂停重复实验，换独立证据或能区分解释的样本。' if same else
                     '先查改动是否生效、观测能否区分路径。未定位前不扩大投入。' if c['expect']=='different'
                     else '核查隔离边界和其他变量，定位原本应保持稳定的结果为何改变。')
            item=dict(test=k,status='pause' if same else 'reconsider',contrast=c,reason=message)
            wins=[x for x in old if x.get('passed') and not mismatch(x['contrast'])]
            if wins:item['recall']=wins[-1]['mechanism'][:200]
            return item
        if ev.get('passed') and misses and all(v=='已核验' for v in states.values()):
            return dict(test=k,status='candidate',contrast=c,previous=misses[-1]['contrast'],
                        lesson=ev['mechanism'][:240],boundary=ev['boundary'][:240],
                        reason='同一验证曾失败，本次通过。仅留项目候选，未证明因果或普适性。')
    return None


def independence_hint(result, files):
    """Cheap warning only. A repeated description need not mean a shared origin."""
    def normalized(field):
        return " ".join(result[field].split())
    check = normalized("independent")
    if check in (normalized("observed"), normalized("counter_result")):
        signal = "独立核对与观察或反例的描述相同"
    elif len(files) > 1 and len(set(files.values())) == 1:
        signal = "本次多份依据内容完全相同"
    else:
        return None
    return (signal + "。若同源会影响决定，想想全过仍会漏什么，"
            "从授权范围找一个未按原假设筛选的实际样本。已有独立依据就停，缺证限定结论。")


def advance(root,s,event,attention=None):
    require(event["base"]==s["revision"],"旧版本，请先恢复看板")
    require(nonempty(event.get("why")),"需说明变化依据")
    delta, results = event.get("delta",{}), event.get("results",{})
    require(isinstance(results,dict) and bool(delta)!=bool(results),"先登记目标与标准，再单独核验")
    items = update_context(s["context_items"],delta)
    for k,v in delta.items():
        if k in s["context_items"]:
            require(v["anchor"]!=s["context_items"][k]["anchor"],"修订必须使用新锚点")
    ns = dict(s,context_items=items,evidence=dict(s["evidence"]),revision=s["revision"]+1)
    states,sigs,flags = assess(root,ns)
    if results:
        require(not flags,"；".join(flags))
    independence = None
    for k,r in results.items():
        require(states.get(k) in ("待核验","依据变化，重验","核验失败","已核验"),"请先完成验收前提 " + k)
        require(all(nonempty(r.get(x)) for x in ("observed","counter_result","independent","locator","mechanism","boundary")),
                "缺观察、反例结果、独立核对、定位、机制或边界")
        require(type(r.get("passed")) is bool,"需明确核验结论")
        if 'feedback' in r:
            validate_feedback(r['feedback'])
        if 'contrast' in r and mismatch(r['contrast']):
            require(not r['passed'],'对照与预测冲突，保留原始结果并用 passed=false 提交，先复审路线')
        files=documents(root,r.get("paths"))
        if "judgments" in r:
            rows=r["judgments"]
            require(isinstance(rows,list) and 0<len(rows)<=8,"judgments 只放 1 至 8 条关键结论")
            for idx,row in enumerate(rows):
                issues=check_judgment(row,root,files)
                require(not issues,f"judgments[{idx}] "+"；".join(issues))
        if r["passed"] and s.get("sources"):
            check_strength(root,s["sources"],files,r.get("judgments",[]),attention)
        if r["passed"] and attention is not None and not attention and not independence:
            independence = independence_hint(r, files)
        if states[k]=="已核验":
            # An explicit recheck must not drop previously verified sources.
            files={**s["evidence"][k]["files"],**files}
            # assess exposes a downstream dependency digest for verified rows.
            sigs[k]=s["evidence"][k]["signature"]
        ns["evidence"][k]=dict(r,paths=list(files),signature=sigs[k],files=files)
    if independence and not attention:
        attention.append(independence)
    old = assess(root,s)[0]
    now = assess(root,ns)[0]
    changes = [k+" "+old.get(k,"新增")+" → "+now.get(k,"撤销") for k in sorted(set(old)|set(now)) if old.get(k)!=now.get(k)]
    prior = {k:s["context_items"].get(k) for k in delta}
    prior_ev = {k:s["evidence"].get(k) for k in results}
    ns["history"] = s["history"]+[dict(why=event["why"],changed=list(delta or results),prior=prior,prior_evidence=prior_ev,changes=changes)]
    return ns


def render(root,s,focus=None,eligible=None):
    eligible=eligible or trial_filter(root)
    status,_,flags=assess(root,s)
    items=active(s)
    if focus:
        require(focus in status,"未知验收项")
    lines=["# 项目看板 · 第 "+str(s["revision"])+" 版",""]
    if s["history"]:
        h=s["history"][-1]
        lines += ["本轮 "+h["why"]+"（"+", ".join(h["changed"])+"）",*["- "+x for x in h["changes"]],""]
    ids=set(items)
    if focus:
        ids={focus,*items[focus].get("depends",[])}
        ids.update(k for k,v in items.items() if v["kind"] in ("goal","constraint"))
    labels={"goal":"目标","constraint":"约束","question":"待确认","assumption":"假设","use":"用途","preference":"偏好"}
    for k,t in items.items():
        if k in ids and k not in status:
            lines.append("- "+labels[t["kind"]]+" "+k+" · "+t["text"]+" 〔"+t["anchor"]+"〕")
    lines.extend("- 暂停验收 · "+x for x in flags)
    for k,st in status.items():
        if k not in ids:
            continue
        t=items[k]
        lines+=["","## "+k+" · "+t["text"]+" ｜ "+st,
                "- 回查 "+t["anchor"]+" · "+t.get("probe","待定义"),
                "- 依赖 "+(", ".join(t.get("depends",[])) or "最终目标"),
                "- 应看到 "+t.get("expected","待定义"),
                "- 必须排除 "+t.get("reject","待定义")]
        if k in s["evidence"] and st=="已核验":
            ev=s["evidence"][k]
            lines+=["- 上次依据 "+", ".join(ev["files"])+" · "+ev["locator"],
                    "- 机制与边界 "+ev["mechanism"]+" ｜ "+ev["boundary"],
                    "- 观察 "+ev["observed"]+" ｜ 反例 "+ev["counter_result"]+" ｜ 独立核对 "+ev["independent"]]
    ready=not flags and all(x=="已核验" for x in status.values())
    review=route_review(s,status,eligible) if not flags else None
    hint=project_feedback(s,status,eligible) if not flags else None
    if hint:
        lines+=["","方法对照 · "+(hint["candidate"] or hint["baseline"])+" · "+hint["reason"]]
    if review:lines+=['','路线复审 · '+review['reason']]
    lines+=["","记录状态 · "+("已登记项均核验，仍需独立确认目标覆盖" if ready else "尚有未通过项，不可宣告整体完成")]
    return "\n".join(lines)+"\n",ready


def save(path,data):
    raw=data.encode("utf8")
    require(path.resolve()==path,"输出路径越界")
    if path.is_file() and path.stat().st_size==len(raw) and path.read_bytes()==raw:return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(raw)
    os.replace(f.name,path)


def update_timeline(base,moc,s):
    """Only rebuild the audit page after a revision or a changed/missing projection."""
    source=base/"project.json"
    target=moc/"changes.md"
    record=base/"wiki-timeline.json"
    if any(file.resolve()!=file for file in (source,target,record)):
        raise ValueError("Wiki 历史路径越界")
    def timeline_stamp():
        return [s["revision"],list(stamp(source)),list(stamp(target))]
    try:
        if json.loads(record.read_text("utf8"))==timeline_stamp():return
    except (OSError,ValueError):
        pass
    current=dict(s["context_items"])
    timeline=[]
    def label(item):
        if not item or item.get("retired"):
            return "未生效"
        return item["text"]+" 〔"+item["anchor"]+"〕"
    for i,h in reversed(list(enumerate(s["history"],1))):
        row=[f"## v{i} · "+h["why"]]
        for key,old in h["prior"].items():
            new=current.get(key)
            row.append("- "+key+" · "+label(old)+" → "+label(new))
            for field in ("expected","reject","probe","depends","final","kind"):
                a,b=(old or {}).get(field),(new or {}).get(field)
                if old and a!=b:
                    row.append(f"  - {field} · {a} → {b}")
            current[key]=old
        row.extend("- "+x for x in h["changes"])
        timeline.extend(row+[""])
    save(target,"\n".join(["# 变更历史 · 新到旧",""]+timeline)+"\n")
    if source.exists():save(record,json.dumps(timeline_stamp()))


def publish(root,s,*,defer=False,eligible=None,base=None):
    """Regenerate derived views only. The custom snapshot and topic files are not overwritten."""
    base=base or root/".essence"
    moc=base/"wiki"/"moc"
    require(moc.resolve()==moc,"Wiki 路径越界")
    moc.mkdir(parents=True,exist_ok=True)
    states,_,flags=assess(root,s)
    items=active(s)
    rev=s["revision"]
    doc=["# 有效决定与验收 · v"+str(rev),"","[当前看板](../../board.md) · [项目状态](../../project.json)",""]
    cards=[]
    for k,v in items.items():
        if k not in states:
            doc.append(f"- [{v['kind']}] {k} · {v['text']} 〔{v['anchor']}〕")
    for k,status in states.items():
        t=items[k]
        doc.extend(["",f"## {k} · {t['text']} ｜ {status}",
                    "- 依赖 "+", ".join(t.get("depends",[])),
                    "- 原始依据入口 "+t["anchor"]+" · "+t.get("probe","待补"),
                    "- 拒绝条件 "+t.get("reject","待补")])
        ev=s["evidence"].get(k,{})
        if ev:
            doc.append("- 历史证据 "+", ".join(ev["files"])+" · "+ev["locator"])
        if flags:
            status="；".join(flags)
        cards.append({"key":k,"title":t["text"],"description":status+" · "+t.get("probe","待补"),
                      "rationale":t.get("expected") or "需要补齐验收目标",
                      "rejected":t.get("reject") or "尚未界定反例",
                      "summary":ev.get("observed","") if status=="已核验" else "",
                      "status":"done" if status=="已核验" else "todo"})
    update_timeline(base,moc,s)
    latest=next((list(h["prior"])[:6] for h in reversed(s["history"]) if h["prior"]),[])
    pending=[k for k in states if states[k]!="已核验"]
    overview=[f"# 当前 · v{rev}","[生效规则](moc-project.md) · [专题引用](essence-references.md) · [历史，勿作现行依据](changes.md)",""]
    overview.extend("- "+v["text"] for v in items.values() if v["kind"]=="goal")
    overview.append(f"\n## 未闭环 {len(pending)} / {len(states)}")
    overview.extend("- 暂停验收 · "+x for x in flags[:3])
    for k in pending[:3]:
        overview.append(f"- {k} · {states[k]} · "+items[k]["text"]+" · "+items[k].get("probe","先补标准"))
    if not flags and not pending:
        overview.append("已登记项通过，交付前仍需核对目标覆盖。")
    if latest:
        overview+=["","## 最近变动 · 现行值节选"]
        for key in latest:
            value=items.get(key,{}).get("text","已撤销")
            overview.append("- "+key+" · "+value[:140]+("…" if len(value)>140 else ""))
    review=route_review(s,states,eligible or trial_filter(root)) if not flags else None
    if review:
        overview.extend(['','## 路线复审',review['reason'],review.get('lesson',''),review.get('boundary','')])
    summary="\n".join(overview)+"\n"
    doc[1]="[当前摘要](now.md) · [全部变更](changes.md)"
    doc+=["","[修订记录与替代理由](changes.md)"]
    save(moc/"moc-project.md","\n".join(doc)+"\n")
    view={"revision":rev,"cards":cards,"routeReview":review}
    if defer:return summary,view
    notes,_,_=reconcile(root,s,items,save,base=base,force=bool(states) and all(v=="已核验" for v in states.values()))
    if notes:
        summary+="\n引用待核对 "+str(len(notes))+" 项，见 [专题引用](essence-references.md)\n"
        for card in cards:
            if items[card["key"]].get("final"):card.update(status="todo",summary="",description="专题引用待核对")
    save(moc/"now.md",summary)
    save(base/"kanban-view.json",json.dumps(view,ensure_ascii=False,indent=2))
    return notes


def recall(root,s,term):
    """Find evidence and dependents without putting the entire wiki into the prompt."""
    term=term.strip().casefold()
    require(term,"空查询")
    items=active(s)
    matches={k for k,v in items.items() if term in json.dumps([k,v,s["evidence"].get(k)],ensure_ascii=False).casefold()}
    stages=assess(root,s)[0]
    matches=descendants(items,matches)
    lines=["# 当前命中与依赖"]
    for k,t in items.items():
        if k in matches or t["kind"]=="goal":
            lines.append(f"- {k} · {t['text']} 〔{t['anchor']}〕 "+stages.get(k,""))
            if k in stages:
                lines.append("  回查 "+t.get("probe","待补")+" · "+", ".join(s["evidence"].get(k,{}).get("files",{})))
    if not matches:
        lines.append("未命中当前决定，请回查原材料。")
    return "\n".join(lines)+"\n"



def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace",type=Path,required=True)
    ap.add_argument("--board",help="看板 ID，default 对应原项目")
    ap.add_argument("--boards",nargs="+",help="按给定看板顺序轮流分配待核验项，配合 --plan")
    ap.add_argument("--list-boards",action="store_true")
    ap.add_argument("--plan",action="store_true",help="按依赖和反例生成只读执行建议")
    ap.add_argument("--runtime",help="宿主能力 JSON 文件，- 从 stdin 读取")
    ap.add_argument("--event")
    ap.add_argument("--focus")
    ap.add_argument("--recall",help="按当前决定、依据位置与依赖召回")
    ap.add_argument("--refresh",action="store_true")
    ap.add_argument("--check",action="store_true")
    args=ap.parse_args()
    root=args.workspace.resolve()
    try:
        require(root.is_dir(),"工作区不存在")
        require(not args.runtime or args.plan,"--runtime 配合 --plan 使用")
        if args.boards:
            require(args.plan and args.board is None,"--boards 仅配合 --plan，不能混用 --board")
            require(len(set(args.boards))==len(args.boards),"请勿重复指定看板")
        if args.plan:
            require(not (args.event or args.refresh or args.check or args.focus or args.recall or args.list_boards),"计划只读，请单独调用")
        if args.list_boards:
            require(not (args.event or args.refresh or args.check or args.board or args.recall or args.focus),"请单独列举看板")
            print(json.dumps(list_boards(root)))
            return 0
        if args.boards:
            result=portfolio(root,args.boards,read_runtime(args))
            print(json.dumps(result,ensure_ascii=False))
            return 0
        if args.board is None and (root/".essence/boards").exists():
            require(not any(k!="default" for k in list_boards(root)),"多个看板，请显式指定 --board，包括 default")
        name="default" if args.board is None else args.board
        base=board_base(root,name)
        if args.event or args.refresh:
            require(not (root/".essence-scope.json").exists(),"受限批次请用 essence_project 核对允许清单")
            with writer(base):
                return run_board(root,base,args)
        return run_board(root,base,args)
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as exc:
        print(str(exc),file=sys.stderr)
        return 2


def read_runtime(args):
    if args.runtime=="-":
        return json.load(sys.stdin)
    return load_json(args.runtime) if args.runtime else None


def plan_for(root,base,s,runtime):
    states,_,flags=assess(root,s)
    try:
        if any(documents(root,[p])[p]!=v for p,v in s.get("sources",{}).items()):
            flags.append("依据变化，先复核")
    except (OSError,ValueError):
        flags.append("依据缺失或不可读，先复核")
    if s.get("loop") and any(h["prior"] for h in s["history"][s["loopRevision"]:]):
        flags.append("复核试验前提")
    if (base/"wiki").exists():
        notes,_,_=reconcile(root,s,active(s),lambda *_:None,base=base,force=True)
        flags.extend(notes)
    return schedule(active(s),states,flags,runtime,paused=paused_tests(s,states))


def portfolio(root,names,runtime):
    from collections import deque
    require(not (root/".essence-scope.json").exists(),"受限批次请用 essence_project")
    _,_,remaining,wait=resources(runtime)
    if wait:
        return wait
    boards,queues={},deque()
    for name in names:
        base=board_base(root,name)
        path=base/"project.json"
        require(path.is_file(),"未登记看板 "+name)
        s=load_json(path)
        require(not s.get("scopeStamp"),"受限批次请用 essence_project")
        plan=plan_for(root,base,s,runtime)
        queue=deque(plan.pop("ready"))
        boards[name]=dict(version=s["revision"],**plan)
        if queue:
            queues.append((name,queue))
    ready=[]
    while queues:
        name,queue=queues.popleft()
        ready.append(dict(board=name,version=boards[name]["version"],**queue.popleft()))
        if queue:
            queues.append((name,queue))
    mode="plan" if ready else "review" if any(p["mode"]=="review" for p in boards.values()) else "check-coverage"
    return dict(mode=mode,ready=ready,boards=boards,quotaChecked=bool(remaining))


def run_board(root,base,args):
    path=base/"project.json"
    s=load_json(path) if path.exists() else dict(revision=0,context_items={},history=[],evidence={})
    require(not s.get("scopeStamp") and not (root/".essence-scope.json").exists(),"受限批次请用 essence_project")
    if args.plan:
        plan=plan_for(root,base,s,read_runtime(args))
        print(json.dumps(dict(board=args.board or "default",version=s["revision"],**plan),ensure_ascii=False))
        return 0
    if args.event:
        attention=[]
        s=advance(root,s,load_json(args.event),attention)
        for hint in attention:print(hint,file=sys.stderr)
    result,ready=render(root,s,args.focus)
    if args.event or args.refresh:
        if args.event:
            save(path,json.dumps(s,ensure_ascii=False,indent=2))
        save(path.with_name("board.md"),render(root,s)[0])
        notes=publish(root,s,base=base)
    elif args.check and (base/"wiki").exists():
        notes,_,_=reconcile(root,s,active(s),lambda *_:None,base=base,force=True)
    else:
        notes=[]
    if notes:
        ready=False
        result+="\nWiki 引用待核对 "+str(len(notes))+" 项，见 wiki/moc/essence-references.md\n"
    if args.recall:
        result=recall(root,s,args.recall)
    if args.board:print("看板 · "+args.board)
    print(result)
    return int(args.check and not ready)


if __name__=="__main__":
    sys.exit(main())
