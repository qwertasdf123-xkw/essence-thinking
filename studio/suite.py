"""Combine only verified distribution artifacts, never user project data."""
from pathlib import Path
import hashlib,zipfile
root=Path(__file__).resolve().parents[1]
target=root/'essence-suite.zip'
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
    for package in ['essence-dsh.zip','essence-studio.zip']:
        with zipfile.ZipFile(root/package) as part:
            for f in part.namelist():
                if f not in z.namelist():z.writestr(f,part.read(f))
    for file in ['studio/native.py','studio/setup_codex.py','studio/setup_dsh.py','shared.py','INSTALL.md']:z.write(root/file,file)
target.with_suffix('.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n','utf8')
