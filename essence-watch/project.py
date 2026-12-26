"""Trusted host entry. No commands or script paths from model input."""
import sys, json, re, hashlib, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'essence-thinking/plugins/task-strategy/scripts'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from legacy import recall
from cognition import update,choose
from strategy import observation_risks
from board import begin_refresh,trial_filter,project_feedback,route_review,assess,advance,save,render,publish,active,documents,require
root=Path.cwd().resolve()
base=root/'.essence'
def safe(p):
    require(p.resolve()==p and p.is_relative_to(base),'external path denied')
    return p
def history_hits(query,out):
    try:return recall(base,query)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        out['historyWarning']='旧索引无法读取，请保留原件并检查格式。本次不引用历史。'
        return []
def refresh(req):
    begin_refresh()
    safe(base).mkdir(exist_ok=True)
    path=safe(base/'project.json')
    s=json.loads(path.read_text('utf-8-sig')) if path.exists() else dict(revision=0,context_items={},history=[],evidence={})
    attention=[]
    policy=root/'.essence-scope.json'
    require(policy.resolve()==policy,'external policy')
    cfg=json.loads(policy.read_text('utf-8-sig')) if policy.exists() else {}
    if policy.exists():
        require(all(re.fullmatch(r'[a-z0-9_-]{1,40}',cfg.get(k,'')) for k in ('project','epoch')), 'scope project/epoch')
        require(isinstance(cfg.get('allow'),list) and cfg['allow'],'scope needs exact relative allow list')
    stamp=hashlib.sha256(policy.read_bytes()).hexdigest() if cfg else None
    if s.get('scopeStamp')!=stamp and s['revision']:
        raise ValueError('范围已变化，请在独立项目根开始新批次，不覆盖原状态')
        return json.dumps(dict(version=s['revision'],blocked=True,changed=[],review=['范围已变化，旧状态隔离'],rules={},tests={}),ensure_ascii=False)
    if cfg:s['scopeStamp']=stamp
    def permitted(files):
        if cfg:
            for f in files:
                require(isinstance(f,str) and f in cfg['allow'] and not Path(f).is_absolute() and '..' not in Path(f).parts and (root/f).resolve()==root/f,'范围外依据 '+str(f))
    pins=cfg.get('pins',{})
    require(isinstance(pins,dict) and (not cfg or all(isinstance(v,str) for v in cfg['allow'])),'invalid scope')
    permitted(pins)
    def stale_pin(f,v):
        try:return documents(root,[f])[f]!=v
        except (OSError,ValueError):return True
    invalid=[f for f,v in pins.items() if stale_pin(f,v)]
    # A hold changes readiness, never the user's decisions or their revision.
    pending=s.get('pendingChanges',{})
    signal=req.get('hold')
    if signal and s['revision']:
        require(re.fullmatch('[0-9a-f]{24}',signal),'invalid change id')
        pending.setdefault(signal,dict(base=s['revision'],narrow=bool(req.get('narrow'))))
        s['pendingChanges']=pending
        save(path,json.dumps(s,ensure_ascii=False,indent=2))
    fields=req.get('event')
    if fields:
        e=json.loads(fields.lstrip('\ufeff'))
        require(type(e)==dict,'event object')
        require(type(e.get('base')) is int and e['base']==s['revision'],f"当前版本 v{s['revision']}，先无参恢复并核对变更，未覆盖。")
        require(isinstance(e.get('why'),str) and e['why'].strip(),'请给出变更依据 why')
        if 'rule' in e:
            require('rules' not in e,'rule 和 rules 只能提供一个')
            e['rules']=e.pop('rule')
        before=s['revision']
        resolution=e.get('resolveChange')
        keep=resolution is not None and not (e.get('rules') or e.get('delta'))
        if resolution is not None:
            require(isinstance(resolution,str) and resolution in pending,'变更标识过期，先无参恢复')
        if keep:
            require(set(e)<={'base','why','resolveChange'},'保留原决定须单独提供 base、resolveChange 和核对依据 why')
            del pending[resolution]
        require(not pending or not e.get('results'),'需求变更待核对，不能沿用旧决定验收。先修订决定，或说明为何保持原决定。')
        for k in ('rules','delta','results'):
            if e.get(k)=={} or (k in e and e[k] is None):e.pop(k)
        require(before or e.get('rules') or e.get('delta'),'先登记当前项目目标，单独引用资料不能建立项目')
        if e.get('rules') and e.get('delta'):
            for k,v in e['rules'].items():
                d=e['delta'].get(k)
                require(isinstance(d,dict) and not d.get('retired') and d.get('kind') in ('goal','constraint') and d.get('text')==v,'rules 与 delta 冲突，原状态保留。无参恢复后单独提交一种格式')
            e.pop('rules')
        permitted(e.get('paths',[]))
        permitted((e.get('cognition') or {}).get('materials',{}))
        for result in (e.get('results') or {}).values():
            if isinstance(result,dict):
                permitted(result.get('paths',[]))
                require(not invalid,'脚本或对照基准已变化，隔离本次验收')
                require(set(pins)<=set(result.get('paths',[])),'验收应包含已固定的依据')
        if e.get("paths")==[] and not e.get("retirePaths"):
            e.pop("paths")  # No new tracked files. Never clears prior sources.
        old_focus=s.get('cognition',{})
        if 'cognition' in e:
            require(not e.get('results'),'先单独提交 cognition，收到新 version 后再以它为 base 单独提交 results。')
            require(before or e.get('rules') or e.get('delta'),'先提供目标')
            s['cognition']=update(old_focus,e['cognition'])
            if s['cognition']!=old_focus:s['stalls']=0
        if e.get('results'):
            require(isinstance(e['results'],dict) and all(isinstance(x,dict) for x in e['results'].values()),'results.delivery 必须是证据对象，含 paths 文件数组、locator、observed、counter_result、independent、mechanism、boundary 字符串、passed 布尔值。')
            repeated=all(s['evidence'].get(key,{}).get('passed') is False and
                         item.get('passed') is False and
                         all(s['evidence'][key].get(f)==item.get(f) for f in ('observed','counter_result','independent','paths','contrast')) and
                         documents(root,item['paths'])==s['evidence'][key]['files']
                         for key,item in e['results'].items())
            s['stalls']=s.get('stalls',0)+1 if repeated else 0
        e.pop('sources',None)
        for key in ('rules','results','delta'):
            require(key not in e or isinstance(e[key],dict),key+' must be an object')
        require(not (e.get('delta') and e.get('results')),'先单独提交规则变更，再用返回的新版本提交 results。')
        loop=e.get('loop')
        if loop is not None:
            require(isinstance(loop,dict) and all(isinstance(loop.get(k),str) and loop[k].strip() for k in ['sample','accept','reject','choice','why']),'loop requires sample, accept, reject, choice, why')
            require(isinstance(loop.get('methods'),list) and loop['methods'] and all(isinstance(x,str) and x.strip() for x in loop['methods']),'methods must be a list of user suggestions')
            e.setdefault('rules',{})['pilot']='试验对象 '+loop['sample']+'；通过 '+loop['accept']+'；反例 '+loop['reject']+'；本轮 '+loop['choice']+'；理由 '+loop['why']+'；备选 '+ ' / '.join(loop['methods'])
        if 'rules' in e:
            require(not e.get('delta') and not e.get('results'),'先单独提交规则变更，再用返回的新版本提交 results。')
            multi=any(v['kind'] not in ('goal','constraint') and k!='delivery' for k,v in active(s).items())
            delta={}
            for k,text in e['rules'].items():
                require(re.fullmatch('[a-z][a-z0-9_-]{0,49}',k) and isinstance(text,str) and text.strip(),'rules 使用英文小写 ID，值为非空文本。goal 只写稳定目标，format 写份数与布局。')
                require(k!='delivery','rules.delivery 为保留项。提交证据用 results.delivery 对象。')
                require(k!='pilot' or loop,'rules.pilot 是只读摘要。只改格式用 rules.format。修改试验请在 event 顶层提交完整 loop，包含 methods 数组及 choice、why、sample、accept、reject 文本。不要直接写 pilot。')
                prev=s['context_items'].get(k)
                if prev and prev.get('text')==text:continue
                require(not prev or prev['kind'] in ['goal','constraint'],'reserved ID')
                delta[k]=dict(kind='goal' if k=='goal' else 'constraint',text=text,anchor=f"r{e['base']+1}-{k}")
                if prev:delta[k].update(replaces=prev['anchor'],reason=e['why'])
            if multi:
                goals=[k for k,t in active(s).items() if t['kind']=='goal']
                if 'goal' in delta and 'goal' not in active(s) and len(goals)==1:
                    g=goals[0]
                    require(g not in delta,'duplicate goal')
                    delta[g]=dict(delta.pop('goal'),replaces=active(s)[g]['anchor'],reason=e['why'])
                require(not loop,'多阶段项目只修订具体规则或验收项')
                additions=set(delta)-set(active(s))
                targets=e.get('targets',[])
                require(not targets or additions,'targets 只用于新增约束')
                for k in set(delta)-additions:
                    prev=active(s)[k]
                    delta[k]={**prev,**delta[k],'kind':prev['kind']}
                if additions:
                    require(len(additions)==1 and delta[next(iter(additions))]['kind']=='constraint','每次仅新增一条多阶段约束，新增目标使用完整 delta')
                    require(isinstance(targets,list) and targets and all(isinstance(k,str) and active(s).get(k,{}).get('kind')=='test' for k in targets),
                            '新增约束请用 targets 指定受影响的验收 ID，可选 '+', '.join(k for k,v in active(s).items() if v['kind']=='test'))
                    for k in targets:
                        prev=active(s)[k]
                        delta[k]=dict(prev,anchor=f"r{e['base']+1}-{k}",replaces=prev['anchor'],reason=e['why'],
                                      depends=list(dict.fromkeys([*prev.get('depends',[]),*additions])))
            elif e.get('targets'):raise ValueError('单阶段约束自动关联交付，不填 targets')
            keys=sorted((set(active(s))|set(delta))-{'goal','delivery'})
            require(multi or 'goal' in delta or 'goal' in active(s),'need goal')
            old=s['context_items'].get('delivery')
            if not multi and (not old or keys!=old.get('depends')):
                t=dict(kind='test',text='交付复核',expected='符合所有当前约定并可追溯',reject='遗漏要求或依据冲突',probe='逐项核对产物与原始依据',depends=keys,final=True,anchor=f"r{e['base']+1}-delivery")
                if old:t.update(replaces=old['anchor'],reason=e['why'])
                delta['delivery']=t
            if loop and 'delivery' not in delta and (loop!=s.get('loop') or any(h['prior'] for h in s['history'][s.get('loopRevision',0):])):
                delta['delivery']=dict(old,anchor=f"r{e['base']+1}-delivery",replaces=old['anchor'],reason=e['why'])
            if loop and 'delivery' in delta:
                delta['delivery'].update(expected=loop['accept'],reject=loop['reject'],probe=loop['sample']+' · '+loop['choice'])
            e['delta']=delta
        retired=e.get('retirePaths',[])
        if isinstance(retired,str):retired=[retired]
        if isinstance(retired,dict):retired=list(retired)
        require(isinstance(retired,list),'retirePaths must be list')
        retired=[x.get('path',x.get('old',x.get('from'))) if isinstance(x,dict) else x for x in retired]
        hint='迁移示例 {"base":当前版本,"why":"已迁移","retirePaths":["原相对路径"],"paths":["实际存在的新相对路径"]}。旧路径只放 retirePaths，不放 paths。已登记 '+str(list(s.get('sources',{}))[:16])
        require(all(isinstance(x,str) and x in s.get('sources',{}) for x in retired),hint)
        if retired and not e.get('paths'):raise ValueError(hint)
        if 'paths' in e:
            require(isinstance(e['paths'],list) and all(isinstance(x,str) for x in e['paths']),hint)
            e['paths']=[x for x in e['paths'] if x not in retired]
            require(bool(e['paths']),hint)
            require(all(not Path(p).is_absolute() and '..' not in Path(p).parts for p in e['paths']),'local relative paths only')
            e['sources']=documents(root,e['paths'])
        ack=resolution or req.get('ack')
        if ack in pending and e.get('delta'):
            def meaning(row):
                return {k:v for k,v in row.items() if k not in ('anchor','replaces','reason')}
            if any(meaning(v)!=meaning(active(s).get(k,{})) for k,v in e['delta'].items()):
                del pending[ack]
        require(not resolution or resolution not in pending,'决定未发生变化，先核对原要求')
        if not pending:s.pop('pendingChanges',None)
        if 'delta' in e or 'results' in e:
            if e.get('delta') or e.get('results'):s=advance(root,s,e,attention)
            else:require(e['base']==s['revision'],'stale revision')
        else:require(e['base']==s['revision'],'stale revision')
        for key,result in e.get('results',{}).items():
            if result.get('passed') is True:
                for f,stamp in s['evidence'][key]['files'].items():
                    if f in s.get('sources',{}):s['sources'][f]=stamp
        if retired:
            require(isinstance(retired,list) and e.get('paths') and all(f in s.get('sources',{}) and f not in e['paths'] for f in retired),'retirePaths requires registered paths and replacements')
            s['sources']={k:v for k,v in s['sources'].items() if k not in retired}
        if s['revision']==before:
            require(resolution or loop or e.get('next') or e.get('sources') or s.get('cognition',{})!=old_focus,'no change')
            s['revision']+=1
            s['history'].append(dict(why=e['why'],changed=['checkpoint'],prior={},prior_evidence={},changes=[]))
        if keep:s['history'][-1]['changes'].append('复核后保留原决定 '+resolution)
        if loop:
            s['loop']=loop
            s['loopRevision']=s['revision']
        if 'cognition' in e:
            h=s['history'][-1]
            h['prior_cognition']=old_focus
            h['changed'].append('cognition')
            for key,m in e['cognition'].get('materials',{}).items():
                old=old_focus.get('materials',{}).get(key,{})
                h['changes'].append(key+' '+old.get('role','未定')+' → '+s['cognition']['materials'][key]['role']+' / '+m['use'])
        if retired:s['history'][-1]['changes'].append('停止跟踪 '+', '.join(retired)+' → '+', '.join(e['paths']))
        if e.get('next'):s['checkpoint']=str(e['next'])[:400]
        elif e.get('results') or e.get('delta'):
            states,_,flags=assess(root,s)
            s['checkpoint']=next((k+' '+v for k,v in states.items() if v!='已核验'), '核查目标覆盖及未决引用' if not flags else flags[0])
        if e.get('sources'):s['sources']={**e['sources'],**s.get('sources',{})}
        save(path,json.dumps(s,ensure_ascii=False,indent=2))
    if not path.exists():
        out=dict(version=0,protocol='rules',rules={},blocked=True,message='未建立项目，请用 rules 提交首版')
        out['historyHints']=history_hits(req.get('query',''),out)
        return json.dumps(out,ensure_ascii=False)
    changed=list(invalid)
    reasons={}
    verified,_,flags=assess(root,s,reasons)
    accepted={(f,stamp) for k,item in s['evidence'].items() if verified.get(k)=='已核验' for f,stamp in item['files'].items()}
    for f,v in s.get('sources',{}).items():
        try:
            current=documents(root,[f])[f]
            if current==v or (f,current) in accepted:continue
        except (ValueError,OSError):pass
        changed.append(f)
    for f in ['board.md','wiki/moc','kanban-view.json']:safe(base/f)
    eligible=trial_filter(root)
    save(base/'board.md',render(root,s,eligible=eligible)[0])
    summary,v=publish(root,s,defer=True,eligible=eligible)
    moc=base/'wiki/moc'
    rules={k:v['text'] for k,v in active(s).items() if v['kind']!='test'}
    page='# 生效决定\n\n'+'\n\n'.join(slot(k,t) for k,t in rules.items())
    previous=safe(moc/'rules.md')
    old_page=previous.read_text('utf8') if previous.is_file() and previous.stat().st_size<=524288 else None
    # Only a complete copy of the last generated page follows additions/removals.
    # Reconstruct it from its checksummed slots; edited pages keep per-slot protection.
    if old_page:
        parts=re.findall(r'<!-- essence:([\w.-]+):[a-f0-9]{16} -->(.*?)<!-- /essence -->',old_page,flags=re.S)
        if not parts or old_page!='# 生效决定\n\n'+'\n\n'.join(slot(k,t) for k,t in parts):
            old_page=None
    notes=[]
    for p in (base/'wiki').rglob('*.md'):
        if p.parent==moc or p.relative_to(base/'wiki').parts[0] in {'cases','snapshots','archive','history','logs'}:continue
        if p.resolve()!=p or p.stat().st_size>524288:
            notes.append(str(p.relative_to(root))+' 跳过，需人工核对')
            continue
        try:raw=p.read_bytes().decode('utf8')
        except (OSError,UnicodeError):
            notes.append(str(p.relative_to(root))+' 无法读取或非 UTF-8，待复核')
            continue
        def sub(m):
            key,stamp,body=m.groups()
            if key not in rules or hashlib.sha256(body.encode()).hexdigest()[:16]!=stamp:
                notes.append(str(p.relative_to(root))+' '+key+' 人工修改或失效')
                return m[0]
            return slot(key,rules[key])
        updated=page if raw==old_page else re.sub(r'<!-- essence:([\w.-]+):([a-f0-9]{16}) -->(.*?)<!-- /essence -->',sub,raw,flags=re.S)
        if updated!=raw:save(safe(p),updated)
        # A longer current rule may contain the previous text verbatim.
        # Only exempt the exact managed rendering for the same key.
        outside={k:updated.replace(slot(k,value),'\n') for k,value in rules.items()}
        for h in s['history']:
            for k,old in h['prior'].items():
                if old and old.get('text') and old['text']!=rules.get(k) and old['text'] in outside.get(k,updated):notes.append(str(p.relative_to(root))+' '+k+' 旧值待复核')
    save(moc/'rules.md',page)
    now=moc/'now.md'
    checkpoint='先回查用户变更，暂停按旧决定交付' if pending else s.get('checkpoint','复核未闭环事项')
    text=summary+'\n## 恢复位置\n'+checkpoint+'\n'
    if changed or notes:
        text=text.replace('已登记项通过，交付前仍需核对目标覆盖。','尚有来源或引用待复核。')
        text+='\n暂停交付，回查 '+' | '.join(changed+notes)+'\n'
    view=base/'kanban-view.json'
    v['evaluated']=True
    if cfg:v['scope']=cfg['project']+'.'+cfg['epoch']
    for row in v['cards']:
        if row['key']=='delivery' and not pending:
            row['description']+=' · '+s.get('checkpoint','')[:140]
        if (changed or notes) and active(s)[row['key']].get('final'):
            row.update(status='todo',summary='',description='待复核 '+', '.join(changed+notes)[:200])
    stale=bool(s.get('loop')) and any(h['prior'] for h in s['history'][s['loopRevision']:])
    focus=dict(s.get('cognition',{}))
    if s.get('loop') and not stale and not focus.get('probe'):
        focus['probe']={k:s['loop'][k] for k in ('sample','accept','reject')}
    failed='核验失败' in verified.values()
    drift=bool(changed or notes or stale or '依据变化，重验' in verified.values())
    route=choose(focus,passed=bool(verified) and not flags and all(x=='已核验' for x in verified.values()),
                 failed=failed,drift=drift and not (failed and not changed and not notes and not stale),
                 stalled=bool(s.get('stalls')))
    if not s.get('cognition') and not focus and route['mode']=='work':
        route=choose({'needs':['check']})
    insight=route_review(s,verified,eligible) if not drift and not flags else None
    if insight and insight['status']!='candidate' and route['mode'] not in ('hold','clarify'):
        route['reason']=insight['reason']
        if insight['status']=='pause':
            route.update(mode='pause',active={})
    title=' + '.join(route['active']) or route['mode']
    text+='\n## 此刻需要的能力\n'+title+' · '+route['reason']+'\n'
    if route.get('practice'):text+='\n可选练习 · '+route['practice']+'\n'
    if route['parked']:text+='\n暂存 · '+' / '.join(route['parked'])+'\n'
    for row in v['cards']:
        if active(s)[row['key']].get('final'):
            row['description']=title+' · '+row['description']
    if stale:
        for row in v['cards']:
            if active(s)[row['key']].get('final'):row.update(status='todo',summary='',description='请按新决定复审试验')
    # Pin the most recent live change, even when a key was added for the first time.
    current_items=active(s)
    recent=[]
    for h in reversed(s['history']):
        for key in h.get('prior',{}):
            if key in rules and key not in recent:recent.append(key)
        if len(recent)>=6:break
    for row in v['cards']:
        stage=current_items[row['key']]
        applies=[k for k in recent if k in stage.get('depends',[]) or current_items[k]['kind']=='goal']
        if applies:
            key=applies[0]
            row['description']+=' · 生效 '+key+' = '+' '.join(rules[key].split())[:120]
    save(view,json.dumps(v,ensure_ascii=False))
    if s.get('loop'):
        loop=s['loop']
        label='需按新决定复审' if stale else '以交付核验为准'
        text+='\n## 最小验证 · '+label+'\n'+loop['sample']+' → '+loop['choice']+'\n- 通过 '+loop['accept']+'\n- 反例 '+loop['reject']+'\n'
        save(moc/'pilot.md','# 最小验证 · '+label+'\n'+rules.get('pilot','已撤销')+'\n')
    save(now,text)
    out=dict(version=s['revision'],route=route,cognition=s.get('cognition',{}),rules=rules,next=s.get('checkpoint'),changed=changed,review=notes,tests=verified)
    if pending:
        out['pendingChanges']=pending
        out['next']='先核对未登记的用户变更。旧决定仅供比较，禁止按旧版交付。'
    if reasons:out['recheck']=reasons
    # Summarize the last superseded value per decision without reviving it.
    revisions={}
    for number,h in reversed(list(enumerate(s['history'][-64:],max(1,len(s['history'])-63)))):
        for key,old in h.get('prior',{}).items():
            if not old or key in revisions or old.get('kind')=='test':continue
            current=rules.get(key)
            revisions[key]=dict(revision=number,previous=old.get('text','')[:240],
                status='撤销' if current is None else '内容相同' if old.get('text')==current else '被替代',
                reason=h.get('why','')[:160])
    if revisions:
        lines=['# 当前决定与历史差异','历史内容只用于比较，不恢复为规则。']
        for key,item in revisions.items():
            lines.extend(['','## '+key+' · v'+str(item['revision'])+' · '+item['status'],
                          '旧值 '+item['previous'],'现值 '+rules.get(key,'已撤销'),'依据 '+item['reason']])
        save(moc/'decision-diff.md','\n'.join(lines)+'\n')
        out['decisionDiff']=dict(list(revisions.items())[:5])
    elif (moc/'decision-diff.md').is_file():
        save(moc/'decision-diff.md','# 最近 64 次修订无可比较的旧决定')
    out['goalKeys']=[k for k,v in active(s).items() if v['kind']=='goal']
    out['protocol']='delta' if any(t['kind']=='test' and k!='delivery' for k,t in active(s).items()) else 'rules'
    out['recentKeys']=recent[:6]
    out['editable']=[k for k,v in active(s).items() if v['kind'] in ('goal','constraint') and k!='pilot']
    out['testDependencies']={k:v.get('depends',[]) for k,v in active(s).items() if v['kind']=='test'}
    if cfg:out['scope']=dict(project=cfg['project'],epoch=cfg['epoch'],allowed=len(cfg['allow']),invalidPins=invalid)
    if insight:out['routeReview']=insight
    if not drift and not flags and not stale:
        hint=project_feedback(s,verified,eligible)
        if hint:out['methodFeedback']=hint
    out['trackedPaths']=list(s.get('sources',{}))[:32]
    if len(s.get('sources',{}))>32:out['trackedPathsTruncated']=True
    if flags:out['blockers']=flags
    if fields and not e.get('results') and (e.get('sources') or e.get('rules')):
        values=sorted(observation_risks(root,s.get('sources',{})))
        if values:
            out['evidenceBoundary']='仅见观察线索 '+', '.join(values[:5])+'。该值只填实测项。没有独立依据的要求一栏写未知，另列实测值。'
    if pending:
        out["action"]="先回查用户原文。修订时提交 base、rules、resolveChange 和 why。无需修改时仅提交 base、resolveChange 和核对依据 why。"
    if changed or notes or drift or failed:
        out['reviewHint']='仅复核受影响的结论。若只按主句行动，依据够吗？先看新旧内容是否同一属性和范围。只补能改变行动的证据，修正受影响的交付。'
    current_claims=[{k:row[k] for k in ('kind','claim','scope','source')}
                    for key,ev in s['evidence'].items() if verified.get(key)=='已核验'
                    for row in ev.get('judgments',[]) if isinstance(row,dict) and all(k in row for k in ('kind','claim','scope','source'))]
    if insight and insight['status']!='candidate':
        out['reviewHint']=insight['reason']
    if current_claims and not (changed or notes or stale or flags or failed or drift):
        out['judgments']=current_claims[:8]
    if stale:
        out['loopToReview']=s['loop']
        out['action']='按新要求复审 loopToReview 后作为顶层 loop 提交，不写 rules.pilot。随后独立核验。'
    out['loopReview']=stale
    out['blocked']=bool(stale or changed or notes or flags or any(v!='已核验' for v in out['tests'].values()))
    save(base/'resume.json' ,json.dumps(out,ensure_ascii=False))
    if attention:out['attention']=attention[0]
    hits=history_hits(req.get('query') or ('' if cfg else rules.get('goal','')),out)
    if hits:out['historyHints']=hits
    return json.dumps(out,ensure_ascii=False)
def slot(k,t):
    t=t.replace('<!--','&lt;!--')
    return '<!-- essence:'+k+':'+hashlib.sha256(t.encode()).hexdigest()[:16]+' -->'+t+'<!-- /essence -->'
if __name__=='__main__':
    try:
        req=json.load(sys.stdin)
        if 'methods' in req:
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'essence-thinking/plugins/router-scan/scripts'))
            from methods import discover
            result=discover(req['methods'],[root/'.dsh/skills',root/'.agents/skills'])
            if result.get('local')=='empty':
                result['next']='项目技能描述未命中。按授权范围补一次不同来源核对即可，不要重复搜索或猜测。'
            if result.get('candidates'):
                result['next']='只读匹配项并核对适用范围。证据足够即停止搜索。'
                result['files']=[str(f.relative_to(root).as_posix()) for name in result['candidates']
                    for f in (root/'.dsh/skills'/name/'SKILL.md',root/'.agents/skills'/name/'SKILL.md')
                    if f.resolve()==f and f.is_file()]
            print(json.dumps(result,ensure_ascii=False))
            sys.exit(0)
        if not req.get('event') and not safe(base/'project.json').exists():
            out=dict(version=0,protocol='rules',rules={},blocked=True,message='未建立项目。讨论、预检或只读任务直接回答。仅有项目变更时提交 rules。')
            out['historyHints']=history_hits(req.get('query',''),out)
            print(json.dumps(out,ensure_ascii=False))
            sys.exit(0)
        safe(base).mkdir(exist_ok=True)
        with safe(base/'state.lock').open('a+b') as lock:
            if os.name=='nt':
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX)
            print(refresh(req))
    except Exception as exc:print('ERROR '+str(exc)[:400]);sys.exit(1)
