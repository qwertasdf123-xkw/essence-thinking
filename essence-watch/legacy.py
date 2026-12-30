"""Read-only source, reversible local index; no executable content imported."""
import sys,json,os,hashlib,argparse,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'essence-thinking/scripts'))
from et_log import tokenize,bm25_scores,parse_patterns
def library(folder):
    rows=[]
    def add(title,body,file):
        if body.strip():rows.append(dict(title=title[:140],body=body.strip()[:1800],file=file,status='待复核'))
    for p in sorted(folder.rglob('*')):
        if not p.is_file() or p.resolve()!=p or p.stat().st_size>2097152:continue
        name=p.relative_to(folder).as_posix()
        if name=='patterns.md':
            for x in parse_patterns(p.read_text('utf-8-sig')):add(x['name'],x['body'],name)
        elif name=='project.json':
            for k,x in json.loads(p.read_text('utf-8-sig')).get('context_items',{}).items():
                if not x.get('retired') and x.get('kind')!='test':add(k,x.get('text',''),name)
        elif name.startswith(('wiki/topics/','wiki/cases/','wiki/patterns/','wiki/snapshots/')) and name.endswith('.md'):
            add(p.stem,p.read_text('utf-8-sig'),name)
        elif name=='cases.jsonl':
            for line in p.read_text('utf-8-sig').splitlines():
                if not line.strip():continue
                x=json.loads(line)
                add(str(x.get('case_id','历史案例')),' '.join(str(x.get(k,'')) for k in ('task','expected_result','observed_result','outcome')),name)
    return rows
def recall(folder,query,excluded=()):
    if not query:return []
    p=folder/'legacy-index.json'
    if p.is_file() and p.resolve()==p:
        rows=json.loads(p.read_text('utf8'))['entries']
    else:rows=[]
    src=folder/'patterns.md'
    if src.is_file() and src.resolve()==src:
        rows.extend(dict(title=x['name'],body=x['body'][:1800],file='patterns.md',status='待复核') for x in parse_patterns(src.read_text('utf-8-sig')))
    if not rows:return []
    scores=bm25_scores([tokenize(x['title']+' '+x['body']) for x in rows],tokenize(query))
    found={}
    for score,x in sorted(zip(scores,rows),key=lambda z:-z[0]):
        if score<=0:break
        if any(v in x['title'] or v in x['body'] for v in excluded):continue
        found.setdefault(x['title'],dict(title=x['title'],excerpt=x['body'][:220],file=x['file'],status='历史线索，需验证'))
        if len(found)==3:break
    return list(found.values())
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--workspace',required=True,type=Path)
    ap.add_argument('--source',type=Path)
    mode=ap.add_mutually_exclusive_group()
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--rollback',action='store_true')
    a=ap.parse_args()
    d=a.workspace.resolve()/'.essence'
    p=d/'legacy-index.json'
    if not a.workspace.is_dir() or p.resolve()!=p:ap.error('unsafe workspace')
    if a.rollback:
        obj=json.loads(p.read_text('utf8'))
        if obj.get('format')!='essence-legacy-v1':ap.error('unknown index')
        backup=p.with_suffix('.disabled')
        if backup.exists():ap.error('disabled index already exists')
        p.rename(backup);print('旧索引已停用，原始资料未改');return
    if not a.source:ap.error('provide --source')
    src=a.source.resolve()
    if (src/'.essence').is_dir():src=(src/'.essence').resolve()
    if src.name!='.essence' or not src.is_dir():ap.error('source must be project or .essence')
    rows=library(src)
    print('本地历史线索',len(rows),'条，均待复核。原项目不变。')
    if not a.apply or not rows:return
    data=json.dumps(dict(format='essence-legacy-v1',entries=rows),ensure_ascii=False)
    d.mkdir(exist_ok=True)
    if p.exists():
        if p.read_text('utf8')==data:return
        ap.error('existing index differs; rollback first')
    with tempfile.NamedTemporaryFile(dir=d,delete=False) as f:f.write(data.encode('utf8'))
    os.replace(f.name,p)
if __name__=='__main__':main()
