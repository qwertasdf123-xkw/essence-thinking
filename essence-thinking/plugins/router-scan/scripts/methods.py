"""On-demand discovery. Never runs candidates. Only explicit CLI consent enables proxy search."""
import argparse
from collections import deque
import http.client
import json
import os
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit, urlencode

def valid(v):
    return isinstance(v,str) and 0<len(v.strip())<=160 and v.isprintable()

def labels(v):
    if not isinstance(v,list) or len(v)>32 or not all(map(valid,v)):
        raise ValueError('expected short labels')
    return frozenset(v)

def plan(request):
    target=labels(request['need'])
    if not target:
        raise ValueError('missing outcome')
    start=labels(request.get('have',[]))
    tools={}
    rows=request.get('available',[])
    if not isinstance(rows,list) or len(rows)>64:
        raise ValueError('invalid inventory')
    for row in rows:
        name=row['id']
        if not valid(name) or name in tools:
            raise ValueError('invalid or duplicate method')
        tools[name]=(labels(row.get('requires',[])),labels(row['provides']))
    # Backward slice keeps unrelated skills out of the state search.
    relevant=set(target-start)
    while True:
        old=len(relevant)
        for req,out in tools.values():
            if relevant & out:
                relevant.update(req-start)
        if len(relevant)==old:
            break
    queue=deque([(start,[])])
    seen={start}
    best=(start,[])
    while queue and len(seen)<=512:
        have,path=queue.popleft()
        if target<=have:
            return dict(status='ready' if path else 'verify',steps=path,missing=[],verified=False)
        if len(target-have)<len(target-best[0]):
            best=have,path
        for name,(req,out) in tools.items():
            after=have|(out & relevant)
            if req<=have and after not in seen:
                seen.add(after)
                queue.append((after,path+[name]))
    return dict(status='limit' if queue else 'gap',steps=best[1],missing=sorted(target-best[0]),verified=False)

def proxy_search(query):
    # CONNECT only. No direct retry, redirects, custom endpoint, stored tokens or proxy output.
    raw=os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
    if not raw:
        return {'status':'proxy_missing'}
    conn=None
    try:
        proxy=urlsplit(raw)
        if (proxy.scheme!='http' or not proxy.hostname or proxy.username is not None
                or proxy.query or proxy.fragment or proxy.path not in ('','/')):
            return {'status':'host_required'}
        conn=http.client.HTTPSConnection(proxy.hostname,proxy.port or 80,timeout=5)
        conn.set_tunnel('api.github.com',443)
        conn.request('GET','/search/repositories?'+urlencode({'q':query,'per_page':3}),
                     headers={'Host':'api.github.com','User-Agent':'essence-skill-discovery'})
        response=conn.getresponse()
        if response.status!=200:
            return {'status':{401:'auth_required',403:'restricted',407:'proxy_auth',429:'rate_limited'}.get(response.status,'unavailable')}
        data=json.loads(response.read(262145))
        if data.get('incomplete_results') is not False or not isinstance(data.get('items'),list):
            return {'status':'incomplete'}
        ids=[x['full_name'] for x in data['items'][:3]]
        if not all(re.fullmatch(r'[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+',n) for n in ids):
            return {'status':'incomplete'}
        return {'status':'candidates' if ids else 'empty','repos':ids}
    except OSError as exc:
        return {'status':'proxy_auth' if 'Tunnel connection failed: 407' in str(exc) else 'unavailable'}
    except (http.client.HTTPException,ValueError,KeyError,AttributeError,TypeError,RecursionError):
        return {'status':'unavailable'}
    finally:
        if conn:
            conn.close()

# Controlled aliases keep local discovery explainable and offline.
INTENTS=(
    ('网页操作','操作网页','网页接口','浏览器','无障碍快照','网页控制','playwright','browser','aria snapshot','accessibility snapshot'),
    ('能力搜索','搜索工具','检索资料','web search','web_search','search repositories','搜索插件','search_plugins'),
    ('页面设计','界面','前端','网页设计','排版','布局','layout','frontend','web design','user interface'),
    ('就绪','探针','readiness','probe'),
    ('知识图谱','实体关系','关系建模','graph rag','graphrag','knowledge graph'),
    ('复审','审查','审计','audit','review'),
    ('恢复','还原','restore','recovery'),
    ('上线','部署','deploy','rollout'),
    ('文档','说明书','documentation','technical writing'),
)

def relevance(header,terms):
    name=re.search(r'(?m)^name:\s*(.+)$',header)
    desc=re.search(r'(?ms)^description:[ \t]*(.*?)(?=^\S|\Z)',header)
    title=name.group(1).casefold() if name else ''
    body=desc.group(1).casefold() if desc else ''
    score=0
    for term in terms:
        text=term.strip().casefold()
        if text in body or text==title:
            score+=8
        elif any(any(a in text for a in group) and any(a in body or a in title for a in group) for group in INTENTS):
            score+=4
        elif text in title:
            score+=2
        else:
            # Retain useful object/action overlap in unfamiliar domains.
            tokens=set(re.findall(r'(?=([\u4e00-\u9fff]{2}))',text))
            tokens.update(re.findall(r'[a-z0-9]{3,}',text))
            overlap=sum(1 for word in tokens if word and word in body)
            if overlap>=2:score+=min(overlap,3)
    return score

def ranked_tools(tools,terms):
    scores=[]
    for tool in tools:
        name=tool['name']
        header='name: '+name+'\ndescription: '+tool['description']
        score=relevance(header,terms)
        if score:scores.append((-score,name))
    return [name for _,name in sorted(scores)[:5]]

def local(roots,terms,matched=None):
    hits=[]
    def ranked():
        ordered=sorted(hits,key=lambda row:(-row[0],row[1],str(row[2])))
        chosen={}
        for _,name,file in ordered:
            chosen.setdefault(name,file)
            if len(chosen)==3:break
        if matched is not None:matched.extend(chosen.values())
        return list(chosen),partial or count>128

    count=0
    partial=False
    for root in roots:
        try:
            base=Path(root).absolute()
            if base.resolve(strict=True)!=base:
                partial=True
                continue
            for sub in base.iterdir():
                count+=1
                if count>128:
                    return ranked()
                f=sub/'SKILL.md'
                if f.resolve()!=f:
                    partial=True
                    continue
                if not f.is_file():
                    continue
                with f.open('rb') as stream:
                    head=stream.read(8192).decode('utf-8-sig','replace').replace('\r\n','\n')
                parts=head.split('\n---',1)
                if not head.startswith('---\n') or len(parts)!=2:
                    partial=True
                    continue
                score=relevance(parts[0],terms)
                if score>0 and valid(sub.name):
                    hits.append((score,sub.name,f))
        except (OSError,RuntimeError):
            partial=True
    return ranked()

def discover(request,roots=(),public_query=None,matched=None):
    result=plan(request)
    if result['status']!='gap':
        return result
    terms=labels(request.get('terms',result['missing']))
    if not terms:
        raise ValueError('missing search terms')
    hints={'git':bool(shutil.which('git')),'gh':bool(shutil.which('gh')),
           'proxyConfigured':bool(os.getenv('HTTPS_PROXY') or os.getenv('https_proxy'))}
    result.update(hints=hints,local='not_checked',github={'status':'not_checked'})
    if roots:
        hits,partial=local(roots,terms,matched)
        result.update(local='candidates' if hits else 'partial' if partial else 'empty',candidates=hits)
        if hits:
            result['status']='inspect'
            return result
    if public_query is not None:
        if not valid(public_query):
            raise ValueError('supply an approved public query')
        result['github']=proxy_search(public_query)
        if result['github']['status']=='candidates':
            result['status']='inspect'
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--request',type=Path,required=True)
    ap.add_argument('--roots',type=Path,nargs='+',default=[])
    ap.add_argument('--github-via-proxy',metavar='APPROVED_PUBLIC_QUERY')
    a=ap.parse_args()
    try:
        obj=json.loads(a.request.read_text('utf-8-sig'))
        print(json.dumps(discover(obj,a.roots,a.github_via_proxy),ensure_ascii=False))
    except (OSError,TypeError,ValueError,KeyError,AttributeError,RecursionError):
        ap.error('invalid local request or inventory')
if __name__=='__main__':
    main()
