"""Native Excalidraw labels, append-only placement, and opt-in selection layout."""
import math,secrets,unicodedata
SHAPES=('rectangle','diamond','ellipse')
def touch(e):
    e.update(version=e.get('version',0)+1,versionNonce=secrets.randbits(30))
    e.setdefault('seed',secrets.randbits(30))
    return e

def box(e):
    x,y,w,h=e['x'],e['y'],e['width'],e['height']
    a=e.get('angle',0)
    c,s=abs(math.cos(a)),abs(math.sin(a))
    dx,dy=(c*w+s*h)/2,(c*h+s*w)/2
    return x+w/2-dx,y+h/2-dy,x+w/2+dx,y+h/2+dy

def place(e,items):
    others=[box(v) for v in items.values() if v is not e and v.get('containerId')!=e['id'] and not v.get('isDeleted')]
    x,y,r,b=box(e)
    for l,t,right,bottom in sorted(others,key=lambda b:b[1]):
        if l<r and x<right and t<b and y<bottom:
            dy=bottom+48-y
            e['y']+=dy;y+=dy;b+=dy

def attach(e,child):
    refs=e.get('boundElements') or []
    if not any(b['id']==child['id'] for b in refs):
        e['boundElements']=[*refs,dict(type=child['type'],id=child['id'])]
        touch(e)

def text(e,value,size):
    if not isinstance(value,str) or not 6<=size<=240:raise ValueError('需要文字及 6 到 240 的字号')
    lines=value.split('\n')
    w=max(sum(1 if unicodedata.east_asian_width(c) in 'WFA' else .75 for c in line) for line in lines)
    e.update(type='text',text=value,originalText=value,fontFamily=2,fontSize=size,lineHeight=1.25,
             autoResize=True,width=max(size,math.ceil(w*size)),height=len(lines)*size*1.25,
             textAlign='left',verticalAlign='top',backgroundColor='transparent')

def fit_label(parent,label):
    if parent['type'] in SHAPES:
        factor={'rectangle':1,'ellipse':1.45,'diamond':2}[parent['type']]
        parent['width']=max(parent['width'],(label['width']+24)*factor)
        parent['height']=max(parent['height'],(label['height']+20)*factor)
    label.update(x=parent['x']+(parent['width']-label['width'])/2,y=parent['y']+(parent['height']-label['height'])/2,
                 containerId=parent['id'],textAlign='center',verticalAlign='middle')
    touch(label)

def endpoints(arrow):
    return [(arrow.get(k+'Binding') or {}).get('elementId') for k in ('start','end')]

def connect(e,a,b):
    if a is b or a['type'] not in SHAPES or b['type'] not in SHAPES:raise ValueError('连线需两个不同的已有形状')
    x,y=a['x']+a['width']/2,a['y']+a['height']/2
    u,v=b['x']+b['width']/2,b['y']+b['height']/2
    if abs(u-x)>abs(v-y):
        sign=1 if u>=x else -1
        x+=sign*(a['width']/2+4);u-=sign*(b['width']/2+4)
    else:
        sign=1 if v>=y else -1
        y+=sign*(a['height']/2+4);v-=sign*(b['height']/2+4)
    e.update(x=x,y=y,width=abs(u-x),height=abs(v-y),angle=0,points=[[0,0],[u-x,v-y]],
             startBinding=dict(elementId=a['id'],focus=0,gap=4),endBinding=dict(elementId=b['id'],focus=0,gap=4),
             elbowed=False,startArrowhead=None,endArrowhead='arrow',backgroundColor='transparent')
    attach(a,e);attach(b,e);touch(e)

def remove(items,key):
    e=items.pop(key)
    for v in list(items.values()):
        if v.get('containerId')==key:
            items.pop(v['id']);continue
        for k in ('startBinding','endBinding'):
            if (v.get(k) or {}).get('elementId')==key:v[k]=None;touch(v)
        refs=v.get('boundElements') or []
        if any(b['id']==key for b in refs):
            v['boundElements']=[b for b in refs if b['id']!=key];touch(v)

def patch(items,ops):
    for op in ops:
        if op['op']=='arrange':
            arrange(list(items.values()),op['ids'])
            continue
        key=op['id']
        if op['op']=='remove':
            if key not in items:raise ValueError('missing id')
            remove(items,key);continue
        if op['op']!='upsert':raise ValueError('unknown operation')
        new=key not in items
        e=items.setdefault(key,dict(id=key,x=0,y=0,width=170,height=64,type='rectangle',backgroundColor='#d3f9d8',fillStyle='solid',strokeColor='#1e4639',roughness=1))
        if not new and op.get('type',e['type'])!=e['type']:raise ValueError('更改类型请另建 ID')
        for k in ('type','x','y','width','height','strokeColor','backgroundColor','points','fontSize'):
            if k in op:e[k]=op[k]
        t=e['type']
        if t not in (*SHAPES,'text','line','arrow'):raise ValueError('shape')
        if t=='text':
            if 'text' in op or 'fontSize' in op or new:
                text(e,op.get('text',e.get('text')),e.get('fontSize',18))
                parent=items.get(e.get('containerId'))
                if parent:fit_label(parent,e);touch(parent)
        elif t in SHAPES:
            label=next((v for v in items.values() if v.get('containerId')==key and v['type']=='text'),None)
            if 'text' in op or 'label' in op:
                if label is None:
                    lid=secrets.token_hex(12)
                    label=items[lid]=dict(id=lid,strokeColor=e['strokeColor'])
                text(label,op.get('text',op.get('label')),op.get('fontSize',label.get('fontSize',18)))
                attach(e,label)
            if label:fit_label(e,label)
            if not new:
                for edge in items.values():
                    if edge.get('type')!='arrow' or key not in endpoints(edge):continue
                    a,b=endpoints(edge)
                    if a in items and b in items and not edge.get('elbowed') and len(edge.get('points',[]))==2 and not edge.get('startArrowhead') and edge.get('endArrowhead')=='arrow':
                        connect(edge,items[a],items[b])
        else:
            if 'from' in op or 'to' in op:
                if t!='arrow':raise ValueError('from/to 仅适用于 arrow')
                if not new and endpoints(e)!=[op['from'],op['to']]:raise ValueError('重新连接请另建箭头')
                connect(e,items[op['from']],items[op['to']])
            else:
                e.setdefault('points',[[0,0],[e['width'],e['height']]])
            if 'text' in op:raise ValueError('连线文字请另建 text 图元')
        if new and t in (*SHAPES,'text') and not op.get('allowOverlap'):
            place(e,items)
            if t in SHAPES and label:fit_label(e,label)
        touch(e)
    return list(items.values())

def arrange(elements,selected):
    """Reflow selected nodes below existing content. Only explicitly bound lines follow."""
    by={e['id']:e for e in elements}
    if not isinstance(selected,list) or any(k not in by for k in selected):raise ValueError('请重新选择有效节点')
    keys=set(selected)
    if any(by[k]['type'] not in (*SHAPES,'text','arrow') for k in keys):raise ValueError('请只选择基础节点、文字和绑定箭头')
    if any(by[k].get('containerId') and by[k]['containerId'] not in keys for k in keys):raise ValueError('请同时选择文字的容器')
    nodes=[e for e in elements if e['id'] in keys and (e['type'] in SHAPES or (e['type']=='text' and not e.get('containerId')))]
    if not 2<=len(nodes)<=200:raise ValueError('请框选 2 至 200 个节点')
    keys={e['id'] for e in nodes}
    edges=[e for e in elements if e['type']=='arrow' and any(k in keys for k in endpoints(e))]
    if any(e['type'] in ('arrow','line') and e['id'] in selected and e not in edges for e in elements):
        raise ValueError('选区含未绑定的线，请先绑定端点或只选择节点')
    if any(not set(endpoints(e))<=keys for e in edges):raise ValueError('请同时选中连线两端的节点')
    group=keys|{e['id'] for e in edges}
    labels=[e for e in elements if e.get('containerId') in group]
    if any(e.get('locked') or e.get('frameId') or e.get('angle') for e in nodes+labels+edges):
        raise ValueError('选区包含锁定、旋转或画框内容，请先单独处理')
    if any(e.get('elbowed') or e.get('startArrowhead') or e.get('endArrowhead')!='arrow' for e in edges):
        raise ValueError('暂不整理折线、双向箭头或特殊端点')
    for label in labels:
        parent=by[label['containerId']]
        if parent['type'] in SHAPES:fit_label(parent,label)
    deps={k:set() for k in keys}
    for edge in edges:
        a,b=endpoints(edge);deps[b].add(a)
    remaining=set(keys);order=[v['id'] for v in nodes]
    group.update(e['id'] for e in labels)
    left=min(n['x'] for n in nodes)
    top=max([min(n['y'] for n in nodes)]+[box(e)[3]+80 for e in elements if e['id'] not in group])
    while remaining:
        level=[k for k in order if k in remaining and not deps[k]&remaining] or [next(k for k in order if k in remaining)]
        for start in range(0,len(level),4):
            row=[by[k] for k in level[start:start+4]]
            x=left
            for n in row:
                n.update(x=x,y=top);touch(n);x+=n['width']+96
            top+=max(n['height'] for n in row)+120
        remaining.difference_update(level)
    for edge in edges:
        a,b=endpoints(edge);connect(edge,by[a],by[b])
    for label in labels:
        parent=by[label['containerId']]
        if parent['type']=='arrow':
            dx,dy=parent['points'][-1]
            label.update(x=parent['x']+(dx-label['width'])/2,y=parent['y']+(dy-label['height'])/2)
            touch(label)
        else:fit_label(parent,label)
    return elements

def diagram(items,op):
    """Compose a bounded drawing with stable IDs. Keep unrelated artwork intact."""
    nodes,edges=op['nodes'],op.get('edges',[])
    if not isinstance(nodes,list) or not nodes or not isinstance(edges,list) or len(nodes)+len(edges)>100:
        raise ValueError('每图最多 100 个节点和连线')
    ids=[n['id'] for n in nodes]
    if len(set(ids))!=len(ids):raise ValueError('节点 ID 重复')
    ops=[]
    for n in nodes:
        if not n.get('text') or n.get('type','rectangle') not in SHAPES:raise ValueError('请提供节点文字与形状')
        ops.append(dict(op='upsert',id=n['id'],type=n.get('type','rectangle'),text=n['text']))
    for edge in edges:
        a,b=edge['from'],edge['to']
        if a not in ids or b not in ids:raise ValueError('箭头两端都要在图内')
        key=edge.get('id','edge-'+a+'-'+b)
        ops.append({'op':'upsert','type':'arrow','from':a,'to':b,'id':key})
    if len({v['id'] for v in ops})!=len(ops):raise ValueError('请指定不同的连线 ID')
    if len(ids)>1:ops.append(dict(op='arrange',ids=ids))
    return ops
