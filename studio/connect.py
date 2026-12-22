"""Bind one desktop profile to one local workspace. Never upload generated files."""
import argparse, sys, socket, secrets, shutil, json, os, tempfile, datetime
from pathlib import Path
from server import tools,HERE
ap=argparse.ArgumentParser()
ap.add_argument('--profile',type=Path,required=True)
ap.add_argument('--root',type=Path,required=True)
ap.add_argument('--apply',action='store_true')
a=ap.parse_args()
root=a.root.resolve(strict=True)
p=a.profile.resolve(strict=True)
patch=p/'cordis.patch.yml'
raw=patch.read_text('utf-8-sig')
name='dsh-essence-canvas'
dest=p/'node_modules'/name
if not root.is_dir() or patch.resolve()!=patch or dest.resolve()!=dest or dest.exists() or name in raw:ap.error('检查目录，禁止覆盖已有安装')
if not (HERE/'dist/app.js').exists():ap.error('请使用完整画布包')
if raw.strip()=='[]':raw=''
if raw.strip() and not any(x.startswith('- ') for x in raw.splitlines()):ap.error('需要 YAML 数组')
print('绑定本机固定项目',root,'到',p)
if not a.apply:sys.exit()
with socket.socket() as s:
 s.bind(('127.0.0.1',0))
 port=s.getsockname()[1]
token=secrets.token_urlsafe(24)
url=f'http://127.0.0.1:{port}/{token}/'
dest.mkdir(parents=True)
pkg=dict(name=name,version='1.0.0',type='module',main='./host.mjs',exports={'.':'./host.mjs','./client':'./client.js','./package.json':'./package.json'},dsh=dict(manifestVersion=1,client=dict(platform='web',inject=['@deepseek-ai/dsh-client-ui-sidebar-right'])))
(dest/'package.json').write_text(json.dumps(pkg),'utf8')
(dest/'local.json').write_text(json.dumps(dict(token=token,root=str(root),port=port,script=str(HERE/'server.py'),python=sys.executable,tools=tools)),'utf8')
(dest/'client.js').write_text((HERE/'client.js').read_text('utf8').replace('LOCAL_ENDPOINT',url),'utf8')
shutil.copy2(HERE/'host.mjs',dest)
backup=p/('cordis.patch.yml.before-canvas-'+datetime.datetime.now().strftime('%Y%m%d%H%M%S%f'))
shutil.copy2(patch,backup)
with tempfile.NamedTemporaryFile(dir=p,delete=False) as f:f.write((raw.rstrip()+f'\n- insert:\n    - id: essence-canvas\n      name: {name}\n').encode())
os.replace(f.name,patch)
print('已注册，重启后打开右栏的协作画布。配置备份',backup)
