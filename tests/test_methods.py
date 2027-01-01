import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
plugins=Path(__file__).resolve().parents[1]/'essence-thinking/plugins'
sys.path[:0]=[str(plugins/p/'scripts') for p in ('router-scan','task-strategy')]
from cognition import choose,update
import methods as m

class Decisions(unittest.TestCase):
    def setUp(self):
        self.q=dict(question='supported?',source='doc',revision='2',yes='stream',no='batch',required=True,checked=False)
        self.s=dict(needs=['facts'],inquiry=self.q)
    def test_repeated_read_and_new_revision(self):
        self.assertEqual(choose(self.s)['mode'],'clarify')
        state=update(self.s,{'inquiry':dict(self.q,checked=True)})
        self.assertEqual(choose(update(state,self.s))['mode'],'pause')
        self.assertEqual(choose(update(state,{'inquiry':dict(self.q,revision='3')}))['mode'],'clarify')
    def test_checked_is_scoped_to_the_decision(self):
        optional=dict(self.q,required=False,checked=True)
        state=update(self.s,{'inquiry':optional})
        for change in ({'yes':'deploy'},{'no':'wait'},{'required':True}):
            with self.subTest(change=change):
                new=update(state,{'inquiry':dict(optional,checked=False,**change)})
                self.assertEqual(choose(new)['mode'],'clarify')
                self.assertFalse(new['inquiry']['checked'])
        self.assertTrue(state['inquiry']['checked'])
        repeated=update(state,{'inquiry':dict(optional,checked=False,yes=' stream ')})
        self.assertNotIn('Explore',choose(repeated)['active'])

    def test_only_related_material_changes_reopen_a_lookup(self):
        ref=dict(role='reference',use='compare')
        state=update(self.s,dict(inquiry=dict(self.q,checked=True),materials={'doc':ref}))
        other=update(state,dict(materials={'other':ref}))
        self.assertEqual(choose(other)['mode'],'pause')
        new=update(other,dict(materials={'doc':dict(role='test',use='validate')}))
        self.assertEqual(choose(new)['mode'],'clarify')
        self.assertTrue(other['inquiry']['checked'])
        self.assertEqual(choose(update(new,dict(inquiry=dict(self.q,checked=True))))['mode'],'pause')
    def test_optional_probe(self):
        self.s['probe']=dict(sample='x',accept='ok',reject='fail')
        self.assertEqual(choose(self.s)['mode'],'clarify')
        self.q['required']=False
        self.assertEqual(choose(self.s)['mode'],'test')
        self.assertEqual(choose(self.s,drift=True)['mode'],'reopen')

    def test_explicit_recheck_is_consumed_once_even_with_a_probe(self):
        old=dict(needs=[],inquiry=dict(self.q,required=False,checked=True),
                 probe=dict(sample='x',accept='ok',reject='fail'))
        new=update(old,dict(recheck=True))
        self.assertNotIn('recheck',new)
        self.assertEqual(choose(new)['mode'],'clarify')
        self.assertTrue(new['inquiry']['required'])
        self.assertFalse(new['inquiry']['checked'])
        done=update(new,dict(inquiry=dict(new['inquiry'],checked=True),needs=[]))
        self.assertEqual(choose(done)['mode'],'test')
        self.assertEqual(old['needs'],[])
        with self.assertRaises(ValueError):update({},dict(recheck=True))
        with self.assertRaises(ValueError):update(old,dict(recheck='false'))
    def test_park_same_decision(self):
        self.q.update(required=False,no=' stream ')
        self.s.update(needs=['facts','alternative','design'],ideas=['environment','severity'])
        r=choose(self.s)
        self.assertEqual(set(r['active']),{'Network'})
        self.assertEqual(r['parked'],self.s['ideas'])
        self.assertEqual(choose(self.s,failed=True)['mode'],'reopen')
        self.assertEqual(choose(self.s,passed=True)['mode'],'stop')
        self.q.update(required=True)
        self.assertEqual(choose(self.s)['mode'],'clarify')
    def test_resume_on_new_decision(self):
        self.q.update(required=False,no='stream')
        self.s.update(needs=['alternative'],ideas=['x','y'])
        self.assertEqual(set(choose(self.s)['active']),{'Consolidate'})
        self.q.update(no='batch')
        self.assertEqual(choose(self.s)['mode'],'compare')
        self.q.update(no='stream')
        self.s['probe']=dict(sample='x',accept='ok',reject='fail')
        self.assertEqual(choose(self.s)['mode'],'test')
    def test_same_outcome(self):
        self.q.update(required=False,no='stream')
        self.assertNotIn('Explore',choose(self.s)['active'])
    def test_invalid(self):
        self.q.update(required='false')
        with self.assertRaises(ValueError):choose(self.s)

class Discovery(unittest.TestCase):
    def setUp(self):
        self.r={'need':['checked'],'have':['input'],'available':[
            dict(id='test',requires=['page'],provides=['checked']),
            dict(id='make',requires=['input'],provides=['page'])]}
    def test_skip(self):
        with patch.object(m,'local',side_effect=AssertionError),patch.object(m,'proxy_search',side_effect=AssertionError),patch.object(m.shutil,'which',side_effect=AssertionError):
            self.assertEqual(m.discover(self.r,['unused'],'ignored')['steps'],['make','test'])
    def test_replace(self):
        self.r['have']=['page']
        self.r['available'][0]['id']='replacement'
        self.assertEqual(m.plan(self.r)['steps'],['replacement'])
        self.r['have']=['checked']
        self.assertEqual(m.plan(self.r)['status'],'verify')
        self.assertFalse(m.plan(self.r)['verified'])
    def test_shortest(self):
        self.r['available'].append(dict(id='one',provides=['checked']))
        self.assertEqual(m.plan(self.r)['steps'],['one'])
    def test_cycle(self):
        self.r['available'][1]['requires']=['checked']
        self.assertEqual(m.plan(self.r)['status'],'gap')
    def test_budget(self):
        r=dict(need=[str(i) for i in range(11)],available=[dict(id=str(i),provides=[str(i)]) for i in range(11)])
        self.assertEqual(m.plan(r)['status'],'limit')
    def test_catalog(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m,'proxy_search',side_effect=AssertionError):
            root=Path(d).resolve()
            r={'need':['browser'],'github':'never'}
            self.assertEqual(m.discover(r,[root])['local'],'empty')
            f=root/'web';f.mkdir()
            (f/'SKILL.md').write_text('---\nname: web\ndescription: Browser\n---\nprivate body','utf8')
            self.assertEqual(m.discover(r,[root],'no')['candidates'],['web'])
            self.assertEqual(m.discover({'need':['private']},[root])['local'],'empty')
            self.assertEqual(m.discover(r,[root/'absent'])['local'],'partial')
    def test_proxy_missing(self):
        with patch.dict(m.os.environ,{},clear=True),patch.object(m.http.client,'HTTPSConnection',side_effect=AssertionError):
            self.assertEqual(m.proxy_search('test')['status'],'proxy_missing')
            m.os.environ['HTTPS_PROXY']='http://user:secret@proxy:9080'
            self.assertEqual(m.proxy_search('test'),{'status':'host_required'})
    def test_no_fallback(self):
        with patch.dict(m.os.environ,HTTPS_PROXY='http://proxy.invalid:8080'),patch.object(m.http.client,'HTTPSConnection') as h:
            c=h.return_value
            r=c.getresponse.return_value
            for status,expected in [(401,'auth_required'),(403,'restricted'),(302,'unavailable'),(429,'rate_limited')]:
                r.status=status
                self.assertEqual(m.proxy_search('public')['status'],expected)
            self.assertEqual(h.call_count,4)
            h.assert_called_with('proxy.invalid',8080,timeout=5)
            c.set_tunnel.assert_called_with('api.github.com',443)
            r.status=200
            r.read.return_value=b'{"incomplete_results":false,"items":[]}'
            self.assertEqual(m.discover({'need':['private']},public_query='public')['github']['status'],'empty')
            self.assertNotIn('private',str(c.request.call_args))
            r.read.return_value=b'{"incomplete_results":true,"items":[]}'
            self.assertEqual(m.proxy_search('x')['status'],'incomplete')
            c.request.side_effect=TimeoutError()
            self.assertEqual(m.proxy_search('x')['status'],'unavailable')
