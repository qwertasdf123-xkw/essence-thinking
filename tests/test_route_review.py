from pathlib import Path
import sys,subprocess,json,tempfile,threading,unittest,importlib.util,urllib.request,urllib.error
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('panel',ROOT/'sidebar.py')
panel=importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)

class RouteReview(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.file=self.root/'sample.txt'
        self.file.write_text('one','utf8')
        self.rev=0
        self.step(rules={'goal':'verify route'})
    def step(self,fail=False,**kw):
        data={'event':json.dumps(dict(base=self.rev,why='sample',**kw))} if kw else {}
        p=subprocess.run([sys.executable,'-ISB','-X','utf8',ROOT/'essence-watch/project.py'],input=json.dumps(data),
             text=True,encoding='utf8',cwd=self.root,capture_output=True)
        self.assertEqual(bool(p.returncode),fail,p.stdout+p.stderr)
        if not fail:
            result=json.loads(p.stdout)
            self.rev=result['version']
            return result
    def run_pair(self,after=1,passed=False,expect='different',fail=False,measure='count'):
        return self.step(fail=fail,results={'delivery':dict(passed=passed,observed=str(after),locator='sample',
          paths=['sample.txt'],mechanism='check cache',independent='cold',boundary='demo',counter_result='control',
          contrast=dict(change='replace input',measure=measure,before=1,after=after,expect=expect))})
    def test_control(self):
        self.run_pair(passed=True,fail=True)
        self.assertEqual(self.step()['version'],1)
        self.assertEqual(self.run_pair(passed=True,expect='same')['route']['mode'],'stop')
    def test_recovery(self):
        self.assertEqual(self.run_pair()['routeReview']['status'],'reconsider')
        self.assertEqual(self.step()['routeReview']['status'],'reconsider')
        self.assertEqual(self.run_pair()['route']['mode'],'pause')
        cli=ROOT/'essence-thinking/plugins/task-strategy/scripts/board.py'
        result=json.loads(subprocess.check_output(
            [sys.executable,'-B','-X','utf8',cli,'--workspace',self.root,'--plan'],encoding='utf8'))
        self.assertEqual(result['ready'],[])
        self.assertIn('暂停',result['waiting']['delivery'])
        self.file.write_text('two','utf8')
        self.assertNotIn('routeReview',self.step())
        recovered=self.run_pair(2,True)
        self.assertNotIn('routeReview',recovered) # Prior sample was overwritten.
        self.run_pair()
        self.assertEqual(self.run_pair(2,True)['routeReview']['status'],'candidate')
        self.assertNotIn('recall',self.run_pair(measure='unrelated')['routeReview'])
        self.assertEqual(self.run_pair()['routeReview']['recall'],'check cache')
    def test_new_goal(self):
        self.run_pair()
        self.step(rules={'goal':'a different goal'})
        self.assertNotIn('routeReview',self.run_pair(2,True))
    def test_invalid_number(self):
        for val in [False,'value',float('inf'),None]:
            self.run_pair(val,fail=True)
    def test_server(self):
        server=panel.serve(self.root)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        def read(url):
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url,timeout=5) as f:return f.read()
        page=server.url
        self.assertIn('工作画布',read(page).decode())
        self.assertEqual(json.loads(read(page+'state'))['rev'],1)
        self.run_pair()
        a=json.loads(read(page+'state'))
        self.assertEqual(a['insight']['status'],'reconsider')
        self.assertEqual(a['rev'],2)
        self.assertNotIn('files',a['tests'][0])
        for url in [page+'../project.json',page+'project.json',page.split('/')[0]+'//'+server.authority+'/state']:
            with self.assertRaises(urllib.error.HTTPError) as ctx:read(url)
            ctx.exception.close()
        folder=self.root/'.essence'
        (folder/'resume.json').unlink()
        (folder/'kanban-view.json').write_text('{"revision":1}',encoding='utf8')
        self.assertIn('error',json.loads(read(page+'state')))



    def trial(self, sample, method, passed, valid=True, context='fixed', fail=False):
        return self.step(fail=fail,results={'delivery':dict(passed=passed,observed=sample+method,locator='sample',
          paths=['sample.txt'],mechanism='check',independent='cold',boundary='demo',counter_result='control',
          feedback=dict(context=context,method=method,baseline='A',sample=sample,valid=valid))})

    def test_stale_wins_are_not_reused(self):
        for i in ('1','2'):
            self.trial(i,'A',False)
            result=self.trial(i,'B',True)
        self.assertEqual(result['methodFeedback']['candidate'],'B')
        self.file.write_text('replaced','utf8')
        self.assertNotIn('methodFeedback',self.step())
        hint=self.trial('3','B',True)['methodFeedback']
        self.assertIsNone(hint['candidate'])
        self.assertEqual(hint['comparisons'][0]['wins'],0)

    def test_policy(self):
        self.trial('1','A',False)
        self.trial('1','B',True)
        a=self.trial('1','B',True)['methodFeedback']
        self.assertEqual(a['comparisons'][0]['wins'],1)
        self.assertIsNone(a['candidate'])
        self.trial('2','A',False)
        self.assertEqual(self.trial('2','B',True)['methodFeedback']['candidate'],'B')
        self.assertEqual(self.step()['methodFeedback']['candidate'],'B')
        self.trial('3','A',True)
        self.assertIsNone(self.trial('3','B',False)['methodFeedback']['candidate'])
        self.assertNotIn('methodFeedback',self.trial('4','A',True,False))
        self.assertIsNone(self.trial('2','B',True,context='changed')['methodFeedback']['candidate'])
        self.trial('4','B',True,valid=1,fail=True)
        self.file.write_text('new','utf8')
        self.assertNotIn('methodFeedback',self.step())

    def test_ties(self):
        for k,m in enumerate('ABC'):
            self.trial(str(k),m,True)
        self.assertIsNone(self.step()['methodFeedback']['candidate'])
        self.trial('1','A',True)
        self.assertEqual(self.step()['methodFeedback']['comparisons'][0]['ties'],1)
        self.trial('1','A',False)
        self.assertEqual(self.step()['methodFeedback']['comparisons'][0]['ties'],0)
