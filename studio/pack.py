from pathlib import Path
import hashlib,zipfile
base=Path(__file__).resolve().parent
root=base.parent
out=root/'essence-studio.zip'
assert (base/'dist/app.js').exists()
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    for file in ['server.py','workspaces.py','drawing.py','evolution.py','evolution.json','connect.py','host.mjs','client.js','Open-Studio.cmd','README.md','Excalidraw-LICENSE.txt']:
        z.write(base/file,'studio/'+file)
    for f in sorted((base/'dist').rglob('*')):
        if f.is_file():z.write(f,f.relative_to(root))
    store='essence-thinking/plugins/task-strategy/scripts/board_store.py'
    z.write(root/store,store)
    for f in ['sidebar.py','scope.py']:z.write(root/f,f)
(out.with_suffix('.sha256')).write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n','utf8')
