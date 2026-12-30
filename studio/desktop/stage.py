"""Stage the Windows shell beside a clean offline Studio build. No drawings are copied."""
from pathlib import Path
import argparse,json,shutil
p=argparse.ArgumentParser()
p.add_argument('--binding',type=Path,required=True,help='local DSH canvas local.json')
p.add_argument('--output',type=Path,required=True,help='published app directory')
a=p.parse_args()
src=Path(__file__).resolve().parents[1]
dest=a.output.resolve(strict=True)
binding=json.loads(a.binding.read_text('utf-8-sig'))
settings={k:binding[k] for k in ('python','root','port','token','registry','workspaces') if k in binding}
assert (dest/'EssenceCanvas.exe').is_file()
assert (src/'dist/app.js').is_file() and (src/'dist/index.html').is_file()
assert Path(settings['root']).is_dir() and Path(settings['python']).is_file()
if (dest/'settings.json').exists():p.error('Use an empty staging directory')
for name in ['essence-thinking/plugins/task-strategy/scripts/board_store.py','studio/server.py','studio/workspaces.py','studio/drawing.py','studio/evolution.py','studio/evolution.json','studio/README.md','studio/Excalidraw-LICENSE.txt','scope.py','sidebar.py']:
 target=dest/name
 target.parent.mkdir(parents=True,exist_ok=True)
 shutil.copy2(src.parent/name,target)
shutil.copytree(src/'dist',dest/'studio/dist')
(dest/'settings.json').write_text(json.dumps(settings,ensure_ascii=False),'utf8')
print('Staged desktop with the original port and project.')
