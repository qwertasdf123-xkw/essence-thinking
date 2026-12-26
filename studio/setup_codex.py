"""Install project skills and a single multi-workspace MCP in the selected Codex home."""
import argparse,json,os,shutil,subprocess,sys,uuid
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from workspaces import register,install_skill
ap=argparse.ArgumentParser()
ap.add_argument('--root',type=Path,required=True)
ap.add_argument('--binding',type=Path,help='existing shared binding.json')
ap.add_argument('--apply',action='store_true')
ap.add_argument('--replace',action='store_true',help='back up config and replace an older essence-canvas entry')
a=ap.parse_args()
home=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').resolve()
root=a.root.resolve(strict=True)
if not root.is_dir():ap.error('请选择项目目录')
file=a.binding.resolve(strict=True) if a.binding else home/'essence-local/binding.json'
cmd=shutil.which('codex')
if not cmd:ap.error('需要 Codex CLI')
args=['-IB','-X','utf8',str(here/'server.py'),'--config',str(file),'--current-only','--mcp']
if cmd.lower().endswith(('.cmd','.bat')) and any(c in str([sys.executable,*args]) for c in '&|<>^%!"\r\n'):
    ap.error('请使用无 shell 特殊字符的安装路径')
def get():
    p=subprocess.run([cmd,'mcp','get','essence-canvas','--json'],capture_output=True,encoding='utf8')
    if p.returncode:
        if 'No MCP server named' in p.stderr:return None
        ap.error('无法读取 Codex MCP 配置，请检查 codex mcp list')
    return json.loads(p.stdout)['transport']
old=get()
same=old and old.get('command')==sys.executable and old.get('args')==args
print('Codex',root,'绑定清单',file,'复用' if same else '替换' if old else '新增')
if not a.apply:sys.exit()
if old and not same:
    if not a.replace:ap.error('已有不同的 essence-canvas。确认保留旧目录后用 --replace 替换，旧图仍在项目内。')
    shutil.copy2(home/'config.toml',home/('config.before-canvas-'+uuid.uuid4().hex+'.toml'))
register(file,root)
if not same:
    subprocess.run([cmd,'mcp','add','essence-canvas','--',sys.executable,*args],check=True)
    if get().get('args')!=args:ap.error('请核对 codex mcp get essence-canvas')
install_skill(here.parent,root,'.agents')
print('请保留解压目录，重启 Codex。用以下命令单独打开画布')
print(subprocess.list2cmdline([sys.executable,*args[:-2],'--open']))
