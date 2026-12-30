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
