"""Install in a local DSH profile. No dependencies outside Python, DSH and Node."""
import argparse,datetime,json,os,re,shutil,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from server import tools
from workspaces import register,write,install_skill
from native import build
src=Path(__file__).resolve().parent.parent
ap=argparse.ArgumentParser()
ap.add_argument('--profile',default='web')
ap.add_argument('--root',type=Path,required=True)
ap.add_argument('--kanban',default='dsh-kanban@0.2.14',help='npm spec or absolute local .tgz')
ap.add_argument('--apply',action='store_true')
ap.add_argument('--collect-backups',action='store_true')
ap.add_argument('--native',action='store_true')
ap.add_argument('--instructions',choices=['global','project','both'])
ap.add_argument('--remove',action='store_true',help='remove selected instruction blocks')
a=ap.parse_args()
if a.native and not a.root.is_absolute():ap.error('请输入项目绝对路径')
if not re.fullmatch('[a-z][a-z0-9_-]*',a.profile):ap.error('invalid profile')
home=Path(os.environ.get('DSH_HOME') or Path.home()/'.dsh').resolve()
profile=home/'profiles'/a.profile
root=a.root.resolve(strict=True)
if not root.is_dir():ap.error('project directory required')
if a.instructions:
    sys.path.insert(0,str(src/'essence-thinking/plugins/system-prompt/scripts'))
    from instructions import install
    install(root,a.instructions,a.apply,a.remove)
    sys.exit(0)
if a.remove:ap.error('--remove 需要 --instructions')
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
if a.native:
    if not installed(name) or src!=(profile/'node_modules'/name).resolve() or profile not in src.parents:
        ap.error('请用 dsh plugin exec 运行已安装的套件')
elif installed(name) and not cfgfile.exists():ap.error('检测到外部安装，不覆盖')
if not re.fullmatch(r'dsh-kanban@[0-9.]+',a.kanban):
    source=Path(a.kanban).resolve(strict=True)
    if source.suffix!='.tgz':ap.error('expected kanban .tgz')
    a.kanban=source.as_posix()
print('DSH',a.profile,root,'v'+ver,'看板已安装' if installed('dsh-kanban') else '需要看板 '+a.kanban)
if a.collect_backups:
    sys.path.insert(0,str(src))
    from skill_store import collect
    collect(root,a.apply)
    sys.exit()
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
cfg=register(cfgfile,root)
cfg.update(python=sys.executable,tools=tools,kanban=True,registry=str(cfgfile))
archive=store/(name+'-'+ver+'.tgz')
if a.native:
    url=f"http://127.0.0.1:{cfg['port']}/{cfg['token']}/"
    # Replace files rather than editing npm hard links.
    tmp=src/('client-'+stamp+'.tmp')
    with tmp.open('x',encoding='utf8') as f:
        f.write((src/'studio/client.js').read_text('utf8').replace('LOCAL_ENDPOINT',url))
    tmp.replace(src/'client.js')
    write(src/'studio/local.json',cfg)
else:
    build(archive,cfg)
if desktop:
    print('在桌面插件管理中安装本机专用包，不得上传',archive)
elif not a.native:
    if not installed(name) or json.loads((profile/'node_modules'/name/'package.json').read_text())['version']!=ver:
        add(archive.as_posix())
    if not installed(name) or json.loads((profile/'node_modules'/name/'package.json').read_text())['version']!=ver:ap.error('插件版本未生效')
install_skill(src,root,'.dsh')
print('已登记项目。首次安装或升级请重启 DSH 并刷新侧边栏。')
