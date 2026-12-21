from pathlib import Path
import json,runpy,tempfile,unittest,sys
repair=runpy.run_path(str(Path(__file__).resolve().parents[1]/'essence-watch/repair_session.py'))['repair']

class Recovery(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p=Path(d.name)/'session.v4.jsonl'
        self.q=self.p.with_name('copy.jsonl')
        self.header={'type':'session','id':'sample','version':4}
        self.msg={'role':'user','source':{'kind':'essence-watch'},'content':[{'type':'text','text':'恢复'}]}
        self.rows=[self.header]+[dict(type='user/message',seq=i,data=dict(self.msg,**extra)) for i,extra in enumerate([{},dict(id='saved'),dict(id='')])]
    def dump(self):
        b=b''.join((json.dumps(x)+'\n').encode() for x in self.rows)
        self.p.write_bytes(b)
        return b
    def test_preview_copy_and_idempotence(self):
        b=self.dump()
        self.assertEqual(repair(self.p),[0,2])
        self.assertEqual(repair(self.p,self.q),[0,2])
        self.assertEqual(b,self.p.read_bytes())
        self.assertEqual(repair(self.q),[])
        data=list(map(json.loads,self.q.read_bytes().splitlines()))
        self.assertEqual(len({x['data']['id'] for x in data[1:]}),3)
        for i in (1,3):
            data[i]['data'].pop('id')
        self.rows[3]['data'].pop('id')
        self.assertEqual(data,self.rows)
    def test_unowned_message(self):
        self.rows[3]['data']['source']={'kind':'user'}
        self.dump()
        with self.assertRaises(ValueError):repair(self.p,self.q)
        self.assertFalse(self.q.exists())
    def test_no_overwrite(self):
        self.dump()
        self.q.write_bytes(b'existing')
        for dest in (self.p,self.q):
            with self.assertRaises(FileExistsError):repair(self.p,dest)
        self.assertEqual(self.q.read_bytes(),b'existing')
    def test_truncated(self):
        self.p.write_bytes(self.dump()[:-1])
        with self.assertRaises(ValueError):repair(self.p,self.q)
        self.assertFalse(self.q.exists())
    @unittest.skipUnless(sys.version_info>=(3,14),'stdlib Zstd')
    def test_zstd_multiframe(self):
        from compression import zstd
        src=self.p.with_suffix('.jsonl.zstd')
        dest=self.q.with_suffix('.jsonl.zstd')
        b=b''.join(zstd.compress(l) for l in self.dump().splitlines(True))
        src.write_bytes(b)
        self.assertEqual(repair(src,dest),[0,2])
        self.assertEqual(repair(dest),[])
        self.assertEqual(src.read_bytes(),b)
        src.write_bytes(b[:-1])
        with self.assertRaises((EOFError,ValueError,zstd.ZstdError)):repair(src)
