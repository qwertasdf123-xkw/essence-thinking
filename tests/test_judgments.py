"""The same record can support different statements, with different limits."""
from pathlib import Path
import json,runpy,subprocess,sys,tempfile,unittest

ROOT=Path(__file__).resolve().parents[1]
strategy=runpy.run_path(str(ROOT/'essence-thinking/plugins/task-strategy/scripts/strategy.py'))
check=strategy['check_judgment']

class Judgments(unittest.TestCase):
    def setUp(self):
        self.fact=dict(kind='fact',claim='A 构建用时八分钟',basis='observation',scope='A 这次构建',
                       source='record.md',quote='构建用时八分钟',conflict=False)
    def test_observation(self):
        self.assertEqual(check(self.fact),[])
    def test_more_samples_do_not_create_a_norm(self):
        self.assertTrue(check(dict(self.fact,kind='norm',authority='100 次测量')))
    def test_rule_needs_authority_and_scope(self):
        norm=dict(self.fact,kind='norm',basis='requirement',claim='须在十分钟内完成',quote='须在十分钟内完成')
        self.assertTrue(check(norm))
        norm['authority']='发布委员会'
        self.assertEqual(check(norm),[])
        self.assertTrue(check(dict(norm,scope='')))
    def test_proposal_is_not_approval(self):
        d=dict(self.fact,kind='decision',basis='proposal',authority='团队',claim='使用方案 B')
        self.assertTrue(check(d))
        self.assertFalse(check(dict(d,basis='approval')))
    def test_alternative_needs_discriminating_test(self):
        row=dict(self.fact,kind='inference',claim='慢可能因缓存未命中',alternative='磁盘拥塞')
        self.assertTrue(check(row))
        self.assertFalse(check(dict(row,test='固定磁盘负载，比较冷暖启动')))
        self.assertTrue(check(dict(row,test='重跑',alternative=row['claim'])))
    def test_unresolved_conflict(self):
        for v in [None,True,0,'false']:
            self.assertTrue(check(dict(self.fact,conflict=v)))
    def test_cannot_attach_different_claim(self):
        c=dict(revision=1,context_items={'g':dict(kind='goal',anchor='g1'),
              'u':dict(kind='use',level='job',roles=['report'])})
        r=dict(claim='每次都能达标',use='u',level='job',conflict=False,
               checks={'g':dict(anchor='g1',basis='sample',**{'pass':True})},
               evidence=[dict(role='report',anchor='x',basis='sample',level='job')],judgment=self.fact)
        self.assertIn('0:judgment-claim-mismatch',strategy['review_context'](c,[r])['issues'])
    def test_malformed(self):
        for x in [None,[],{'kind':[]},dict(self.fact,basis=['record'])]:
            self.assertTrue(check(x))

class Native(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=self.folder/'policy.md'
        self.path.write_text('课程组决议：先修课程为统计。','utf8')
        self.row=dict(kind='decision',basis='approval',claim='先修统计',authority='课程组',
                      source='policy.md',quote='先修课程为统计',scope='试点班',conflict=False)
        self.ev=dict(paths=['policy.md'],observed='已批准',locator='L1',independent='核对纪要',
                     mechanism='复读',boundary='试点班',counter_result='非全校',passed=True)
        self.call(dict(base=0,why='确认',rules=dict(goal='核对先修条件'),paths=['policy.md']))
    def call(self,e=None,fail=False):
        cmd=[sys.executable,'-I','-B','-S','-X','utf8',ROOT/'essence-watch/project.py']
        p=subprocess.run(cmd,input=json.dumps({'event':json.dumps(e)} if e else {}),
                         text=True,cwd=self.folder,encoding='utf8',capture_output=True)
        self.assertEqual(p.returncode!=0,fail,p.stdout+p.stderr)
        if not fail:return json.loads(p.stdout)
    def submit(self,**kw):
        return dict(base=1,why='核验',results=dict(delivery=dict(self.ev,judgments=[dict(self.row,**kw)])))
    def test_unseen_quote(self):
        self.call(self.submit(quote='免修'),True)
        self.assertEqual(self.call()['version'],1)
    def test_unverified_source(self):
        self.call(self.submit(source='different.md'),True)
    def test_invalid_basis(self):
        self.call(self.submit(basis='observation'),True)
    def test_recover_and_revoke(self):
        self.assertFalse(self.call(self.submit())['blocked'])
        self.assertEqual(self.call()['judgments'][0]['kind'],'decision')
        self.path.write_text('撤回先修条件','utf8')
        changed=self.call()
        self.assertNotIn('judgments',changed)
        self.assertTrue(changed['blocked'])
        self.assertIn('reviewHint',changed)
    def test_no_extra_fields_on_ordinary_path(self):
        r=self.call(dict(base=1,why='核验',results=dict(delivery=self.ev)))
        self.assertFalse(r['blocked'])
        self.assertNotIn('judgments',r)
        self.assertNotIn('reviewHint',r)
        self.assertNotIn('attention',r)

    def test_repeated_check_is_ephemeral(self):
        for field in ('observed','counter_result'):
            with self.subTest(field=field):
                base=self.call()['version']
                result=dict(self.ev,independent='  '+self.ev[field]+'  ')
                out=self.call(dict(base=base,why='复核',results=dict(delivery=result)))
                self.assertIn('描述相同',out['attention'])
                self.assertFalse(out['blocked'])
                self.assertNotIn('attention',self.call())
                self.assertNotIn('attention',json.loads((self.folder/'.essence/resume.json').read_text('utf8')))

    def test_copy_is_not_a_new_observation(self):
        copy=self.folder/'copy.md'
        copy.write_bytes(self.path.read_bytes())
        result=dict(self.ev,paths=['policy.md','copy.md'])
        out=self.call(dict(base=1,why='compare',results=dict(delivery=result)))
        self.assertIn('内容完全相同',out['attention'])
        self.assertFalse(out['blocked'])

    def test_distinct_sample_and_failed_trials(self):
        (self.folder/'client.md').write_text('不同来源的用户记录','utf8')
        result=dict(self.ev,paths=['policy.md','client.md'])
        self.assertNotIn('attention',self.call(dict(base=1,why='test',results=dict(delivery=result))))
        result.update(passed=False,independent=result['observed'])
        out=self.call(dict(base=2,why='retest',results=dict(delivery=result)))
        self.assertTrue(out['blocked'])
        self.assertNotIn('attention',out)

    def test_unsupported_promotion(self):
        (self.folder/'log.md').write_text('本次构建耗时8分钟','utf8')
        (self.folder/'doc.md').write_text('构建时限：8分钟','utf8')
        state=self.call(dict(base=1,why='trial',paths=['log.md']))
        self.assertIn('8分钟',state['evidenceBoundary'])
        event=dict(base=2,why='test',results=dict(delivery=dict(self.ev,paths=['log.md','doc.md'])))
        self.call(event,True)
        (self.folder/'doc.md').write_text('本次耗时8分钟。时限未知。','utf8')
        self.assertFalse(self.call(event)['blocked'])
    def test_negative_and_discarded_options(self):
        (self.folder/'log.md').write_text('实测8分钟','utf8')
        doc=self.folder/'doc.md'
        text='8分钟不得当作时限。8分钟一律表述为观察值。\n## Alternatives considered\n时限8分钟\n### details\n阈值8分钟\n'
        self.call(dict(base=1,why='trial',paths=['log.md']))
        event=dict(base=2,why='test',results=dict(delivery=dict(self.ev,paths=['log.md','doc.md'])))
        doc.write_text(text+'## 当前要求\n不得超过8分钟','utf8')
        self.call(event,True)
        doc.write_text(text+'。8分钟不构成通用阈值','utf8')
        self.assertFalse(self.call(event)['blocked'])
    def test_missing_authority_and_independent_clause(self):
        (self.folder/'log.md').write_text('实测8分钟','utf8')
        doc=self.folder/'doc.md'
        text='没有独立规则文件把8分钟定为构建时限'
        self.call(dict(base=1,why='trial',paths=['log.md']))
        event=dict(base=2,why='test',results=dict(delivery=dict(self.ev,paths=['log.md','doc.md'])))
        doc.write_text(text+'，但时限为8分钟','utf8')
        self.call(event,True)
        doc.write_text(text+'。8分钟不构成通用阈值','utf8')
        self.assertFalse(self.call(event)['blocked'])
    def test_longer_rule_does_not_leave_a_stale_mirror(self):
        mirror=self.folder/'.essence/wiki/design.md'
        rules=self.folder/'.essence/wiki/moc/rules.md'
        mirror.write_bytes(rules.read_bytes())
        self.call(dict(base=1,why='追加范围',rules=dict(goal='核对先修条件并标明适用范围')))
        self.assertEqual(mirror.read_bytes(),rules.read_bytes())
        self.assertFalse(self.call()['review'])
        with mirror.open('a',encoding='utf8') as f:
            f.write('\n核对先修条件\n')
        self.assertTrue(any('旧值待复核' in note for note in self.call()['review']))
    def measure_event(self,text):
        (self.folder/'log.md').write_text('本次构建耗时8分钟','utf8')
        (self.folder/'doc.md').write_text(text,'utf8')
        self.call(dict(base=1,why='trial',paths=['log.md']))
        return dict(base=2,why='test',results=dict(delivery=dict(self.ev,paths=['log.md','doc.md'])))
    def test_proximity_hint_ephemeral(self):
        event=self.measure_event('不把8分钟表述为规定阈值。实测8分钟与时限分列。')
        out=self.call(event)
        self.assertFalse(out['blocked'])
        self.assertIn('doc.md:1',out['attention'])
        self.assertNotIn('attention',self.call())
        for f in ['project.json','resume.json']:
            self.assertNotIn('attention',json.loads((self.folder/'.essence'/f).read_text('utf8')))
    def test_hint_cannot_mask_stronger_evidence(self):
        event=self.measure_event('实测8分钟与时限分列。\n|构建时限|8分钟|')
        self.call(event,True)
        self.assertEqual(self.call()['version'],2)
    def test_unrelated_measurement_no_extra_step(self):
        out=self.call(self.measure_event('构建耗时8分钟。'))
        self.assertFalse(out['blocked'])
        self.assertNotIn('attention',out)
    def test_valid_rule(self):
        (self.folder/'log.md').write_text('实测20件','utf8')
        (self.folder/'standard.md').write_text('生产线每批上限20件','utf8')
        (self.folder/'doc.md').write_text('上限20件','utf8')
        self.call(dict(base=1,why='trial',paths=['log.md','standard.md']))
        event=dict(base=2,why='test',results=dict(delivery=dict(self.ev,paths=['log.md','doc.md','standard.md'])))
        self.assertFalse(self.call(event)['blocked'])
    def test_updated_source(self):
        (self.folder/'policy.md').write_text('Measured 45 seconds','utf8')
        (self.folder/'doc.md').write_text('Deadline 45 seconds','utf8')
        self.call(dict(base=1,why='test',results=dict(delivery=dict(self.ev,paths=['policy.md','doc.md']))),True)

class Reference(unittest.TestCase):
    def test_published_example(self):
        guide=(ROOT/'essence-thinking/references/judgments.md').read_text('utf8')
        self.assertTrue(guide.startswith('# 结论成立的条件'))
        example=json.loads(guide.split('~~~json')[1].split('~~~')[0])
        self.assertEqual(check(example[0]),[])
        self.assertIn('## 已登记资料',guide)
