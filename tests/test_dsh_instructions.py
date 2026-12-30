import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class Instructions(unittest.TestCase):
    def test_scopes_are_repeatable_and_preserve_user_text(self):
        script=Path(__file__).resolve().parents[1]/'studio/setup_dsh.py'
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            project=base/'project'
            project.mkdir()
            original=b'User rules\r\n'
            doc=project/'AGENTS.md'
            doc.write_bytes(original)
            def run(*args):
                return subprocess.run([sys.executable,script,'--root',project,'--instructions',*args],
                    env={**os.environ,'DSH_HOME':str(base/'home')},capture_output=True)
            self.assertEqual(run('both').returncode,0)
            self.assertEqual(doc.read_bytes(),original)
            self.assertEqual(run('both','--apply').returncode,0)
            shared=base/'home/AGENTS.md'
            self.assertIn('七种能力',shared.read_text('utf8'))
            self.assertIn('essence_methods',doc.read_text('utf8'))
            edited=doc.read_bytes().replace(b'essence_methods',b'my-method')
            doc.write_bytes(edited)
            self.assertEqual(run('both','--apply').returncode,0)
            self.assertEqual(doc.read_bytes(),edited)
            self.assertEqual(run('project','--remove','--apply').returncode,0)
            self.assertEqual(doc.read_bytes(),original)
            self.assertIn('七种能力',shared.read_text('utf8'))
