import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/"essence-thinking"
S=ROOT/"plugins/task-strategy/scripts"
def test_item(name,deps,final=False):
    return dict(kind="test",anchor=name,text=name,probe="read",expected="works",reject="false pass",depends=deps,final=final)

class Project(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)
        self.project=self.p/".essence/project.json"
        self.route=self.p/"route.json"
        self.initial=dict(g=dict(kind="goal",anchor="u1",text="test"),c=dict(kind="constraint",anchor="u2",text="limit"),
            a=test_item("a",["c"]),b=test_item("b",[]),end=test_item("end",["a","b"],True))
        for k in ("a","b","end"):
            (self.p/k).write_text(k)
    def cli(self,*args,code=0,script=S/"board.py"):
        r=subprocess.run([sys.executable,"-B","-X","utf8",str(script),*map(str,args)],capture_output=True,encoding="utf8")
        self.assertEqual(r.returncode,code,r.stderr+r.stdout)
        return r.stdout
    def call(self,event=None,*args,code=0):
        if event:
            f=self.p/"event.json"
            f.write_text(json.dumps(dict(why="update",**event)),encoding="utf8")
            args=("--event",f,*args)
        return self.cli("--workspace",self.p,*args,code=code)
    def start(self):
        return self.call(dict(base=0,delta=self.initial))
    def result(self,k):
        return dict(paths=[k],mechanism="step",boundary="scope",observed="actual",independent="review",counter_result="rejected",locator="L1",passed=True)
    def complete(self):
        self.start()
        self.call(dict(base=1,results={k:self.result(k) for k in "ab"}))
        self.call(dict(base=2,results={"end":self.result("end")}),"--check")
    def test_drift(self):
        self.complete()
        (self.p/"a").write_text("changed")
        out=self.call(None,"--check",code=1)
        self.assertIn("a · a ｜ 依据变化",out)
        self.assertIn("b · b ｜ 已核验",out)
        self.assertIn("end · end ｜ 前提未满足",out)
    def test_constraint(self):
        self.complete()
        out=self.call(dict(base=3,delta={"c":dict(self.initial["c"],anchor="u4",text="new",replaces="u2",reason="user")}))
        self.assertIn("a · a ｜ 依据变化",out)
        self.assertIn("b · b ｜ 已核验",out)
    def test_goal(self):
        self.complete()
        out=self.call(dict(base=3,delta={"g":dict(self.initial["g"],anchor="u4",text="new",replaces="u1",reason="goal")}))
        self.assertIn("b · b ｜ 依据变化",out)
    def test_early(self):
        self.start()
        self.call(dict(base=1,results={"end":self.result("end")}),code=2)
    def test_stale_writer(self):
        self.start()
        self.call(dict(base=0,delta=self.initial),code=2)
    def test_no_standard(self):
        del self.initial["a"]["reject"]
        self.assertIn("标准未定",self.start())
    def test_missing_constraint(self):
        self.initial["a"]["depends"]=[]
        self.assertIn("约束未分配",self.start())
    def test_hypothesis(self):
        self.initial["c"]["kind"]="assumption"
        self.assertIn("前提未满足 c",self.start())
    def test_cycle(self):
        self.initial["a"]["depends"].append("end")
        self.call(dict(base=0,delta=self.initial),code=2)
    def test_weak(self):
        self.start()
        self.call(dict(base=1,results={"a":dict(self.result("a"),independent="")}),code=2)
    def test_restore(self):
        self.start()
        self.assertIn("board.py",self.cli("--workspace",self.p,script=ROOT/"plugins/snapshot-restore/scripts/restore.py"))
    def test_stale_route(self):
        self.start()
        self.cli("--task","x","--scene","analysis","--confidence","high","--rationale","x","--project",self.project,"--out",self.route,script=S/"strategy.py")
        self.call(dict(base=1,results={"a":self.result("a")}))
        self.cli("--contract",self.route,"--project",self.project,"--review-claims",self.route,script=S/"strategy.py",code=2)
    def test_focus(self):
        self.start()
        self.assertNotIn("## b ·",self.call(None,"--focus","a"))
    def test_snapshot(self):
        f=self.p/".essence/wiki/snapshots/latest.md"
        f.parent.mkdir(parents=True)
        f.write_text("## 活跃主题\n- link-to-old-topic\n",encoding="utf8")
        self.cli("--workspace",self.p,"--task","demo",script=ROOT/"scripts/et_log.py")
        self.assertIn("link-to-old-topic",f.read_text(encoding="utf8"))
