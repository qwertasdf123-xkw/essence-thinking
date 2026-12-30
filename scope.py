"""Preview a project boundary. Only --apply creates a new policy."""
import argparse, json, hashlib, re
from pathlib import Path
from collections import Counter
ap=argparse.ArgumentParser()
ap.add_argument('root',type=Path)
ap.add_argument('--project',required=True)
ap.add_argument('--epoch',required=True)
ap.add_argument('--allow',action='append',default=[])
ap.add_argument('--pin',action='append',default=[])
ap.add_argument('--apply',action='store_true')
a=ap.parse_args()
root=a.root.resolve(strict=True)
if not all(re.fullmatch('[a-z0-9_-]{1,40}',v) for v in [a.project,a.epoch]):ap.error('project/epoch 使用短英文小写、数字、下划线或连字符')
policy=root/'.essence-scope.json'
pins={}
allow=sorted(set(a.allow+a.pin))
for path in allow:
 p=root/path
 if not path or p.resolve()!=p or not p.is_relative_to(root) or Path(path).is_absolute() or '..' in Path(path).parts:ap.error('只允许项目内相对路径')
 if path in a.pin:pins[path]=hashlib.sha256(p.read_bytes()).hexdigest()
cfg=dict(project=a.project,epoch=a.epoch,allow=allow,pins=pins)
print(json.dumps(cfg,ensure_ascii=False,indent=2))
board=root/'KANBAN.json'
if board.is_file() and board.resolve()==board:
 cards=json.loads(board.read_text('utf-8-sig'))['cards']
 print('看板只读清点',dict(Counter(next((t for t in x.get('tags',[]) if t.startswith('essence-scope-')),'历史未分配') for x in cards)))
if a.apply:
 if not allow or (root/'.essence/project.json').exists() or any(root.glob('.essence/boards/*/project.json')):ap.error('需要非空清单与独立空白项目，禁止覆盖旧批次')
 with policy.open('x',encoding='utf8') as out:json.dump(cfg,out,ensure_ascii=False,indent=2)
