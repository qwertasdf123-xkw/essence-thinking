import unittest,sys,json,tempfile,subprocess,runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]/"essence-thinking"/"plugins"
route=ROOT/"task-strategy/scripts/strategy.py"
gate=runpy.run_path(str(ROOT/"evolution-gate/scripts/gate.py"))
class Trials(unittest.TestCase):
    def compile(self,*args):
        return json.loads(subprocess.check_output([sys.executable,"-X","utf8",str(route),*args],encoding="utf8"))
    def initial(self,scene="design",confidence="high",*args):
        return self.compile("--scene",scene,"--task","test","--rationale","synthetic","--confidence",confidence,*args)
    def test_scenes(self):
        names=list((route.parents[1]/"strategies").glob("*.json"))
        self.assertGreaterEqual(len(names),9)
        for n in names:
            doc=self.initial(n.stem)
            self.assertIn("Consolidate",doc["essence_path"])
    def test_low(self):
        d=self.initial("diagnosis","low")
        self.assertEqual(d["essence_path"],["Explore","Strip"])
        self.assertEqual(d["wiki_view"]["max_level"],"L0")
    def test_minimal(self):
        self.assertEqual(self.initial("fact")["inquiry"]["mode"],"direct")
    def test_composite(self):
        d=self.initial("fact","high","--secondary","design")
        self.assertNotEqual(d["budget"]["profile"],"minimal")
        self.assertIn("Network",d["essence_path"])
    def test_revision(self):
        d=self.initial("design","high","--source","s1")
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"d.json"
            for i in range(2):
                f.write_text(json.dumps(d),encoding="utf8")
                e=self.compile("--contract",str(f),"--scene",["diagnosis","analysis"][i],"--confidence","high","--reason","new","--source","s2")
                old=e["history"][-1]["snapshot"]
                self.assertNotIn("history",old)
                self.assertEqual(old["retrieval"],d["retrieval"])
                self.assertEqual(e["revision"],i+1)
                d=e
    def setUp(self):
        self.p=dict(proposal_id="x",kind="protocol",state="shadow",target="p",scope="test",support_case_ids=["a","b","c"],negative_case_ids=["n"],counterexample_case_ids=[],counterexample_resolutions={},expected_effect="improve",guardrail_metrics=["errors"],rollback_to="v1")
        self.c={k:dict(case_id=k,process_verdict="PASS",expected_result="expected",observed_result="actual",independent_evidence=["trace"+k],task="review documentation" if k=="b" else "resolve deploy errors",context="a" if k=="c" else k,source_family="a" if k=="c" else k,outcome="validated-success",production_result="success" if k=="a" else "not-observed",mode="production" if k=="a" else "shadow",negative_checks=["negative"]) for k in "abcn"}
        self.r=dict(suite_id="s",baseline="v1",candidate="v2",tier="full",verdict="pass",passed_case_ids=list("abcn"),failed_case_ids=[],selected_case_ids=list("abcn"),metrics={"errors":0})
    def ok(self,approved=True):
        return gate["evaluate"](self.p,self.c,self.r,human_approved=approved)["eligible"]
    def test_missing_evidence(self):
        del self.c["a"]["independent_evidence"]
        self.assertFalse(self.ok())
    def test_positive(self): self.assertTrue(self.ok())
    def test_approval(self): self.assertFalse(self.ok(False))
    def test_same(self):
        self.r["candidate"]="v1"
        self.assertFalse(self.ok())
    def test_overlap(self):
        self.p["negative_case_ids"]=["a"]
        self.assertFalse(self.ok())
    def test_context(self):
        self.c["b"]["context"]=" a "
        self.assertFalse(self.ok())
    def test_duplicate(self):
        self.r["passed_case_ids"].append("a")
        self.assertFalse(self.ok())
    def test_unknown(self):
        self.r["selected_case_ids"].append("extra")
        self.assertFalse(self.ok())
    def test_history(self):
        self.p["counterexample_case_ids"]=["old"]
        self.assertFalse(self.ok())
    def test_smoke(self):
        self.r["tier"]="smoke"
        self.assertFalse(self.ok())
if __name__=="__main__": unittest.main()
