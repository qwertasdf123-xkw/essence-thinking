import json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'studio'))
from workspaces import register,identity,binding,choose,migrate
from server import perform
from drawing import box

class Multi(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        self.a,self.b=[self.home/k/'demo' for k in ('a','b')]
        for root in (self.a,self.b):root.mkdir(parents=True)
        self.file=self.home/'binding.json'

    def call(self,tool,**args):
        msg=dict(jsonrpc='2.0',method='tools/call',id=7,params=dict(name='canvas_'+tool,arguments=args))
        r=subprocess.run([sys.executable,'-IB','-X','utf8',ROOT/'studio/server.py','--config',self.file,'--mcp'],
            input=json.dumps(msg)+'\n',capture_output=True,text=True,encoding='utf8',check=True)
        result=json.loads(r.stdout)['result']
        if result.get('isError'):return None
        return json.loads(result['content'][0]['text'])

    def test_same_name_and_revision(self):
        self.file.write_text(json.dumps(dict(root=str(self.a),port=9000,token='sample')))
        original=self.file.read_bytes()
        self.assertEqual(self.call('read')['revision'],0)
        register(self.file,self.b)
        register(self.file,self.b)
        self.assertEqual(self.file.with_suffix('.before-multi.json').read_bytes(),original)
        self.assertEqual(len(self.call('read')['workspaces']),2)
        with self.assertRaises(ValueError):choose(binding(self.file),cwd=self.a.parent)
        args=dict(revision=0,operations=[dict(id='x',op='upsert',text='A')])
        self.assertIsNone(self.call('patch',**args))
        self.assertIsNone(self.call('patch',workspace='unknown',**args))
        for i,p in enumerate([self.a,self.b]):
            args['operations'][0]['text']='AB'[i]
            self.assertEqual(self.call('patch',workspace=identity(p),**args)['revision'],1)
            self.assertIsNone(self.call('patch',workspace=identity(p),**args))
        for i,p in enumerate([self.a,self.b]):
            self.assertEqual(self.call('read',workspace=identity(p))['elements'][1]['text'],'AB'[i])

    def test_migrate(self):
        src=self.home/'shim.json'
        source=dict(elements=[dict(type='text',text='问',id='x',x=0,y=0,width=10,height=10)],revision=7)
        src.write_text(json.dumps(dict(scene=source)))
        old=src.read_bytes()
        migrate(self.a,src)
        self.assertFalse((self.a/'.essence-canvas').exists())
        migrate(self.a,src,True)
        migrate(self.a,src,True)
        self.assertEqual(src.read_bytes(),old)
        source['elements'][0]['text']='other'
        src.write_text(json.dumps(source))
        with self.assertRaises(ValueError):migrate(self.a,src,True)
        data=perform(self.a,'read',{})
        self.assertEqual((data['revision'],data['elements'][0]['text']),(7,'问'))
        src.write_text('raise Exception()')
        with self.assertRaises(ValueError):migrate(self.b,src,True)
        self.assertFalse((self.b/'.essence-canvas').exists())

    def test_labels_and_reflow(self):
        def update(rev,*ops):
            perform(self.a,'patch',dict(revision=rev,operations=list(ops)))
            return {v['id']:v for v in perform(self.a,'read',{})['elements']}
        d=update(0,dict(op='upsert',id='a',text='中文标签'),
            dict(op='upsert',id='b',type='diamond',label='确认',x=0,y=0),
            {'op':'upsert','id':'link','type':'arrow','from':'a','to':'b'})
        self.assertLess(box(d['a'])[3],box(d['b'])[1])
        label=d['a']['boundElements'][0]['id']
        self.assertEqual(d[label]['containerId'],'a')
        d=update(1,dict(op='upsert',id='a',text='改名'),dict(op='upsert',id='b',y=0))
        self.assertEqual(d[label]['text'],'改名')
        with self.assertRaises(ValueError):update(2,dict(op='arrange',ids=['a']))
        d=update(2,dict(op='arrange',ids=['a','b','link']))
        self.assertLess(box(d['a'])[3],box(d['b'])[1])
        self.assertEqual(d['link']['endBinding']['elementId'],'b')
        d=update(3,dict(op='remove',id='a'))
        self.assertNotIn(label,d)
        self.assertIsNone(d['link']['startBinding'])

    def test_authorized_wiki(self):
        wiki=self.home/'nested'/'docs'
        wiki.mkdir(parents=True)
        (wiki/'one.md').write_text('one')
        (wiki/'two.md').write_text('two')
        cmd=[sys.executable,'-IB',ROOT/'shared.py',self.a,'--wiki',wiki,'--take']
        subprocess.run([*cmd,'one.md','--apply'],check=True,capture_output=True)
        self.assertEqual([p.name for p in self.a.rglob('*.md')],['one.md'])
        for path in ['../docs/one.md','two.py']:
            self.assertNotEqual(subprocess.run([*cmd,path,'--apply'],capture_output=True).returncode,0)

    def test_workspace_agent_mode(self):
        for root in (self.a,self.b):register(self.file,root)
        a,b=map(identity,(self.a,self.b))
        patch=dict(revision=0,operations=[dict(id='x',op='upsert',text='sample')])
        perform(self.a,'permission',dict(previous='write',mode='read'))
        self.assertEqual(self.call('read',workspace=a)['revision'],0)
        self.assertIsNone(self.call('patch',workspace=a,**patch))
        self.assertEqual(self.call('patch',workspace=b,**patch)['revision'],1)
        with self.assertRaises(ValueError):perform(self.a,'permission',dict(previous='write',mode='off'))
        perform(self.a,'permission',dict(previous='read',mode='off'))
        self.assertIsNone(self.call('read',workspace=a))
        self.assertEqual(perform(self.a,'read',{})['revision'],0)
        perform(self.a,'permission',dict(previous='off',mode='write'))
        self.assertEqual(self.call('patch',workspace=a,**patch)['revision'],1)

    def test_archive_only_identified_skill_backups(self):
        import zipfile
        sys.path.insert(0,str(ROOT))
        from skill_store import collect
        for folder in ('.dsh','.agents'):
            host=self.a/folder
            p=host/('previous-'+'a'*32)
            p.mkdir(parents=True)
            (p/'SKILL.md').write_text('---\nname: essence-thinking\n---',encoding='utf8')
            (p/'VERSION').write_text('old')
            (host/'previous-private').mkdir()
            (host/'previous-private'/'notes').write_text('keep')
        collect(self.a)
        self.assertTrue(p.exists())
        collect(self.a,True)
        self.assertFalse(p.exists())
        self.assertEqual(len(list(self.a.rglob('notes'))),2)
        archives=list(self.a.rglob('*.zip'))
        self.assertEqual(len(archives),1)
        with zipfile.ZipFile(archives[0]) as z:self.assertEqual(z.read('VERSION'),b'old')

    def test_codex_locked_to_startup_directory(self):
        for root in (self.a,self.b):register(self.file,root)
        def run(root,action,**args):
            msg=dict(jsonrpc='2.0',method='tools/call',id=1,params=dict(name='canvas_'+action,arguments=args))
            r=subprocess.run([sys.executable,'-IB','-X','utf8',ROOT/'studio/server.py','--config',self.file,'--current-only','--mcp'],
                cwd=root,input=json.dumps(msg)+'\n',capture_output=True,text=True,encoding='utf8',check=True)
            return json.loads(r.stdout)['result']
        self.assertEqual(json.loads(run(self.a,'read')['content'][0]['text'])['workspace'],identity(self.a))
        self.assertTrue(run(self.a,'read',workspace=identity(self.b))['isError'])
        self.assertTrue(run(self.home,'read',workspace=identity(self.b))['isError'])
        patch=dict(workspace=identity(self.b),revision=0,operations=[dict(op='upsert',id='x',text='new')])
        self.assertTrue(run(self.a,'patch',**patch)['isError'])
        self.assertFalse((self.b/'.essence-canvas').exists())
        self.assertEqual(json.loads(run(self.b,'patch',**patch)['content'][0]['text'])['revision'],1)
