"""Keep old code out of skill discovery. No project data or executable hooks."""
import argparse, hashlib, os, re, tempfile, zipfile
from pathlib import Path

GENERATED=re.compile(r'(?:previous-[0-9a-f]{32}|before-essence-\d{8}-\d{6}-\d{6})')

def inventory(tree):
    if tree.resolve()!=tree or not tree.is_dir():raise ValueError('需要普通目录')
    files={}
    def fail(error):raise error
    for base,dirs,names in os.walk(tree,onerror=fail):
        for name in dirs+names:
            p=Path(base)/name
            if name in ('.essence','.essence-canvas','.git') or p.is_symlink() or p.resolve()!=p:
                raise ValueError('有链接或嵌入数据，保留目录 '+str(tree))
            if name in names:
                if not p.is_file():raise ValueError('仅支持普通文件')
                files[p.relative_to(tree).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    return files

def store_old(root,tree,apply=False):
    if tree.parent not in (root/'.dsh',root/'.agents') or not GENERATED.fullmatch(tree.name):
        raise ValueError('非安装器备份目录')
    files=inventory(tree)
    if not {'SKILL.md','VERSION'}<=files.keys() or 'name: essence-thinking' not in (tree/'SKILL.md').read_text('utf-8-sig')[:512]:
        raise ValueError('无法识别旧 Skill，保留原件')
    token=hashlib.sha256(repr(sorted(files.items())).encode()).hexdigest()
    dest=root/'.essence'/'archives'/'skills'/(token+'.zip')
    if dest.resolve()!=dest:raise ValueError('非法备份路径')
    print('归档' if apply else '预览',tree,'→',dest)
    if not apply:return
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists():
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
            with zipfile.ZipFile(f,'w',zipfile.ZIP_DEFLATED) as z:
                for name in files:z.write(tree/name,name)
        os.replace(f.name,dest)
    with zipfile.ZipFile(dest) as z:
        if len(z.namelist())!=len(files) or any(hashlib.sha256(z.read(k)).hexdigest()!=v for k,v in files.items()):
            raise ValueError('归档校验失败，保留目录')
    if inventory(tree)!=files:raise ValueError('原目录发生变更，已保留')
    # Delete only the enumerated, verified files. New files stop directory removal.
    for name in files:(tree/name).unlink()
    for base,_,_ in os.walk(tree,topdown=False):Path(base).rmdir()

def collect(root,apply=False):
    for host in (root/'.dsh',root/'.agents'):
        if not host.is_dir() or host.resolve()!=host:continue
        for p in sorted(host.iterdir()):
            if GENERATED.fullmatch(p.name):
                try:store_old(root,p,apply)
                except (ValueError,OSError,KeyError,zipfile.BadZipFile) as e:print('未收纳',p,e)

def finish(root,backup):
    try:store_old(root,backup,True)
    except (ValueError,OSError,KeyError,zipfile.BadZipFile) as e:print('请核对备份',backup,e)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',required=True,type=Path)
    ap.add_argument('--apply',action='store_true')
    args=ap.parse_args()
    collect(args.root.resolve(strict=True),args.apply)
