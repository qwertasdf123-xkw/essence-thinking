"""A read-only loopback view of published Essence project snapshots."""
import argparse,json,secrets,threading,webbrowser,sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

HERE=Path(__file__).resolve().parent
STORE=HERE/'essence-thinking/plugins/task-strategy/scripts'
sys.path.insert(0,str(STORE))
try:
    from board_store import board_base, list_boards
finally:
    sys.path.pop(0)

def read(base,name,optional=False):
    p=base/name
    if p.resolve()!=p:
        raise ValueError('not a local snapshot')
    if optional and not p.exists():return {}
    with p.open('rb') as f:
        buf=f.read(8388609)
    if len(buf)>8388608:raise ValueError('snapshot too large')
    data=json.loads(buf.decode('utf-8-sig'))
    if not isinstance(data,dict):raise ValueError('invalid snapshot')
    return data

def text(x,n=400):
    return x[:n] if isinstance(x,str) else ''

def snapshot(root,board='default'):
    base=board_base(root,board)
    s=read(base,'project.json')
    policy=root/'.essence-scope.json'
    if s.get('scopeStamp') or policy.exists():
        import hashlib
        if policy.resolve()!=policy or hashlib.sha256(policy.read_bytes()).hexdigest()!=s.get('scopeStamp'):
            raise ValueError('scope mismatch')
    rev=s['revision']
    view=read(base,'kanban-view.json')
    resume=read(base,'resume.json',True)
    if type(rev)!=int or view.get('revision')!=rev:
        raise ValueError('incomplete view')
    if resume.get('version')!=rev:resume={}
    cards=view['cards']
    ready=bool(cards) and all(x.get('status')=='done' for x in cards)
    route=resume.get('route',{})
    blocked=not ready or bool(resume.get('blocked')) or (view.get('evaluated') and not resume)
    mode=route.get('mode','work' if blocked else 'stop')
    if blocked and mode=='stop':mode='reopen'
    goals=[text(v['text']) for v in s['context_items'].values() if v.get('kind')=='goal' and not v.get('retired')]
    insight=resume.get('routeReview') if resume else view.get('routeReview')
    if not resume and insight and insight.get('status')!='candidate':mode='pause' if insight['status']=='pause' else 'reopen'
    if insight and insight.get('status')=='candidate' and blocked:insight=None
    rows=[]
    for card in cards[:12]:
        ev=s['evidence'].get(card['key'],{})
        c=ev.get('contrast') or {}
        rows.append(dict(title=text(card['title']),expected=text(card.get('rationale')),status=text(card.get('description')),
                         observed=text(ev.get('observed')),limit=text(ev.get('boundary')),passed=card.get('status')=='done',
                         contrast={k:c[k] for k in ['change','measure','expect','before','after'] if k in c}))
    history=[dict(rev=i+1,why=text(h.get('why'),160),changes=[text(x,160) for x in h.get('changes',[])[:3]])
             for i,h in list(enumerate(s['history']))[-8:]][::-1]
    return dict(board=board,project=root.name,rev=rev,goal=' / '.join(goals),mode=mode,blocked=bool(blocked),
                reason=text(route.get('reason') or (insight or {}).get('reason') or (cards[0]['description'] if cards else '待核验')),
                active=list(route.get('active',{})),next=text(s.get('checkpoint')),practice=text(route.get('practice')),
                tests=rows,history=history,insight={k:text(v) for k,v in (insight or {}).items() if k in ('status','reason','lesson','boundary','recall')},
                published=datetime.fromtimestamp((base/('resume.json' if resume else 'kanban-view.json')).stat().st_mtime).strftime('%m-%d %H:%M:%S'))

def board_snapshot(root,board,load=snapshot):
    names=list_boards(root)
    if not board:
        board='default' if 'default' in names or not names else names[0]
    if board not in names:
        return dict(boards=names,board='',error='等待看板发布，或选择已有看板。')
    try:
        return dict(load(root,board),boards=names)
    except (ValueError,OSError,KeyError,AttributeError,TypeError,RecursionError):
        return dict(boards=names,board=board,error='快照未就绪。请检查当前版本与文件格式。')


def serve(root,port=0):
    token='/'+secrets.token_urlsafe(24)+'/'
    html=(HERE/'sidebar.html').read_bytes()
    cached={}
    guard=threading.Lock()
    def current(root,board):
        folder=board_base(root,board)
        def stamp():
            result=[]
            for name in ('project.json','resume.json','kanban-view.json'):
                f=folder/name
                if f.resolve()!=f:raise ValueError('nonlocal file')
                try:st=f.stat()
                except FileNotFoundError:result.append(None)
                else:result.append((st.st_ino,st.st_mtime_ns,st.st_size))
            return (board,*result)
        with guard:
            key=stamp()
            if key!=cached.get('key'):
                data=snapshot(root,board)
                if stamp()!=key:raise ValueError('retry changing snapshot')
                cached.update(key=key,data=data)
            return cached['data']
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.headers.get('Host')!=self.server.authority or (self.path not in (token,token+'state') and not self.path.startswith(token+'state?board=')):
                self.send_error(404)
                return
            page=self.path==token
            data=html
            if not page:
                try:state=board_snapshot(root,self.path.partition('?board=')[2],current)
                except FileNotFoundError:state={'error':'等待项目发布。首次提交项目状态后自动显示。'}
                except (ValueError,OSError,KeyError,AttributeError,TypeError,RecursionError):
                    state={'error':'快照未就绪。请检查当前版本与文件格式。'}
                data=json.dumps(state,ensure_ascii=True,allow_nan=False).encode()
            self.send_response(200)
            self.send_header('Content-Type',('text/html' if page else 'application/json')+'; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'")
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.authority='127.0.0.1:'+str(server.server_port)
    server.url='http://'+server.authority+token
    return server

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workspace',type=Path,default=Path.cwd())
    ap.add_argument('--port',type=int,default=0)
    ap.add_argument('--open',action='store_true')
    ap.add_argument('--choose',action='store_true')
    a=ap.parse_args()
    if a.choose:
        import tkinter as tk
        from tkinter import filedialog
        tkroot=tk.Tk()
        tkroot.withdraw()
        selected=filedialog.askdirectory(title='选择项目根目录（包含 .essence 的目录）',mustexist=True)
        tkroot.destroy()
        if not selected:raise SystemExit
        a.workspace=Path(selected)
    if not a.workspace.is_dir():ap.error('workspace must exist')
    with serve(a.workspace.resolve(),a.port) as app:
        print(app.url,flush=True)
        if a.open:webbrowser.open(app.url)
        try:app.serve_forever()
        except KeyboardInterrupt:pass
