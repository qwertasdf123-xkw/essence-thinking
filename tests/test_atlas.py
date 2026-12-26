import json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'studio'))
from server import perform
from drawing import box

class Atlas(unittest.TestCase):
    def setUp(self):
        sandbox=tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root=Path(sandbox.name).resolve()

    def view(self):
        return perform(self.root,'read',{'view':'evolution'},agent=True)

    def test_review_and_access(self):
        self.assertEqual(len(self.view()['nodes']),15)
        event=dict(op='observe',node='judge',kind='失效',title='check rejected valid input',reason='control A')
        def send(ver,op):
            return perform(self.root,'patch',dict(view='evolution',revision=ver,operations=[op]),agent=True)
        send(0,event)
        self.assertEqual(send(1,event)['revision'],1)
        self.assertEqual(len(self.view()['events']),1)
        with self.assertRaises(ValueError):send(0,event)
        key=next(iter(self.view()['events']))
        review=dict(op='review',id=key,status='已确认',reason='new evidence')
        with self.assertRaises(ValueError):send(1,review)
        info=perform(self.root,'evolution',dict(revision=1,operations=[review]))
        self.assertEqual(info['reviews'][key]['status'],'已确认')
        change=dict(op='upsert',id='judge',node=dict(info['nodes']['judge'],title='proposal'),reason='demo')
        send(2,change)
        self.assertNotEqual(self.view()['nodes']['judge']['title'],'proposal')
        self.assertEqual(perform(self.root,'read',{})['elements'],[])
        perform(self.root,'permission',dict(mode='read',previous='write'))
        with self.assertRaises(ValueError):send(3,event)
        self.assertEqual(self.view()['revision'],3)
        perform(self.root,'permission',dict(mode='off',previous='read'))
        with self.assertRaises(ValueError):self.view()

    def test_reconcile(self):
        def run(e):
            r=subprocess.run([sys.executable,'-ISB','-X','utf8',ROOT/'essence-watch/project.py'],cwd=self.root,
                input=json.dumps(e),text=True,encoding='utf8',check=True,capture_output=True)
        (self.root/'a').write_text('A')
        run(dict(event=json.dumps(dict(base=0,rules=dict(goal='map'),paths=['a'],why='test'))))
        run(dict(hold='a'*24))
        self.assertEqual(self.view()['projectState']['goal'],'map')
        self.assertIn('state',[e['node'] for e in self.view()['events'].values()])
        (self.root/'a').write_text('B')
        run({})
        self.assertIn('sync',[e['node'] for e in self.view()['events'].values()])
        (self.root/'.essence/project.json').unlink()
        self.assertEqual(self.view()['projectState'],{})

    def test_diagram_undo(self):
        perform(self.root,'patch',dict(revision=0,operations=[dict(op='upsert',id='human',text='keep')]))
        op=dict(op='diagram',nodes=[dict(id=k,text=k) for k in 'abc'],edges=[{'from':'a','to':'b'},{'from':'a','to':'c'}])
        perform(self.root,'patch',dict(revision=1,operations=[op]),agent=True)
        data=perform(self.root,'read',{})
        boxes=[box(e) for e in data['elements'] if e['type']=='rectangle']
        self.assertEqual(len(boxes),4)
        for i,(x,y,r,b) in enumerate(boxes):
            for u,v,s,t in boxes[i+1:]:self.assertTrue(r<=u or s<=x or b<=v or t<=y)
        perform(self.root,'undo',dict(revision=2))
        self.assertEqual(len(perform(self.root,'read',{})['elements']),2)
        with self.assertRaises(ValueError):perform(self.root,'undo',dict(revision=3))
