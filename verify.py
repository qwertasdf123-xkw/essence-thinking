"""Offline smoke test of an extracted DSH bundle, using only synthetic data."""
from pathlib import Path
import ast,json,os,re,subprocess,sys,tempfile,shutil
root=Path(__file__).resolve().parent
skill=root/'essence-thinking'
def check(ok,label):
    if not ok:raise RuntimeError(label)
def run(*args,data=None,codes=(0,)):
    r=subprocess.run(list(map(str,args)),cwd=workspace,env={**os.environ,'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1'},input=data,encoding='utf8',capture_output=True,timeout=45)
    check(r.returncode in codes,f'{args[:2]} exit={r.returncode} {r.stderr[-500:]} {r.stdout[-300:]}')
    return r.stdout
def cli(name,*args,**kw):
    return run(sys.executable,'-B',scripts[name],*args,**kw)
def native(event=None,**request):
    return json.loads(run(sys.executable,'-I','-S','-B','-X','utf8',scripts['project'],data=json.dumps({'event':json.dumps(event)} if event else request)))
check(sys.version_info>=(3,11),'Python 3.11+ required')
check(shutil.which('node'),'Node 22+ required')
with tempfile.TemporaryDirectory(prefix='Essence 自检 ') as temp:
    workspace=Path(temp)
    scripts={}
    check(int(run('node','-p','process.versions.node.split(".")[0]'))>=22,'Node 22+ required')
    for base in (skill,root/'essence-watch'):
        for p in base.rglob('*'):
            if not p.is_file() or 'tests' in p.parts:continue
            if p.suffix=='.py':
                ast.parse(p.read_text('utf-8-sig'),feature_version=(3,11))
                scripts[p.stem]=p
            if p.suffix=='.json':json.loads(p.read_text('utf-8-sig'))
            if p.suffix=='.mjs':run('node','--check',p)
    prompt=run('node',skill/'plugins/system-prompt/scripts/generate.mjs','--read-only','--tool=hindsight_search_pages')
    check('只读' in prompt and 'hindsight_search_pages' in prompt and 'magpie' not in prompt,'system prompt')
    run('node','--input-type=module','-e','import '+json.dumps((root/'essence-watch/index.mjs').as_uri()))
    scripts['install']=root/'install.py'
    for name in scripts:
        if name!='project':cli(name,'--help')
    check(all((root/f).is_file() for f in ('canvas.html','sidebar.html','sidebar.py','Open-Canvas.cmd')),'canvas assets')
    (workspace/'focus.json').write_text('{"needs":["boundary"]}','utf8')
    check(list(json.loads(cli('cognition','--state','focus.json'))['active'])==['Strip'],'capability selection')
    (workspace/'methods.json').write_text('{"need":["verified"],"available":[{"id":"test","provides":["verified"]}]}','utf8')
    check(json.loads(cli('methods','--request','methods.json'))['steps']==['test'],'method planner')
    print('OK syntax, JSON, CLI, canvas presence and capability selection')
    doc=(skill/'references/context.md').read_text('utf8')
    examples=re.findall(r'~~~json\n(.+)',doc.replace(chr(96)*3,'~~~'))
    for key,content in zip(['items','claims'],examples):
        (workspace/(key+'.json')).write_text(content,'utf-8-sig')
    commands=re.findall(r'^python (.*)',doc,re.M)
    check(len(commands)==3,'unexpected context examples')
    import shlex
    for cmd in commands:
        filename,*args=shlex.split(cmd)
        run(sys.executable,skill/filename,*args)
    print('OK documented routing and claims, UTF-8 BOM')
    (workspace/'source.md').write_text('15','utf8')
    check(native()['version']==0,'empty state')
    a=native(dict(base=0,why='trial',rules={'goal':'check source','scope':'single object'},paths=['source.md']))
    check(a['version']==1,'project create')
    index=workspace/'.essence/legacy-index.json'
    index.write_text('{','utf8')
    current=native()
    check('historyWarning' not in current and 'historyHints' not in current,'current state loaded history')
    check(native(query='source').get('historyWarning'),'legacy degradation')
    index.unlink()
    (workspace/'source.md').write_text('22','utf8')
    check(native()['changed']==['source.md'],'drift')
    cli('strategy','--task','设计项目','--scene','design','--confidence','high','--rationale','trial','--project','.essence/project.json','--out','project-route.json')
    cli('restore','--workspace','.', '--level','0')
    cli('budget','--total','100','--used','pilot:95',codes=(1,))
    cli('scan_skills','--workspace','.','--roots',root)
    cli('et_log','--workspace','.','--task','示例','--case-id','sample','--context','lab','--source-family','fixture')
    cli('gate','validate-case','--cases','.essence/cases.jsonl')
    cli('et_log','--workspace','.','--load','--task','示例')
    cli('shadow','status','--workspace','.')
    cli('migrate_legacy','--workspace','.')
    cli('legacy','--workspace','.','--source','.')
    print('OK state, drift, routing, memory, gate, shadow status, legacy preview')
    profile=workspace/'profile'
    profile.mkdir()
    patch=profile/'cordis.patch.yml'
    patch.write_text('- id: preserved\n  disabled: true\n','utf8')
    for _ in range(2):
        cli('install','--workspace','.','--profile',profile,'--apply','--kanban')
    text=patch.read_text('utf8')
    check(text.count('id: essence-watch')==1 and 'id: preserved' in text,'profile upgrade')
    check(native()['version']==1,'knowledge lost')
    print('OK install, upgrade and project retention')
