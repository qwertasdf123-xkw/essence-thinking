"""One-time registration in an existing, trusted DSH profile. No gateway changes."""
from pathlib import Path
import re,sys,os,argparse,shutil,tempfile,datetime
ap=argparse.ArgumentParser()
ap.add_argument('--workspace',required=True,type=Path)
ap.add_argument('--profile',required=True,type=Path,help='profile directory containing cordis.patch.yml')
ap.add_argument('--apply',action='store_true')
ap.add_argument('--kanban',action='store_true')
a=ap.parse_args()
src=Path(__file__).resolve().parent
root=a.workspace.resolve()
dest=root/'.dsh/skills/essence-thinking'
patch=a.profile.resolve()/'cordis.patch.yml'
if not root.is_dir() or not patch.is_file() or patch.resolve()!=patch or dest.resolve()!=dest:ap.error('check project and profile paths')
raw=patch.read_text('utf-8-sig')
old_entry=re.compile(r"(?m)^- insert:\n    - id: essence-watch\n      name: '[^\n]+'\n      config:\n        root: '((?:''|[^'\n])*)'\n        python: '[^\n]+'\n        kanban: (true|false)[ \t]*(?:\n|$)")
if 'essence-watch' in raw:
    found=list(old_entry.finditer(raw))
    if len(found)!=1 or Path(found[0][1].replace("''","'")).resolve()!=root:
        ap.error('已有自定义配置或其他项目。请手动核对，未覆盖。')
    tail=raw[found[0].end():]
    if tail.lstrip("\n").startswith((' ','\t')):ap.error('已有扩展配置，未覆盖。')
    if found[0][2]=='true':a.kanban=True
    raw=old_entry.sub('',raw)
    if 'essence-watch' in raw:ap.error('配置中存在重复插件，未覆盖。')
body='\n'.join(l for l in raw.splitlines() if l.strip() and not l.lstrip().startswith('#'))
if body=='[]':raw='\n'.join(l for l in raw.splitlines() if l.strip()!='[]')
elif body and (not body.startswith('- ') or '\n...' in body):ap.error('请手工合并到顶层 YAML 数组')
def quote(p):
    s=Path(p).as_posix()
    if '\n' in s or '\r' in s:ap.error('invalid path')
    return "'"+s.replace("'","''")+"'"
entry=f"""
- insert:
    - id: essence-watch
      name: {quote(src/'essence-watch/index.mjs')}
      config:
        root: {quote(root)}
        python: {quote(sys.executable)}
        kanban: {str(a.kanban).lower()}
"""
print('项目 Skill',dest,'\nDSH profile',patch,entry)
if not a.apply:sys.exit(0)
if not (src/'essence-watch/index.mjs').exists() or not (src/'essence-thinking/SKILL.md').exists():ap.error('请完整解压')
tag=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
backup=patch.with_name('cordis.patch.yml.before-essence-'+tag)
old=root/'.dsh'/('before-essence-'+tag)
if dest.exists() and (dest/'.essence').exists():ap.error('请先将旧知识保存到项目根目录，禁止覆盖内嵌知识。')
sys.path.insert(0,str(src))
from skill_store import inventory,finish
if dest.exists() and inventory(dest)==inventory(src/'essence-thinking'):
    if patch.read_text('utf-8-sig').strip()==(raw.rstrip()+'\n'+entry).strip():
        print('配置及项目 Skill 均已是当前版本，未重复写入')
        sys.exit(0)
dest.parent.mkdir(parents=True,exist_ok=True)
staged=old.with_name('stage-'+tag)
shutil.copytree(src/'essence-thinking',staged)
shutil.copy2(patch,backup)
if dest.exists():dest.rename(old)
try:
    staged.rename(dest)
    with tempfile.NamedTemporaryFile(dir=patch.parent,delete=False) as f:f.write((raw.rstrip()+'\n'+entry).encode('utf8'))
    os.replace(f.name,patch)
except Exception:
    if dest.exists() and not staged.exists():dest.rename(staged)
    if old.exists():old.rename(dest)
    raise
print('已注册。原配置备份',backup)
if old.exists():
    finish(root,old)
