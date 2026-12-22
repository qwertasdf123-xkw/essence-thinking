"""Install in a local DSH profile. No dependencies outside Python, DSH and Node."""
import argparse,datetime,json,os,re,secrets,shutil,socket,subprocess,sys,tarfile
from pathlib import Path
from server import tools
src=Path(__file__).resolve().parent.parent
ap=argparse.ArgumentParser()
ap.add_argument('--profile',default='web')
ap.add_argument('--root',type=Path,required=True)
ap.add_argument('--kanban',default='dsh-kanban@0.2.14',help='npm spec or absolute local .tgz')
ap.add_argument('--apply',action='store_true')
a=ap.parse_args()
if not re.fullmatch('[a-z][a-z0-9_-]*',a.profile):ap.error('invalid profile')
home=Path(os.environ.get('DSH_HOME') or Path.home()/'.dsh').resolve()
profile=home/'profiles'/a.profile
root=a.root.resolve(strict=True)
if not root.is_dir():ap.error('project directory required')
desktop=a.profile=='desktop'
name='dsh-essence-canvas'
ver=(src/'essence-thinking/VERSION').read_text().strip()
dest=root/'.dsh/skills/essence-thinking'
if dest.resolve()!=dest or (dest/'.essence').exists():ap.error('请保留内嵌知识，检查项目链接')
patch=profile/'cordis.patch.yml'
raw=patch.read_text('utf-8-sig') if patch.is_file() else ''
if 'essence-watch' in raw or name in raw:ap.error('发现手动挂载的旧插件，避免重复注册。请参考说明中的旧版升级。')
if not (profile/'package.json').exists():ap.error('请先通过 DSH 初始化所选 profile')
def installed(key):
    manifest=json.loads((profile/'package.json').read_text('utf-8-sig'))
    return (profile/'node_modules'/key/'package.json').is_file() and key in manifest.get('dsh',{}).get('profile',{}).get('bundles',[])
store=home/'essence-local'/a.profile
if store.resolve()!=store:ap.error('unexpected link')
cfgfile=store/'binding.json'
if cfgfile.exists() and Path(json.loads(cfgfile.read_text())['root'])!=root:
    ap.error('该 profile 已绑定其他项目，请用另一 profile')
if installed(name) and not cfgfile.exists():ap.error('检测到外部安装，不覆盖')
if not re.fullmatch(r'dsh-kanban@[0-9.]+',a.kanban):
    source=Path(a.kanban).resolve(strict=True)
    if source.suffix!='.tgz':ap.error('expected kanban .tgz')
    a.kanban=source.as_posix()
print('DSH',a.profile,root,'v'+ver,'看板已安装' if installed('dsh-kanban') else '需要看板 '+a.kanban)
if not a.apply:sys.exit()
stamp=datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
dsh=shutil.which('dsh')
def add(candidate):
    if not dsh:ap.error('找不到 dsh')
    if any(c in candidate for c in '&|<>^%!"\r\n'):ap.error('请选择无 shell 特殊字符的安装路径')
    subprocess.run([dsh,'plugin','--profile',a.profile,'add',candidate],check=True)
if not installed('dsh-kanban'):
    if desktop:ap.error('请先从桌面插件管理安装并启用 dsh-kanban')
    add(a.kanban)
    if not installed('dsh-kanban'):ap.error('看板未注册')
store.mkdir(parents=True,exist_ok=True)
if not cfgfile.exists():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    cfgfile.write_text(json.dumps(dict(root=str(root),port=port,token=secrets.token_urlsafe(24))),'utf8')
cfg=json.loads(cfgfile.read_text('utf8'))
pkg=store/('v'+ver)
archive=store/(name+'-'+ver+'.tgz')
if not archive.exists():
    if pkg.exists():pkg.rename(store/('incomplete-'+stamp))
    pkg.mkdir()
    with tarfile.open(archive.with_suffix('.tmp'),'w:gz') as tar:
        for sub in ['studio','essence-thinking','essence-watch']:
            shutil.copytree(src/sub,pkg/sub,ignore=shutil.ignore_patterns('node_modules','__pycache__','local.json','tests','.git'))
        for file in ('sidebar.py','scope.py'):
            shutil.copy2(src/file,pkg/file)
        cfg.update(python=sys.executable,tools=tools,kanban=True)
        (pkg/'studio/local.json').write_text(json.dumps(cfg),'utf8')
        url=f"http://127.0.0.1:{cfg['port']}/{cfg['token']}/"
        (pkg/'client.js').write_text((src/'studio/client.js').read_text('utf8').replace('LOCAL_ENDPOINT',url),'utf8')
        (pkg/'index.mjs').write_text("""import {apply as canvas} from './studio/host.mjs'
import {apply as watch} from './essence-watch/index.mjs'
import fs from 'node:fs'
export const inject=['agents','workingDirectory','systemPrompt','tools']
export function apply(ctx){
 const config=JSON.parse(fs.readFileSync(new URL('./studio/local.json',import.meta.url),'utf8'))
 canvas(ctx)
 watch(ctx,config)
}
""",'utf8')
        (pkg/'cordis.patch.yml').write_text('- insert:\n    - id: essence-suite\n      name: '+name+'\n','utf8')
        manifest=dict(name=name,version=ver,type='module',main='./index.mjs',exports={'.':'./index.mjs','./client':'./client.js','./package.json':'./package.json'},dsh=dict(manifestVersion=1,bundle=dict(patch='./cordis.patch.yml'),client=dict(platform='web',inject=['@deepseek-ai/dsh-client-ui-sidebar-right'])))
        (pkg/'package.json').write_text(json.dumps(manifest),'utf8')
        tar.add(pkg,arcname='package')
    archive.with_suffix('.tmp').rename(archive)
if desktop:
    print('在桌面插件管理中安装本机专用包，不得上传',archive)
else:
    if not installed(name) or json.loads((profile/'node_modules'/name/'package.json').read_text())['version']!=ver:
        add(archive.as_posix())
    if not installed(name) or json.loads((profile/'node_modules'/name/'package.json').read_text())['version']!=ver:ap.error('插件版本未生效')
dest.parent.mkdir(parents=True,exist_ok=True)
stage=root/'.dsh'/('stage-'+stamp)
backup=root/'.dsh'/('previous-'+stamp)
def content(d):return {x.relative_to(d):x.read_bytes() for x in d.rglob('*') if x.is_file() and '__pycache__' not in x.parts}
if dest.exists() and content(dest)==content(pkg/'essence-thinking'):
    print('项目 Skill 已是当前版本，不重复写入')
    sys.exit()
shutil.copytree(pkg/'essence-thinking',stage)
if dest.exists():dest.rename(backup)
try:stage.rename(dest)
except Exception:
    if backup.exists():backup.rename(dest)
    raise
print('项目 Skill 已就绪',dest)
if backup.exists():print('旧版备份',backup)
