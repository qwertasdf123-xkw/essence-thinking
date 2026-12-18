from pathlib import Path
import json,subprocess,sys,tempfile,unittest
root=Path(__file__).resolve().parents[1]
scripts=root/'essence-thinking/plugins/task-strategy/scripts'
sys.path.insert(0,str(scripts))
from cognition import choose,update,NEEDS
class Decisions(unittest.TestCase):
    def test_seven_entries(self):
        for need,(name,_) in NEEDS.items():
            self.assertEqual(set(choose(dict(needs=[need]),passed=need=='retain')['active']),{name})
    def test_combinations(self):
        for pair in [('design','pattern'),('boundary','facts'),('alternative','check')]:
            a=choose(dict(needs=list(pair)))
            b=choose(dict(needs=list(reversed(pair))))
            self.assertEqual(a,b)
            self.assertEqual(len(a['active']),2)
        self.assertEqual(len(choose({},failed=True)['active']),3)
    def test_ab_then_c(self):
        s={'ideas':['A','B','C']}
        self.assertEqual(choose(s)['parked'],['C'])
        s['probe']=dict(sample='x',accept='y',reject='z')
        self.assertEqual(choose(s)['mode'],'test')
        self.assertEqual(choose(s,passed=True)['mode'],'stop')
        self.assertEqual(choose(s,passed=True,drift=True)['mode'],'reopen')
    def test_roles(self):
        s={'materials':{'list':dict(role='scope',use='index')}}
        self.assertEqual(choose(s,passed=True)['mode'],'hold')
        with self.assertRaises(ValueError):update(s,{'materials':{'list':dict(role='source',use='index')}})
        self.assertNotEqual(choose(update(s,dict(materials={'list':dict(role='scope',use='filter')})))['mode'],'hold')
    def test_strategy_reentry(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)
            def run(*args):
                subprocess.run([sys.executable,str(scripts/'strategy.py'),*args],cwd=d,check=True,capture_output=True)
            (d/'s.json').write_text('{"needs":["check"]}')
            run('--task','design','--scene','design','--confidence','high','--rationale','input','--cognition','s.json','--out','a.json')
            run('--contract','a.json','--scene','analysis','--confidence','high','--reason','recheck','--out','b.json')
            self.assertEqual(list(json.loads((d/'b.json').read_text('utf8'))['capabilities']['active']),['Consolidate'])
