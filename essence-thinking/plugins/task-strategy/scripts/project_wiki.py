"""Current project references. Cases, snapshots and experience stay outside this index."""
import hashlib
import json
import os
import re
from pathlib import Path

SLOT=re.compile(r'<!-- essence:([\w.-]+):([a-f0-9]{16}) -->(.*?)<!-- /essence -->',re.S)
REF=re.compile(r'<!-- essence-ref:([\w.-]+)@([^\s>]+) -->')
ARCHIVES={'cases','snapshots','archive','history','logs','regressions','inbox','patterns'}
GENERATED={'rules.md','now.md','moc-project.md','changes.md','decision-diff.md','pilot.md','moc-evolution.md','essence-references.md'}

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]

def slot(key,text):
    text=text.replace('<!--','&lt;!--')
    return f'<!-- essence:{key}:{digest(text)} -->'+text+'<!-- /essence -->'

def stamp(path):
    info=path.stat()
    return [info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns]

def descendants(items,keys):
    children={}
    for key,item in items.items():
        for parent in item.get('depends',[]):
            children.setdefault(parent,[]).append(key)
    affected=set(keys)
    if any(items.get(key,{}).get('kind')=='goal' for key in keys):
        affected.update(k for k,t in items.items() if t['kind']=='test')
    stack=list(affected)
    while stack:
        for child in children.get(stack.pop(),[]):
            if child not in affected:
                affected.add(child)
                stack.append(child)
    return affected

def signature(text):
    # A compact negative filter. Collisions only cause extra reads.
    bits=0
    for char in set(text):
        bits |= 1 << (ord(char)%2048)
    return bits

def reconcile(root,state,items,save,force=False,*,base=None):
    base=base or root/'.essence'
    wiki=base/'wiki'
    moc=wiki/'moc'
    cache=base/'wiki-index.json'
    if any(p.resolve()!=p for p in [base,wiki,moc,cache,moc/'rules.md',moc/'essence-references.md']):
        raise ValueError('Wiki 路径越界')
    try:
        old=json.loads(cache.read_text('utf8'))
        if old.get('schema')!=1 or not isinstance(old.get('pages'),dict):old={}
        if not isinstance(old.get('anchors'),dict):old={}
    except (OSError,ValueError,AttributeError):
        old={}
    anchors={k:[t['anchor'],digest(t['text'])] for k,t in items.items()}
    previous=old.get('anchors',{})
    changed={k for k in set(anchors)|set(previous) if anchors.get(k)!=previous.get(k)}
    affected=descendants(items,changed)
    rules={k:t['text'] for k,t in items.items() if t['kind']!='test'}
    header='# 生效决定\n\n'
    page=header+'\n\n'.join(slot(k,v) for k,v in rules.items())
    old_page=(moc/'rules.md').read_text('utf8') if (moc/'rules.md').is_file() else None
    if old_page:
        parts=SLOT.findall(old_page)
        if not parts or old_page!=header+'\n\n'.join(slot(k,t) for k,_,t in parts):
            old_page=None
    obsolete={}
    loaded=False
    # When no decision changed, defer historical work until a new or edited page appears.
    def load_old():
        nonlocal loaded
        if loaded:return
        loaded=True
        for event in state['history']:
            for k,row in event['prior'].items():
                if row and row.get('text') and row['text']!=items.get(k,{}).get('text'):
                    obsolete.setdefault(k,set()).add(row['text'])
    if changed:load_old()
    probes=[signature(v) for k in changed for v in obsolete.get(k,())]
    pages={}
    warnings=[]
    reads=0
    reused=0
    def inaccessible(exc):
        warnings.append('目录不可读，需复核 '+str(Path(exc.filename).relative_to(root)))
    for folder,dirs,files in os.walk(wiki,onerror=inaccessible):
        parent=Path(folder)
        dirs[:]=sorted(d for d in dirs if d not in ARCHIVES and (parent/d).resolve()==parent/d)
        for name in sorted(files):
            if not name.endswith('.md') or parent==moc and name in GENERATED:continue
            p=parent/name
            rel=p.relative_to(root).as_posix()
            if p.resolve()!=p or p.stat().st_size>524288:
                warnings.append(rel+' 跳过，需人工核对')
                continue
            before=stamp(p)
            cached=old.get('pages',{}).get(rel)
            if not force and isinstance(cached,dict) and cached.get('stamp')==before:
                try:
                    bits=int(cached['bits'],16)
                    if not (affected.intersection(cached['refs']) or cached['mirror'] and changed
                            or any(bits & mask == mask for mask in probes)):
                        warnings.extend(cached['notes'])
                        reused+=1
                        pages[rel]=cached
                        continue
                except (ValueError,KeyError,TypeError):
                    pass
            try:
                raw=p.read_bytes().decode('utf8')
                reads+=1
            except (OSError,UnicodeError):
                warnings.append(rel+' 无法读取或非 UTF-8，待复核')
                continue
            notes=[]
            def replace(match):
                key,checksum,body=match.groups()
                if key not in rules or digest(body)!=checksum:
                    notes.append(rel+' '+key+' 人工修改或失效')
                    return match[0]
                return slot(key,rules[key])
            updated=page if raw==old_page else SLOT.sub(replace,raw)
            refs={m[1] for m in SLOT.finditer(updated)}
            for key,anchor in REF.findall(updated):
                refs.add(key)
                if items.get(key,{}).get('anchor')!=anchor:
                    notes.append(rel+' '+key+' 原引用版本失效，待复核')
            load_old()
            for k,values in obsolete.items():
                if not any(v in updated for v in values):continue
                outside=updated.replace(slot(k,rules[k]),'\n') if k in rules else updated
                if any(v in outside for v in values):
                    refs.add(k)
                    notes.append(rel+' '+k+' 旧值待复核')
            if stamp(p)!=before or p.resolve()!=p:
                warnings.append(rel+' 核对期间内容变化，待重试')
                continue
            if updated!=raw:save(p,updated)
            warnings.extend(notes)
            pages[rel]=dict(stamp=stamp(p),refs=sorted(refs),bits=hex(signature(updated)),notes=notes,mirror=updated==page)
    by_key={}
    for rel,entry in pages.items():
        for key in entry['refs']:by_key.setdefault(key,[]).append(rel)
    save(moc/'rules.md',page)
    index=dict(schema=1,version=state['revision'],anchors=anchors,pages=pages,byKey=by_key)
    save(cache,json.dumps(index,ensure_ascii=False,sort_keys=True))
    index_file=moc/'essence-references.md'
    if index_file.exists() and not index_file.read_bytes().startswith('# 现行决定与专题引用'.encode()):
        raise ValueError('专题索引与已有文件同名，请先保留人工页')
    lines=['# 现行决定与专题引用','[当前摘要](now.md) · [验收与原文](moc-project.md)','']
    for key,paths in sorted(by_key.items()):
        lines.append('## '+key+' · '+items.get(key,{}).get('anchor','已撤销'))
        lines.extend('- '+p for p in paths)
    if warnings:lines+=['','## 待复核',*warnings]
    save(moc/'essence-references.md','\n'.join(lines)+'\n')
    return warnings,by_key,dict(pages=len(pages),read=reads,reused=reused)
