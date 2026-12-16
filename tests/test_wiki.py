import unittest, tempfile, subprocess, sys, json
from pathlib import Path
class Wiki(unittest.TestCase):
    def test_recall_and_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            b=p/'.essence'
            m=b/'wiki/moc'
            m.mkdir(parents=True)
            (m/'manual.md').write_text('keep')
            tool=Path(__file__).resolve().parents[1]/'essence-thinking/plugins/task-strategy/scripts/board.py'
            x=dict(base=0,why='首次',delta=dict(g=dict(kind='goal',text='交付',anchor='a'),
                c=dict(kind='constraint',text='超时',anchor='b'),
                t=dict(kind='test',text='交接',anchor='c',depends=['c'],expected='合规',reject='杜撰',probe='原文',final=True)))
            evt=p/'event.json'
            evt.write_text(json.dumps(x))
            run=[sys.executable,'-B','-X','utf8',str(tool),'--workspace',tmp]
            subprocess.run(run+['--event',str(evt)],check=True,capture_output=True)
            result=subprocess.check_output(run+['--recall','超时'],encoding='utf8')
            self.assertIn('交接',result)
            self.assertIn('超时',(m/'moc-project.md').read_text(encoding='utf8'))
            self.assertEqual((m/'manual.md').read_text(),'keep')
            self.assertEqual(json.loads((b/'kanban-view.json').read_text(encoding='utf8'))['cards'][0]['status'],'todo')
            x=dict(base=1,why='修订',delta=dict(c=dict(kind='constraint',text='时限',anchor='b2',replaces='b',reason='用户修订')))
            evt.write_text(json.dumps(x))
            subprocess.run(run+['--event',str(evt)],check=True,capture_output=True)
            self.assertIn('时限',(m/'moc-project.md').read_text(encoding='utf8'))
            self.assertIn('未命中',subprocess.check_output(run+['--recall','超时'],encoding='utf8'))
