"""Opt-in, immutable import of explicitly selected sibling files."""
from pathlib import Path
import hashlib,json,argparse,re,os

def digest(raw):return hashlib.sha256(raw).hexdigest()

def selected(folder,key):
    p=folder/key
    if not key or Path(key).is_absolute() or any(x in key for x in ('\\',':')) or any(x.startswith('.') or not x for x in key.split('/')) or p.resolve()!=p or not p.is_file():
        raise ValueError('需要共享目录内的普通相对文件，禁止链接、隐藏项与父路径')
    return p.read_bytes()

def check(root):
    base=root/'.essence-imports'
    if not base.exists():return []
    if base.resolve()!=base:raise ValueError('invalid import directory')
    rows=[]
    for entry in sorted(base.iterdir()):
        record=entry/'manifest.json'
        if entry.resolve()!=entry or record.resolve()!=record or not record.is_file():raise ValueError('invalid snapshot')
        manifest=json.loads(record.read_text('utf8'))
        for key,h in manifest['files'].items():
            target=entry/'files'/key
            status='固定副本'
            try:
                if digest(selected(entry/'files',key))!=h:status='副本损坏'
                elif digest(selected(Path(manifest['source']),key))!=h:status='共享源变化，需复核'
            except (OSError,ValueError):status='无法核验'
            rows.append(dict(file=target.relative_to(root).as_posix(),status=status,sha256=h))
    return rows

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--source',type=Path)
    group.add_argument('--wiki',type=Path,help='授权的本地文档目录，仅复制明确列出的 Markdown 或纯文本')
    p.add_argument('--take',action='append',default=[])
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    root=a.root.resolve(strict=True)
    if not root.is_dir():p.error('project directory missing')
    if a.source or a.wiki:
        folder=(a.source or a.wiki).resolve(strict=True)
        if a.wiki and (not a.take or any(Path(k).suffix.lower() not in ('.md','.txt') for k in a.take)):p.error('请用 --take 逐项指定 Wiki 文档')
        if not a.take or (a.source and folder.parent!=root.parent) or folder==root:p.error('指定同级共享目录与至少一个 --take 相对路径')
        data={k:selected(folder,k) for k in sorted(set(a.take))}
        manifest=dict(source=str(folder),files={k:digest(v) for k,v in data.items()})
        raw=json.dumps(manifest,ensure_ascii=False,sort_keys=True).encode()
        base=root/'.essence-imports'/digest(raw)[:16]
        if base.resolve()!=base:p.error('unsafe import path')
        print('仅导入以下文件，不执行脚本')
        for k in data:print((base/'files'/k).relative_to(root).as_posix())
        if a.apply and not base.exists():
            base.mkdir(parents=True)
            for k,body in data.items():
                to=base/'files'/k
                to.parent.mkdir(parents=True,exist_ok=True)
                with to.open('xb') as f:f.write(body)
            (base/'manifest.json').write_bytes(raw)
    print(json.dumps(check(root),ensure_ascii=False,indent=2))
