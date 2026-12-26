"""Explicit local workspaces. Binding files stay outside the published package."""
from pathlib import Path
import argparse, hashlib, json, os, secrets, socket, sys, tempfile
from contextlib import contextmanager

def identity(path):
    return hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:20]

def entries(cfg):
    rows={}
    for value in [cfg['root'],*cfg.get('workspaces',[])]:
        p=Path(value)
        if not p.is_absolute() or '..' in p.parts:raise ValueError('absolute registered roots required')
        key=identity(p)
        if key in rows:raise ValueError('duplicate binding')
        rows[key]=p
    return rows

def choose(cfg,key=None,cwd=None):
    rows=entries(cfg)
    if cwd is not None:
        if not Path(cwd).is_absolute() or '..' in Path(cwd).parts:raise ValueError('unknown workspace')
        key=identity(Path(cwd))
    if key is None and len(rows)==1:key=next(iter(rows))
    p=rows.get(key)
    if not p or not p.is_dir() or p.resolve()!=p:raise ValueError('未绑定的工作区，先登记准确的项目根')
    return key,p

def load(path):
    return json.loads(path.read_text('utf-8-sig'))

def binding(path):
    cfg=load(path)
    if 'registry' in cfg:
        reg=load(Path(cfg['registry']))
        if any(reg[k]!=cfg[k] for k in ('token','port','root')):raise ValueError('binding mismatch')
        cfg.update(workspaces=reg.get('workspaces',[]))
    return cfg

@contextmanager
def lock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    f=path.with_suffix(path.suffix+'.lock')
    if f.resolve()!=f:raise ValueError('invalid workspace lock')
    with f.open('a+b') as stream:
        if os.name=='nt':
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(stream,fcntl.LOCK_EX)
        yield

def write(path,data):
    if path.resolve()!=path:raise ValueError('invalid link')
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(json.dumps(data,ensure_ascii=False,indent=2).encode())
    os.replace(tmp.name,path)

def register(file,root):
    root=root.resolve(strict=True)
    if not root.is_dir():raise ValueError('project directory required')
    with lock(file):
        if not file.exists():
            with socket.socket() as s:
                s.bind(('127.0.0.1',0))
                cfg=dict(root=str(root),port=s.getsockname()[1],token=secrets.token_urlsafe(24),python=sys.executable)
        else:
            cfg=load(file)
            if 'registry' in cfg:raise ValueError('register on the original binding.json')
            if identity(root) in entries(cfg):return cfg
            if not file.with_suffix('.before-multi.json').exists():
                with file.with_suffix('.before-multi.json').open('xb') as f:f.write(file.read_bytes())
            cfg.setdefault('workspaces',[]).append(str(root))
        write(file,cfg)
        return cfg

def migrate(root,source,apply=False):
    # Never run a shim. Accept only a single explicit drawing, including a JSON envelope.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from server import perform
    source=source.resolve(strict=True)
    if source.stat().st_size>32000000:raise ValueError('请分拆大文件')
    data=load(source)
    if not isinstance(data,dict):raise ValueError('需要一张 JSON 图稿')
    data=data.get('scene',data)
    if not isinstance(data,dict) or not isinstance(data.get('elements'),list) or not isinstance(data.get('files',{}),dict):
        raise ValueError('提供 canvas.json 或 .excalidraw，不能导入脚本或整库')
    rev=data.get('revision',0)
    if type(rev)!=int or rev<0:raise ValueError('invalid revision')
    if any(not isinstance(e,dict) or e.get('type') not in ('text','rectangle','ellipse','diamond','arrow','line','freedraw','image','frame','magicframe') for e in data['elements']):
        raise ValueError('unknown shape')
    for e in data['elements']:
        if e.get('type')=='image' and e.get('fileId') not in data.get('files',{}):raise ValueError('missing image')
    dest=root/'.essence-canvas'/'canvas.json'
    if dest.resolve()!=dest:raise ValueError('unexpected destination')
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp).resolve()
        perform(t,'save',dict(revision=0,elements=data['elements'],files=data.get('files',{})))
        checked=perform(t,'read',{})
    checked['revision']=max(1,rev)
    if dest.exists():
        prev=load(dest)
        if all(prev.get(k)==checked[k] for k in ['elements','files']):return '图稿已一致，未写入'
        raise ValueError('目标图稿已存在且不同，已停止。请选择新的空目录，保留两版。')
    if apply:
        from server import locked
        with locked(dest.parent):
            if dest.exists():raise ValueError('目标图稿已变化')
            write(dest,checked)
    return ('已导入' if apply else '预览')+f" {len(checked['elements'])} 个元素，原件保留"

def install_skill(src,root,folder):
    import shutil,uuid
    source=src/'essence-thinking'
    if not (source/'SKILL.md').is_file():raise ValueError('请解压完整 essence-suite.zip')
    dest=root/folder/'skills/essence-thinking'
    if dest.resolve()!=dest or (dest/'.essence').exists():raise ValueError('项目有链接或内嵌知识，保留原件')
    dest.parent.mkdir(parents=True,exist_ok=True)
    stamp=uuid.uuid4().hex
    stage=root/folder/('stage-'+stamp)
    backup=root/folder/('previous-'+stamp)
    def content(d):
        return {x.relative_to(d):x.read_bytes() for x in d.rglob('*') if x.is_file() and '__pycache__' not in x.parts and x.resolve()==x}
    shutil.copytree(source,stage,ignore=shutil.ignore_patterns('__pycache__','.git','.essence','*.pyc','node_modules','tests'))
    if dest.exists() and content(dest)==content(stage):
        shutil.rmtree(stage)
        print('项目 Skill 已是当前版本')
        return
    if dest.exists():dest.rename(backup)
    try:stage.rename(dest)
    except Exception:
        if backup.exists():backup.rename(dest)
        raise
    print('项目 Skill 已就绪',dest)
    if backup.exists():
        sys.path.insert(0,str(src))
        from skill_store import finish
        finish(root,backup)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,required=True)
    ap.add_argument('--binding',type=Path)
    ap.add_argument('--shim',type=Path,help='single exported canvas.json / .excalidraw')
    ap.add_argument('--apply',action='store_true')
    a=ap.parse_args()
    try:
        r=a.root.resolve(strict=True)
        if not r.is_dir():ap.error('请指定项目目录')
        if a.shim:print(migrate(r,a.shim,a.apply))
        if a.binding and a.apply:register(a.binding.absolute(),r)
        print('项目',r,identity(r),'执行' if a.apply else '预览')
    except (ValueError,KeyError,OSError,TypeError) as e:ap.error(str(e))
