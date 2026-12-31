import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "essence-thinking/plugins/task-strategy/scripts/board.py"


class Boards(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.event = self.root / "event.json"
        self.evidence = self.root / "shared.txt"
        self.evidence.write_text("one")
        self.initial = dict(base=0, why="start", delta=dict(
            goal=dict(kind="goal", anchor="g", text="demo"),
            run=dict(kind="test", anchor="a", text="build", probe="test", expected="pass", reject="missing", depends=[]),
            end=dict(kind="test", anchor="b", text="review", probe="review", expected="ok", reject="missing", depends=["run"], final=True)))
        self.runtime = dict(models={"fast":["coding"], "deep":["reasoning"]}, tools=["exec_command","unknown"], remaining=[10,50])

    def cli(self, *args, event=None, code=0):
        if event:
            self.event.write_text(json.dumps(event), "utf8")
            args = (*args, "--event", self.event)
        p = subprocess.run([sys.executable,"-B","-X","utf8",TOOL,"--workspace",self.root,*args],
                           capture_output=True, encoding="utf8", input=json.dumps(self.runtime))
        self.assertEqual(p.returncode,code,p.stderr+p.stdout)
        return p.stdout

    def plan(self):
        return json.loads(self.cli("--board","alpha","--plan","--runtime","-"))

    def test_plan_follows_evidence_and_quota(self):
        self.cli("--board","alpha",event=self.initial)
        result = self.plan()
        self.assertEqual(list(result["waiting"]),["end"])
        self.assertEqual(result["ready"][0]["model"],"fast")
        self.assertEqual(result["ready"][0]["tools"],["exec_command"])
        self.runtime["remaining"] = [90,9]
        self.assertEqual(self.plan()["mode"],"wait")
        self.runtime["remaining"] = [90,10]
        record = dict(paths=["shared.txt"], locator="L1", mechanism="test", boundary="demo",
                      observed="ok", independent="oracle", counter_result="rejected", passed=True)
        self.cli("--board","alpha",event=dict(base=1,why="check",results={"run":record}))
        self.assertEqual(self.plan()["ready"][0]["model"],"deep")
        self.evidence.write_text("two")
        self.assertEqual(self.plan()["ready"][0]["abilities"],["Explore","Consolidate"])
        self.assertIn("end",self.plan()["waiting"])

    def test_same_root_same_revision_same_keys(self):
        self.cli(event=self.initial)
        default = self.root / ".essence/project.json"
        original = default.read_bytes()
        for name in ["alpha","beta"]:
            self.initial["delta"]["goal"]["text"] = name
            self.cli("--board",name,event=self.initial)
        self.assertEqual(json.loads(self.cli("--list-boards")),["default","alpha","beta"])
        self.cli("--refresh",code=2)
        self.cli("--board","alpha",event=self.initial,code=2)
        self.assertEqual(original,default.read_bytes())
        for name in ["alpha","beta"]:
            base=default.parent/"boards"/name
            self.assertIn(name,(base/"wiki/moc/now.md").read_text("utf8"))
            self.assertIn(name,self.cli("--board",name,"--recall","goal"))
            self.assertEqual(json.loads((base/"project.json").read_text("utf8"))["revision"],1)

    def test_read_only_check_respects_stale_wiki(self):
        self.cli("--board","alpha",event=self.initial)
        wiki=self.root/".essence/boards/alpha/wiki"
        page=wiki/"manual.md"
        page.write_text("<!-- essence-ref:goal@stale -->","utf8")
        before=(wiki.parent/"wiki-index.json").read_bytes()
        self.assertEqual(self.plan()["mode"],"review")
        self.assertIn("Wiki",self.cli("--board","alpha","--check",code=1))
        self.assertEqual(before,(wiki.parent/"wiki-index.json").read_bytes())

    def test_invalid_names_and_policy(self):
        for name in ("../x","..","A","aux","alpha/beta","c:","default.","x"*41):
            self.cli("--board",name,event=self.initial,code=2)
        self.assertFalse((self.root/".essence").exists())
        (self.root/".essence-scope.json").write_text("{}")
        self.cli("--board","a",event=self.initial,code=2)
        self.assertFalse((self.root/".essence").exists())

    def test_portfolio_round_robin_and_repeated_failure(self):
        delta = self.initial["delta"]
        delta["ui"] = dict(delta["run"], anchor="ui", probe="screenshot")
        delta["end"]["depends"].append("ui")
        for board in ("alpha", "beta"):
            self.cli("--board", board, event=self.initial)
        self.runtime["models"]["screen"] = ["visual"]
        self.runtime["tools"].append("mcp__cua_repl__js")
        args = ("--plan", "--boards", "beta", "alpha", "--runtime", "-")
        result = json.loads(self.cli(*args))
        self.assertEqual([(x["board"], x["id"], x["model"]) for x in result["ready"]],
                         [("beta","run","fast"), ("alpha","run","fast"),
                          ("beta","ui","screen"), ("alpha","ui","screen")])
        self.assertEqual(result["ready"][2]["tools"], ["mcp__cua_repl__js"])
        self.assertTrue(all(x["version"] == 1 and x["expected"] == "pass" for x in result["ready"]))
        record = dict(paths=["shared.txt"], locator="L1", mechanism="test", boundary="demo",
                      observed="failed", independent="oracle", counter_result="same", passed=False)
        for rev in (1, 2):
            self.cli("--board","alpha",event=dict(base=rev,why="check",results={"run":record}))
        result = json.loads(self.cli(*args))
        self.assertIn("暂停",result["boards"]["alpha"]["waiting"]["run"])
        self.assertEqual([(x["board"],x["id"]) for x in result["ready"]],
                         [("beta","run"), ("alpha","ui"), ("beta","ui")])
        self.assertEqual(result["ready"][1]["version"], 3)
        host = subprocess.run([sys.executable, "-ISB", "-X", "utf8", ROOT/"essence-watch/project.py"],
                              cwd=self.root,input=json.dumps(dict(board="alpha",detail="plan")),
                              capture_output=True,encoding="utf8",check=True)
        self.assertEqual([x["id"] for x in json.loads(host.stdout)["plan"]["ready"]],["ui"])
        self.evidence.write_text("changed")
        self.assertEqual(self.plan()["ready"][0]["status"],"依据变化，重验")

    def test_usage_wait_and_fresh_plan(self):
        self.cli("--board","alpha",event=self.initial)
        windows = dict(primary=dict(usedPercent=91,resetsAt=111),secondary=dict(usedPercent=92,resetsAt=222))
        self.runtime = dict(usage=dict(rateLimitsByLimitId=dict(codex=windows),
                                       rateLimits=dict(primary=dict(usedPercent=1))))
        args = ("--plan","--boards","alpha","--runtime","-")
        result = json.loads(self.cli(*args))
        self.assertEqual((result["mode"],result["retryAt"],result["ready"]),("wait",222,[]))
        windows["secondary"]["usedPercent"]=90
        self.assertEqual(self.plan()["retryAt"],111)
        windows["primary"]["usedPercent"]=90
        self.assertEqual(json.loads(self.cli(*args))["ready"][0]["id"],"run")
        self.runtime["usage"]["ordinaryUsageAllowed"]=False
        self.assertEqual(self.plan()["mode"],"wait")
        self.runtime={"usage":{}}
        self.assertEqual(self.plan()["mode"],"wait")
        self.runtime["remaining"]=[90]
        self.cli(*args,code=2)

    def test_explicit_read_only_boards(self):
        self.cli("--board","alpha",event=self.initial)
        for args in (("--boards","alpha"), ("--board","alpha","--boards","alpha","--plan"),
                     ("--plan","--boards","alpha","alpha"), ("--boards","alpha","--plan","--refresh"),
                     ("--boards","alpha","unknown","--plan"), ("--plan","--boards","../a")):
            self.cli(*args,code=2)
        self.assertFalse((self.root/".essence/boards/unknown").exists())
