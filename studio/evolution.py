"""The map is a local projection. A review never approves project evidence."""
import hashlib, json, re, time
from pathlib import Path
from workspaces import write

def read(p,limit=4000000):
    if p.resolve()!=p:raise ValueError('external file')
    if not p.exists():return {}
    if p.stat().st_size>limit:raise ValueError('oversize map input')
    return json.loads(p.read_text('utf-8-sig'))

def fingerprint(root):
    stamps=[]
    for name in ['.essence-canvas/evolution.json','.essence/resume.json','.essence/project.json','.essence/watch/latest-correction.json']:
        p=root/name
        try:
            if p.resolve()!=p:raise OSError()
            st=p.stat()
            stamps.append((st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino))
        except OSError:stamps.append(None)
    return '"'+hashlib.sha256(str(stamps).encode()).hexdigest()+'"'

def signals(root):
    base=root/'.essence'
    events={}
    def add(node,kind,title,reason,origin,key):
        uid=hashlib.sha256(json.dumps([node,kind,title,reason,origin,key],sort_keys=True).encode()).hexdigest()[:20]
        events[uid]=dict(node=node,kind=kind,title=title,reason=str(reason)[:450],origin=origin)
    info={}
    try:
        snap=read(base/'resume.json')
        project=read(base/'project.json',8500000)
        if project or snap:
            if not project or not snap or snap['version']!=project['revision'] or project.get('pendingChanges',{})!=snap.get('pendingChanges',{}):
                raise ValueError('stale')
            ver=snap['version']
            info=dict(version=ver,goal=' · '.join(snap['rules'][k] for k in snap['goalKeys'])[:300],
                next=str(snap.get('next') or '')[:220],blocked=snap['blocked'],
                premises=[str(v)[:140] for k,v in snap['rules'].items() if k not in snap['goalKeys']][:5])
            def report(node,kind,title,reason,key=None):
                add(node,kind,title,reason,'resume.json · v'+str(ver),key)
            if snap.get('pendingChanges'):report('state','待核对','需求与决定尚未对齐','先核实用户原话，进度变化不能代替规则修订。',sorted(snap['pendingChanges']))
            if snap.get('changed') or snap.get('review'):
                report('sync','待重验','来源或引用发生变化','、'.join((snap['changed']+snap['review'])[:6]))
            for k,v in list(snap.get('recheck',{}).items())[:16]:
                report('memory','暂停复用',k+' 的依据待重验',v)
            for k,v in list(snap['tests'].items())[:64]:
                if v=='核验失败':report('replay','反例',k+' 未通过','核对样本与验证器，单次失败不能推出整个方法失效。')
            route=snap.get('routeReview') or {}
            if route:report('judge','待复审' if route['status']!='candidate' else '候选','路线复审',route['reason'])
            candidate=(snap.get('methodFeedback') or {}).get('candidate')
            if candidate:report('gate','候选','方法 '+candidate,'同条件对照有优势，换独立样本验证。')
        c=read(base/'watch/latest-correction.json',4096)
        if c:add('choose','线索','会话里出现纠正信号','只记录了触发位置。回看前提、对象与关系，未确认前不归因。','会话事件 · '+str(c['seq']),c.get('event'))
    except (ValueError,KeyError,TypeError,AttributeError,OSError):
        info={}
        add('sync','未知','项目快照不可用','请从当前项目刷新，旧结论暂不作为依据。','项目检查',None)
    return info,events

def validate(nodes):
    if not 1<=len(nodes)<=120:raise ValueError('图谱节点数量越界')
    for key,n in nodes.items():
        if not re.fullmatch('[a-z][a-z0-9_-]{0,47}',key):raise ValueError('invalid id')
        if type(n.get('layer'))!=int or type(n.get('level'))!=int or n['layer'] not in range(5) or n['level'] not in range(3):raise ValueError('invalid layer')
        for field,size in [('title',40),('brief',80),('what',1600),('trial',1600),('stop',1600)]:
            if not isinstance(n[field],str) or not 0<len(n[field].strip())<=size:raise ValueError('请填写 '+field+'，并检查长度')
        if not isinstance(n['links'],list) or any(k==key or k not in nodes for k in n['links']):raise ValueError('关联节点不存在')

def evolution(root,args,agent=False):
    path=root/'.essence-canvas/evolution.json'
    data=read(path,8000000)
    seed=read(Path(__file__).resolve().with_name('evolution.json'))
    if not data:data=dict(revision=0,nodes=seed,notes={},reviews={},history=[])
    info,events=signals(root)
    nodes=data['nodes']
    def result():
        out=dict(data,projectState=info,events={**events,**data['notes']})
        if agent:
            out.pop('history')
            out.pop('notes')
            out['reviews']={k:v for k,v in data['reviews'].items() if k in out['events']}
        return out
    if 'operations' not in args:return result()
    if args.get('revision')!=data['revision']:raise ValueError('版本冲突，请重读全景')
    ops=args['operations']
    if not isinstance(ops,list) or not 1<=len(ops)<=100:raise ValueError('invalid batch')
    for op in ops:
        action=op['op']
        key=op.get('id','')
        reason=op.get('reason','')
        if not isinstance(reason,str) or not 0<len(reason.strip())<=450:raise ValueError('需要具体依据')
        if action=='observe':
            node=op['node']
            kind=op['kind']
            title=op['title']
            if node not in nodes or kind not in ['偏差','失效','候选','反例','待验证'] or not isinstance(title,str) or not 0<len(title.strip())<=80:raise ValueError('invalid observation')
            item=dict(node=node,kind=kind,title=title,reason=reason,origin='Agent 提议' if agent else '人工记录')
            key=hashlib.sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()[:20]
            if key in data['notes']:continue
            data['notes'][key]=item
        elif action=='review' and not agent:
            event=events.get(key) or data['notes'].get(key)
            if not event:raise ValueError('版本冲突，信号已改变')
            if op['status'] not in ['已确认','已排除','待复查']:raise ValueError('invalid review')
            data['reviews'][key]=dict(status=op['status'],reason=reason,event=event)
        elif action=='upsert':
            n=op['node']
            if not isinstance(n,dict) or set(n)!={'layer','level','title','brief','what','trial','stop','links'}:raise ValueError('invalid node')
            if agent:validate({**nodes,key:n})
            if agent:
                # Agent may compose the whole map; the human decides whether to adopt the patch.
                if not re.fullmatch('[a-z][a-z0-9_-]{0,47}',key):raise ValueError('invalid id')
                item=dict(node=key,kind='改图提案',title=n['title'],reason=reason,origin='Agent 提议',proposal=n,base=nodes.get(key))
                uid=hashlib.sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()[:20]
                if uid in data['notes']:continue
                data['notes'][uid]=item
                key=uid
            else:nodes[key]=n
        else:raise ValueError('仅人可审阅；Agent 可 observe 或 upsert')
        data['history'].append(dict(at=int(time.time()),action=action,id=key,reason=reason,by='Agent' if agent else '人'))
    validate(nodes)
    if agent:
        proposals={op['id']:op['node'] for op in ops if op['op']=='upsert'}
        validate({**nodes,**proposals})
    if len(data['notes'])>400:raise ValueError('请先导出并归档全景')
    if data==read(path,8000000):return dict(revision=data['revision']) if agent else result()
    data['revision']+=1
    data['history']=data['history'][-150:]
    if len(json.dumps(data).encode())>7500000:raise ValueError('请导出并归档全景')
    if path.exists():write(path.with_suffix('.bak'),read(path,8000000))
    write(path,data)
    return dict(revision=data['revision']) if agent else result()
