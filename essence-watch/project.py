"""Trusted host entry. No commands or script paths from model input."""
import sys, json, re, hashlib, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'essence-thinking/plugins/task-strategy/scripts'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from legacy import recall
from project_wiki import reconcile,descendants
from cognition import update,choose
from strategy import observation_risks
from work_plan import schedule
from board_store import board_base, list_boards, writer
from board import begin_refresh,trial_filter,project_feedback,route_review,assess,advance,save,render,publish,active,documents,require
root=Path.cwd().resolve()
base=root/'.essence'
def safe(p):
    require(p.resolve()==p and p.is_relative_to(base),'external path denied')
    return p
def review_fragments(state,event,permitted):
    """Review quotes only. A review cannot change any current decision."""
    rows=event['historyReview']
    require(set(event)=={'base','why','historyReview'},'单独提交历史复核')
    require(isinstance(rows,list) and 1<=len(rows)<=12,'一次复核 1 到 12 个片段')
    reviews=state.setdefault('historyReviews',{})
    for row in rows:
        require(isinstance(row,dict),'需要片段对象')
        revision,key=row.get('revision'),row.get('key')
        require(type(revision) is int and 1<=revision<=len(state['history']) and isinstance(key,str),'无效历史版本或键')
        old=state['history'][revision-1]['prior'].get(key)
        fragment=row.get('fragment')
        require(old and old.get('kind')!='test' and isinstance(fragment,str) and 0<len(fragment.strip())<=500
                and fragment in old.get('text',''),'需要历史决定中的原文片段')
        action=row.get('action')
        require(action in ('keep','drop'),'action 只接受 keep 或 drop')
        item=dict(revision=revision,key=key,fragment=fragment,action=action,reviewed=state['revision']+1)
        if action=='keep':
            paths=row.get('paths')
            require(isinstance(paths,list) and 1<=len(paths)<=8 and all(
                isinstance(p,str) and Path(p).parts and not Path(p).is_absolute() and '..' not in Path(p).parts
                and Path(p).parts[0].lower()!='.essence' and (root/p).resolve()==root/p for p in paths),'需要项目内的独立依据')
            permitted(paths)
            scope=row.get('scope')
            require(isinstance(scope,str) and 0<len(scope.strip())<=180,'注明适用范围')
            item.update(files=documents(root,paths),scope=scope)
        token=json.dumps([revision,key,fragment],ensure_ascii=False)
        reviews[token]=item

def review_status(item,state):
    if item['action']=='drop':return '弃用'
    if any(row['action']=='drop' and row['fragment'] in item['fragment'] for row in state.get('historyReviews',{}).values()):
        return '与弃用片段重叠，待复核'
    if state.get('pendingChanges'):return '需求待核对'
    for change in state['history'][item['reviewed']:]:
        if item['key'] in change['prior'] or 'scope' in change['prior'] or any(
            (old or {}).get('kind')=='goal' or state['context_items'].get(k,{}).get('kind')=='goal'
            for k,old in change['prior'].items()):
            return '决定变化，待复核'
    try:
        if documents(root,list(item['files']))==item['files']:return '保留供参考'
    except (ValueError,OSError):
        pass
    return '依据变化，待复核'

def history_hits(query,out,state=None):
    if not query:return []
    if (root/'.essence-scope.json').exists() or (state or {}).get('scopeStamp'):
        out['historyWarning']='受限批次不读取跨批次历史。'
        return []
    state=state or {}
    reviews=list(state.get('historyReviews',{}).values())
    excluded={r['fragment'] for r in reviews if r['action']=='drop'}
    hits=[]
    words=[w.casefold() for w in query.split() if len(w)>=2]
    for row in reversed(reviews):
        if row['action']!='keep' or any(v in row['fragment'] for v in excluded):continue
        searchable=(row['fragment']+' '+row['scope']+' '+row['key']).casefold()
        if not any(word in searchable for word in words) and not any(
                len(value)>=2 and value.casefold() in query.casefold() for value in (row['fragment'],row['scope'])):continue
        status=review_status(row,state)
        if status=='保留供参考':
            hits.append(dict(title=row['key'],excerpt=row['fragment'],scope=row['scope'],revision=row['revision'],
                             file=list(row['files']),status=status))
            if len(hits)==3:return hits
    try:
        # Legacy copies cannot bypass a project review or revive a superseded decision.
        excluded.update(r['fragment'] for r in reviews)
        excluded.update(old['text'] for h in state.get('history',[]) for old in h['prior'].values()
                        if old and old.get('text') and old.get('kind')!='test')
        hits.extend(recall(base,query,excluded))
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        out['historyWarning']='旧索引无法读取，请保留原件并检查格式。本次不引用历史。'
    return hits[:3]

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
        if 'historyReview' in e:
            require(not pending and not invalid,'先核对当前变更与依据')
            review_fragments(s,e,permitted)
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
            require(e.get('historyReview') or resolution or loop or e.get('next') or e.get('sources') or s.get('cognition',{})!=old_focus,'no change')
            s['revision']+=1
            s['history'].append(dict(why=e['why'],changed=['checkpoint'],prior={},prior_evidence={},changes=[]))
        if 'historyReview' in e:
            h=s['history'][-1]
            h['changed']=['historyReview']
            h['historyReview']=[{k:item[k] for k in ('key','revision','fragment','action')} for item in e['historyReview']]
            h['changes']=[f"历史 v{item['revision']} {item['key']} · {item['action']}" for item in e['historyReview']]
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
        out=dict(board=board,version=0,protocol='rules',rules={},blocked=True,message='未建立项目，请用 rules 提交首版')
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
    summary,v=publish(root,s,base=base,defer=True,eligible=eligible)
    moc=base/'wiki/moc'
    rules={k:v['text'] for k,v in active(s).items() if v['kind']!='test'}
    notes,references,wiki_stats=reconcile(root,s,active(s),save,base=base,force=bool(fields and e.get('results')))
    now=moc/'now.md'
    checkpoint='先回查用户变更，暂停按旧决定交付' if pending else s.get('checkpoint','复核未闭环事项')
    text=summary+'\n## 恢复位置\n'+checkpoint+'\n'
    if changed or notes:
        text=text.replace('已登记项通过，交付前仍需核对目标覆盖。','尚有来源或引用待复核。')
        text+='\n暂停交付，回查 '+' | '.join((changed+notes)[:4])+' 等 '+str(len(changed+notes))+' 项'+'\n'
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
    if route['parked']:text+='\n暂存 '+str(len(route['parked']))+' 项，按需查看 route。\n'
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
    if len(text)>3200:
        text=(f"# 当前 · v{s['revision']}\n[全部现行规则](moc-project.md)\n"+
              "目标节选 "+' / '.join(rules[k] for k,t in current_items.items() if t['kind']=='goal')[:480]+
              "\n下一步 "+checkpoint[:300]+"\n能力 "+title+" · "+route['reason'][:200]+
              "\n未验 "+str(sum(v!='已核验' for v in verified.values()))+" 项，待复核 "+str(len(changed+notes)+len(flags))+" 项。先核对相关原文。\n")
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
    # Report only declared dependencies. Missing links never imply no downstream cost.
    latest=next((h['prior'] for h in reversed(s['history']) if h['prior']),{})
    seeds=[k for k in latest if k in rules or k in revisions or k in out['testDependencies']]
    if seeds:
        affected=descendants(current_items,seeds)
        tests=[k for k in out['testDependencies'] if k in affected or affected.intersection(out['goalKeys'])]
        out['impact']=dict(keys=seeds[:5],keyCount=len(seeds),tests=tests[:5],count=len(tests),basis='仅登记依赖与全局目标，未登记影响未知')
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
    if board!='default':out['board']=board
    save(base/'resume.json',json.dumps(out,ensure_ascii=False))
    if attention:out['attention']=attention[0]
    if req.get('detail')=='wiki':
        focus=req.get('focus')
        matches=descendants(current_items,[focus]) if focus else set(current_items)|set(references)
        out['wiki']={k:dict(anchor=current_items.get(k,{}).get('anchor'),status=verified.get(k),
                         current=current_items.get(k,{}).get('text'),evidence=list(s['evidence'].get(k,{}).get('files',{})),
                         depends=current_items.get(k,{}).get('depends',[]),pages=references.get(k,[]))
                     for k in sorted(matches) if k in current_items or k in references}
    if req.get('detail')=='plan':
        holds=flags+changed+notes+(['复核试验前提'] if stale else [])
        if route['mode']=='pause':holds.append(route['reason'])
        out['plan']=schedule(current_items,verified,holds,req.get('runtime'))
    if req.get('detail')=='tests':
        out['criteria']={k:{field:t.get(field) for field in ('text','expected','reject','probe','final')}
                         for k,t in current_items.items() if t['kind']=='test'}
    if req.get('detail')=='paths':
        out['trackedPaths']=list(s.get('sources',{}))
        out.pop('trackedPathsTruncated',None)
    if req.get('detail')=='history':
        out['decisionDiff']={}
        for i,h in reversed(list(enumerate(s['history'],1))):
            for key,item in h.get('prior',{}).items():
                if item and item.get('kind')!='test':
                    out['decisionDiff'].setdefault(key,[]).append(dict(revision=i,previous=item['text'],reason=h.get('why','')))
    if req.get('detail')=='reviews':
        out['reviews']=[dict(item,status=review_status(item,s)) for item in s.get('historyReviews',{}).values()]
    if fields or req.get('detail')=='wiki':out['wikiStats']=wiki_stats
    hits=history_hits(req.get('query'),out,s)
    if hits:out['historyHints']=hits
    return json.dumps(out,ensure_ascii=False)
if __name__=='__main__':
    try:
        req=json.load(sys.stdin)
        board=req.get('board','default')
        base=board_base(root,board)
        if req.get('detail')=='boards':
            require(not req.get('event'),'看板清单只读')
            print(json.dumps(dict(boards=list_boards(root))))
            sys.exit(0)
        if 'recallOnly' in req:
            out={}
            source=safe(base/'project.json')
            state=json.loads(source.read_text('utf-8-sig')) if source.exists() else {}
            out['historyHints']=history_hits(req['recallOnly'],out,state)
            print(json.dumps(out,ensure_ascii=False))
            sys.exit(0)
        if 'methods' in req:
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'essence-thinking/plugins/router-scan/scripts'))
            from methods import discover,ranked_tools
            matched=[]
            restricted=(root/'.essence-scope.json').exists()
            roots=[] if restricted else [root/'.dsh/skills',root/'.agents/skills']
            result=discover(req['methods'],roots,matched=matched)
            if restricted:result['local']='scope_restricted'
            if 'inventory' in req:
                terms=req['methods'].get('terms') or req['methods']['need']
                result['tools']=ranked_tools(req['inventory'],terms)
                if result['tools'] and result['status']=='gap':result['status']='inspect'
            if result.get('local')=='empty':
                result['next']='本地描述未命中。继续核对可用工具和已获准的其他来源。'
            if result.get('candidates'):
                result['next']='只读匹配项并核对适用范围。证据足够即停止搜索。'
                result['files']=[f.relative_to(root).as_posix() for f in matched]
            print(json.dumps(result,ensure_ascii=False))
            sys.exit(0)
        if not req.get('event') and not safe(base/'project.json').exists():
            out=dict(board=board,version=0,protocol='rules',rules={},blocked=True,message='未建立项目。讨论、预检或只读任务直接回答。仅有项目变更时提交 rules。')
            out['historyHints']=history_hits(req.get('query',''),out)
            print(json.dumps(out,ensure_ascii=False))
            sys.exit(0)
        with writer(base):
            print(refresh(req))
    except Exception as exc:print('ERROR '+str(exc)[:400]);sys.exit(1)
