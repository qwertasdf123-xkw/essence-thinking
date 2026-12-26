import unittest, tempfile, sys, json, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Projects(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
    def call(self,event=None,error=False):
        p=subprocess.run([sys.executable,'-IB','-X','utf8',ROOT/'essence-watch/project.py'],cwd=self.root,
            input=json.dumps({'event':json.dumps(event)} if event else {}),capture_output=True,text=True,encoding='utf8')
        self.assertEqual(p.returncode!=0,error,p.stdout+p.stderr)
        if not error:return json.loads(p.stdout)
    def test_mixed(self):
        g=dict(kind='goal',anchor='u',text='one')
        t=dict(kind='test',text='validate',anchor='t',expected='output',reject='wrong',probe='sample',depends=['g'],final=True)
        self.call(dict(base=0,why='a',delta=dict(g=g,t=t),rules={}))
        self.assertEqual(self.call()['protocol'],'delta')
        self.call(dict(base=1,why='a',rules=dict(goal='two')))
        self.assertEqual(self.call()['rules']['g'],'two')
        self.assertEqual(self.call()['decisionDiff']['g']['previous'],'one')
        change=dict(g=dict(g,anchor='b',text='three',replaces='r2-goal',reason='a'))
        self.call(dict(base=2,why='a',delta=change,rules=dict(g='other')),True)
        self.assertEqual(self.call()['version'],2)
        self.assertIn('t',self.call(dict(base=2,why='a',delta=change,rules=dict(g='three')))['tests'])
    def test_boundary(self):
        for name in ['data','new','old']:
            d=self.root/name
            d.mkdir()
            (d/'list.yaml').write_text(name)
        script=self.root/'check.py'
        script.write_text('pass')
        subprocess.run([sys.executable,ROOT/'scope.py',self.root,'--project','demo','--epoch','b','--allow','new/list.yaml','--pin','check.py','--apply'],check=True,capture_output=True)
        first=dict(base=0,why='scope',rules=dict(goal='sample'))
        self.call(dict(first,paths=['data/list.yaml']),True)
        self.call(dict(first,paths=['new/list.yaml']))
        script.write_text('raise ValueError')
        self.assertIn('check.py',self.call()['scope']['invalidPins'])
        self.call(dict(base=1,why='test',results={'delivery':dict(paths=['new/list.yaml','check.py'],passed=True)}),True)
        (self.root/'.essence-scope.json').unlink()
        self.call(error=True)

    def test_wiki_reference_preserves_delta(self):
        self.assertEqual(self.call()['protocol'],'rules')
        (self.root/'reference.md').write_text('local')
        self.call(dict(base=0,why='ref',paths=['reference.md']),True)
        g=dict(kind='goal',anchor='u',text='one')
        t=dict(kind='test',text='validate',anchor='t',expected='output',reject='wrong',probe='sample',depends=['g'],final=True)
        before=self.call(dict(base=0,why='a',delta=dict(g=g,t=t)))
        now=self.call(dict(base=1,why='wiki',paths=['reference.md']))
        self.assertEqual(now['rules'],before['rules'])
        self.assertEqual(now['protocol'],'delta')
        self.assertEqual(now['trackedPaths'],['reference.md'])
        self.assertEqual(self.call()['version'],2)

    def test_single_rule_multi_targets(self):
        g=dict(kind='goal',anchor='g',text='goal')
        t=dict(kind='test',text='verify',anchor='t',expected='yes',reject='no',probe='sample',depends=['g'],final=True)
        self.call(dict(base=0,why='initial',delta=dict(g=g,t=t)))
        self.call(dict(base=1,why='added',rules=dict(method='observe')),True)
        one=self.call(dict(base=1,why='added',rule=dict(method='observe'),targets=['t']))
        self.assertEqual(one['testDependencies']['t'],['g','method'])
        two=self.call(dict(base=2,why='revise',rules=dict(method='trace')))
        self.assertEqual(two['rules']['method'],'trace')
        self.assertEqual(two['decisionDiff']['method']['previous'],'observe')
        self.assertEqual(two['protocol'],'delta')
        self.assertEqual(two['testDependencies'],one['testDependencies'])
