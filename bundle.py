"""Build and test the complete offline install bundle from release files."""
from pathlib import Path
import hashlib,sys,subprocess,tempfile,zipfile
root=Path(__file__).resolve().parent
def put(out,name,data):
    item=zipfile.ZipInfo(name)
    item.compress_type=zipfile.ZIP_DEFLATED
    out.writestr(item,data.replace(b'\r\n',b'\n'))
with zipfile.ZipFile(root/'essence-thinking.skill') as skill, zipfile.ZipFile(root/'essence-dsh.zip','w') as bundle:
    for name in sorted(skill.namelist()):
        p=Path(name)
        if p.parts[0]!='essence-thinking' or (p.parts[1] not in ('SKILL.md','VERSION','plugins','scripts','references','releases')) or '..' in p.parts:
            raise ValueError(name)
        put(bundle,name,skill.read(name))
    for name in ['scope.py','skill_store.py','install.py','verify.py','使用说明.md','canvas.html','sidebar.py','sidebar.html','Open-Canvas.cmd']:
        put(bundle,name,(root/name).read_bytes())
    with zipfile.ZipFile(root/'essence-watch.zip','w') as plugin:
        prompt='essence-thinking/plugins/system-prompt/scripts/generate.mjs'
        put(plugin,prompt,skill.read(prompt))
        browser='essence-thinking/plugins/browser-map/scripts/map.mjs'
        put(plugin,browser,skill.read(browser))
        for name in ['index.mjs','project.mjs','project.py','legacy.py','repair_session.py','kanban.mjs','drafts.mjs','package.json','README.md','cordis.patch.yml']:
            p='essence-watch/'+name
            for out in [bundle,plugin]:put(out,p,(root/p).read_bytes())
with tempfile.TemporaryDirectory() as td:
    with zipfile.ZipFile(root/'essence-dsh.zip') as bundle:bundle.extractall(td)
    subprocess.run([sys.executable,'-B','verify.py'],cwd=td,check=True)
lines=[hashlib.sha256((root/name).read_bytes()).hexdigest()+'  '+name for name in ('essence-dsh.zip','essence-thinking.skill','essence-watch.zip')]
(root/'SHA256SUMS.txt').write_text('\n'.join(lines)+'\n',encoding='utf8',newline='\n')
print(*lines,sep='\n')
