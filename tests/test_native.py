from pathlib import Path
import tempfile,unittest,json,sys,subprocess,shutil
host=Path(__file__).resolve().parents[1]/'essence-watch/project.py'
class Native(unittest.TestCase):
 def setUp(self):
    tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
    self.d=Path(tmp.name);self.b=self.d/'.essence'
    (self.d/'a').write_text('15')
    self.call(0,rules={'goal':'整合','format':'两份含索引'},paths=['a'],next='核对依据')
 def call(self,base=None,fail=False,**kw):
    req={} if base is None else {'event':json.dumps(dict(base=base,why='用户确认',**kw))}
    r=subprocess.run([sys.executable,'-I','-S','-B','-X','utf8',str(host)],cwd=self.d,input=json.dumps(req),capture_output=True,encoding='utf8')
    self.assertEqual(r.returncode!=0,fail,r.stdout+r.stderr)
    if not fail:return json.loads(r.stdout)
 def test_repair(self):
    (self.b/'wiki/moc/now.md').unlink()
    (self.b/'resume.json').unlink()
    self.assertEqual(self.call()['next'],'核对依据')
    self.assertTrue((self.b/'wiki/moc/now.md').exists())
 def test_restore_does_not_reuse_optional_check_for_required_evidence(self):
    q=dict(question='can run?',source='a',revision='v1',yes='run',no='repair',
           required=False,checked=True)
    self.call(1,cognition=dict(needs=['facts'],inquiry=q))
    self.assertNotIn('Explore',self.call()['route']['active'])
    self.call(2,cognition=dict(inquiry=dict(q,required=True,checked=False)))
    resumed=self.call()
    self.assertEqual(resumed['route']['mode'],'clarify')
    self.assertIn('Explore',resumed['route']['active'])
    self.assertTrue(resumed['blocked'])
 def test_explicit_recheck_reopens_once_across_processes(self):
    q=dict(question='can run?',source='a',revision='v1',yes='run',no='repair',
           required=False,checked=True)
    self.call(1,cognition=dict(needs=[],inquiry=q))
    self.call(2,cognition=dict(recheck=True))
    self.assertEqual(self.call()['route']['mode'],'clarify')
    self.call(3,cognition=dict(needs=[],inquiry=dict(q,required=True)))
    state=self.call()
    self.assertNotIn('recheck',state['cognition'])
    self.assertNotIn('Explore',state['route']['active'])
 def test_update(self):
    p=self.b/'wiki/topic.md';shutil.copy(self.b/'wiki/moc/rules.md',p)
    self.call(1,rules={'format':'三份另附索引'})
    self.assertNotIn('两份',p.read_text('utf8'))
    self.assertIn('三份',p.read_text('utf8'))
    self.assertIn('两份',(self.b/'wiki/moc/changes.md').read_text('utf8'))
 def test_manual(self):
    p=self.b/'wiki/topic.md';p.write_text((self.b/'wiki/moc/rules.md').read_text('utf8').replace('两份','手改'),'utf8')
    self.assertTrue(self.call(1,rules={'format':'三份'})['review'])
    self.assertIn('手改',p.read_text('utf8'))
 def test_reference(self):
    (self.b/'wiki/manual.md').write_text('要求两份含索引。','utf8')
    self.assertTrue(self.call(1,rules={'format':'三份'})['review'])
 def test_refresh_is_idempotent_and_paths_cannot_confirm(self):
    ev=dict(paths=['a'],locator='line1',observed='15',counter_result='not 22',independent='original',mechanism='fixture',boundary='test',passed=True)
    self.assertFalse(self.call(1,results={'delivery':ev})['blocked'])
    def stamp():
        return {p:p.stat().st_mtime_ns for p in self.b.rglob('*') if p.is_file() and p.name!='state.lock'}
    old=stamp()
    self.call()
    self.assertEqual(old,stamp())
    (self.d/'a').write_text('22')
    out=self.call(2,paths=['a'])
    self.assertTrue(out['blocked'])
    self.assertEqual(out['changed'],['a'])
    self.assertEqual(out['recheck']['delivery'],'依据内容已变')
    (self.d/'a').unlink()
    self.assertIn('未知',self.call()['recheck']['delivery'])
    (self.d/'a').write_text('22')
    self.assertFalse(self.call(3,results={'delivery':dict(ev,observed='22',counter_result='not 15')})['blocked'])
    self.assertIn('要求',self.call(4,rules={'format':'short'})['recheck']['delivery'])
 def test_drift(self):
    (self.d/'a').write_text('22')
    self.assertEqual(self.call()['changed'],['a'])
 def test_version(self):
    self.call(0,True,rules={'format':'旧'})
    self.assertEqual(self.call()['version'],1)
 def test_escape(self):
    self.call(1,True,paths=['../secret'])
 def test_recheck(self):
    ev=dict(paths=['a'],locator='line1',observed='15',counter_result='not 22',independent='original',mechanism='fixture',boundary='test',passed=True)
    self.assertEqual(self.call(1,results={'delivery':ev})['tests']['delivery'],'已核验')
    self.assertNotEqual(self.call(2,rules={'format':'三份'})['tests']['delivery'],'已核验')

 def test_reverify_without_rewriting_rules(self):
    (self.d/'b').write_text('artifact')
    ev=dict(paths=['a','b'],locator='L1',observed='15',counter_result='not 22',independent='original',mechanism='check',boundary='test',passed=True)
    original=self.call(1,results={'delivery':ev})
    again=self.call(2,results={'delivery':dict(ev,paths=['b'],independent='second check')})
    self.assertFalse(again['blocked'])
    self.assertEqual(again['rules'],original['rules'])
    self.assertEqual(again['trackedPaths'],['a'])
    (self.d/'a').write_text('22')
    self.assertEqual(self.call()['tests']['delivery'],'依据变化，重验')
 def test_counterexample_can_reopen_verified_result(self):
    ev=dict(paths=['a'],locator='L1',observed='15',counter_result='not 22',independent='original',mechanism='check',boundary='test',passed=True)
    self.call(1,results={'delivery':ev})
    again=self.call(2,results={'delivery':dict(ev,passed=False,counter_result='new counterexample')})
    self.assertTrue(again['blocked'])
    self.assertEqual(again['route']['mode'],'reopen')
 def test_readonly_pilot_recovery(self):
    loop=dict(sample='x',methods=['test'],choice='test',why='reason',accept='ok',reject='bad')
    self.call(1,loop=loop)
    self.call(2,True,rules={'pilot':'x'})
    self.assertEqual(self.call(2,rules={'format':'new'},paths=[])['loopToReview'],loop)
 def test_move(self):
    (self.d/'a').rename(self.d/'b')
    self.assertEqual(self.call()['changed'],['a'])
    self.assertFalse(self.call(1,paths=['b'],retirePaths=['a'])['changed'])
    self.assertIn('停止跟踪',(self.b/'wiki/moc/changes.md').read_text('utf8'))
 def test_verified_refresh(self):
    (self.d/'a').write_text('22')
    ev=dict(paths=['a'],locator='L1',observed='22',counter_result='not 15',independent='original',mechanism='fixture',boundary='test',passed=True)
    result=self.call(1,results={'delivery':ev})
    self.assertFalse(result['blocked'])
    self.assertFalse(result['changed'])
    (self.d/'a').write_text('23')
    self.assertTrue(self.call()['blocked'])
 def test_empty_event(self):
    self.call(1,True)
 def test_retire_untracked(self):
    self.call(1,True,paths=['a'],retirePaths=['untracked'])
 def test_path_objects(self):
    (self.d/'a').rename(self.d/'new')
    state=self.call(1,paths=['a','new'],retirePaths=[{'path':'a'}])
    self.assertEqual(state['changed'],[])
 def test_method_revision(self):
    loop=dict(sample='one request',methods=['trace','guess'],choice='trace',why='testable',accept='receipt',reject='no trace')
    self.call(1,loop=loop)
    self.assertTrue(self.call(2,rules={'format':'new'})['loopReview'])
    self.assertFalse(self.call(3,loop=loop)['loopReview'])
 def test_complete_mirror_and_partial_reference(self):
    rules=self.b/'wiki/moc/rules.md'
    copy=self.b/'wiki/copy.md'
    part=self.b/'wiki/subset.md'
    shutil.copy(rules,copy)
    part.write_text(rules.read_text('utf8').splitlines()[-1],'utf8')
    self.call(1,rules={'format':'four','extra':'new rule'})
    self.assertEqual(copy.read_bytes(),rules.read_bytes())
    self.assertNotIn('new rule',part.read_text('utf8'))
    self.assertIn('four',part.read_text('utf8'))
 def test_archive(self):
    p=self.b/'wiki/archive';p.mkdir()
    f=p/'old.md';shutil.copy(self.b/'wiki/moc/rules.md',f)
    self.call(1,rules={'format':'new'})
    self.assertIn('两份',f.read_text('utf8'))
 def test_legacy(self):
    old=self.d/'old/.essence';old.mkdir(parents=True)
    f=old/'patterns.md';f.write_text('### 同源合并\n- 状态：active\n- 本质：同源证据','utf8')
    prior=f.read_bytes()
    command=[sys.executable,'-I','-B',str(host.with_name('legacy.py')),'--workspace',str(self.d),'--source',str(old)]
    index=self.b/'legacy-index.json'
    for flags in [[],['--apply'],['--apply'],['--rollback']]:
        self.assertEqual(subprocess.run(command+flags,capture_output=True).returncode,0)
        self.assertEqual(f.read_bytes(),prior)
        self.assertEqual(index.exists(),flags==['--apply'])
    self.assertTrue(index.with_suffix('.disabled').exists())
 def test_roles_gate_and_resume(self):
    e=dict(paths=['a'],locator='L1',observed='15',counter_result='not 22',independent='source',mechanism='fixture',boundary='test',passed=True)
    self.call(1,cognition={'materials':{'manifest':{'role':'scope','use':'index'}}})
    self.assertEqual(self.call()['route']['mode'],'hold')
    self.call(2,True,results={'delivery':e})
    self.call(2,cognition={'materials':{'manifest':{'role':'scope','use':'filter'}},'needs':['retain']})
    self.assertEqual(self.call(3,results={'delivery':e})['route']['mode'],'candidate')
    self.assertEqual(self.call(4,cognition={'needs':[]})['route']['mode'],'stop')
    new=self.call(5,cognition={'materials':{'manifest':{'role':'source','use':'index','basis':'新授权'}}})
    self.assertTrue(new['blocked'])
    self.assertEqual(new['route']['mode'],'reopen')
 def test_repeated_failure_and_changed_evidence(self):
    e=dict(paths=['a'],locator='L1',observed='15',counter_result='not 22',independent='source',mechanism='fixture',boundary='test',passed=False)
    self.assertEqual(self.call(1,results={'delivery':e})['route']['mode'],'reopen')
    self.assertEqual(self.call(2,results={'delivery':e})['route']['mode'],'pause')
    (self.d/'a').write_text('22')
    self.assertEqual(self.call()['route']['mode'],'reopen')
 def test_restore_alternatives(self):
    self.call(1,cognition={'ideas':['A','B','C'],'practice':'dev'})
    self.assertEqual(self.call()['route']['parked'],['C'])
    a=self.call(2,cognition={'probe':{'sample':'case','accept':'x','reject':'y'}})
    self.assertEqual(a['route']['mode'],'test')
    self.assertIn('测试',a['route']['practice'])
    self.assertEqual(self.call()['cognition']['ideas'],['A','B','C'])
