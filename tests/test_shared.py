import tempfile,subprocess,sys,unittest
from pathlib import Path

class Shared(unittest.TestCase):
    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            src=root/'Shared'
            dest=root/'One Project'
            dest.mkdir()
            src.mkdir()
            f=src/'script.py'
            f.write_text('first')
            (src/'other.yaml').write_text('only for another project')
            cmd=[sys.executable,'-IB','-X','utf8',Path(__file__).resolve().parents[1]/'shared.py',dest]
            copy=cmd+['--source',src,'--take','script.py']
            subprocess.check_output(copy)
            self.assertFalse(list(dest.iterdir()))
            subprocess.check_output(copy+['--apply'])
            f.write_text('second')
            self.assertIn('共享源变化',subprocess.check_output(cmd).decode())
            self.assertEqual(next(dest.rglob('script.py')).read_text(),'first')
            self.assertFalse(list(dest.rglob('other.yaml')))
            self.assertNotEqual(subprocess.run(copy+['--take','../Shared/other.yaml','--apply'],capture_output=True).returncode,0)
