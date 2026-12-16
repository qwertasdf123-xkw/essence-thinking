from test_essence import ROOT
import test_essence
import unittest,runpy,copy
s=runpy.run_path(str(ROOT/"task-strategy/scripts/strategy.py"))
update=s["update_context"]
review=s["review_context"]
class Context(unittest.TestCase):
    def setUp(self):
        self.items=update({},{
          "g":dict(kind="goal",text="按业务流程整合",anchor="t1"),
          "c":dict(kind="constraint",text="维持已定文件数",anchor="t2"),
          "f":dict(kind="use",text="跨域交接",level="flow",roles=["handoff"],distinct=True,anchor="t3"),
          "nav":dict(kind="use",text="主题导航",level="overview",roles=["index"],anchor="t3")})
        self.d=dict(context_items=self.items,revision=1)
        self.r=dict(use="f",claim="取消通知触发释放",level="flow",canonical_ids=["cancel","release"],
          checks={k:{"anchor":self.items[k]["anchor"],"basis":"synthetic","pass":True} for k in ["g","c"]},
          conflict=False,evidence=[dict(role="handoff",level="flow",anchor="a#2",basis="收到取消事件后释放")])
    def ok(self):
        return not review(self.d,[self.r])["issues"]
    def test_flow(self): self.assertTrue(self.ok())
    def test_overview_navigation_only(self):
        self.r["evidence"]=[dict(role="index",level="overview",anchor="b#1",basis="取消和释放的主题列表")]
        self.assertFalse(self.ok())
        self.r.update(use="nav",level="overview",claim="主题列表包含取消和释放")
        self.assertTrue(self.ok())
    def test_same(self):
        self.r["canonical_ids"]=["x","x"]
        self.assertFalse(self.ok())
    def test_filename(self):
        self.r["evidence"][0]["role"]="filename"
        self.assertFalse(self.ok())
    def test_rename(self):
        self.r["evidence"][0]["anchor"]="xyz#2"
        self.assertTrue(self.ok())
    def test_silent(self):
        with self.assertRaises(ValueError):update(self.items,{"c":dict(kind="constraint",text="new",anchor="t4")})
    def test_revision(self):
        self.d["context_items"]=update(self.items,{"c":dict(kind="constraint",text="new",anchor="t4",replaces="t2",reason="changed")})
        self.assertFalse(self.ok())
        self.assertEqual(self.items["c"]["anchor"],"t2")
    def test_missing(self):
        self.r["checks"].pop("c")
        self.assertFalse(self.ok())
    def test_conflict(self):
        self.r["conflict"]=True
        self.assertFalse(self.ok())
    def test_carry(self):
        self.assertEqual(update(self.items,{}),self.items)
    def test_family(self):
        t=test_essence.Trials()
        t.setUp()
        t.c["b"]["source_family"]=" A "
        self.assertFalse(t.ok())
    def test_negative_family(self):
        t=test_essence.Trials()
        t.setUp()
        t.c["n"]["source_family"]="a"
        self.assertFalse(t.ok())
    def test_same_family_many(self):
        t=test_essence.Trials()
        t.setUp()
        for i in range(30):
            k=str(i)
            t.c[k]=dict(t.c["a"],context=k)
            t.p["support_case_ids"].append(k)
            t.r["passed_case_ids"].append(k)
            t.r["selected_case_ids"].append(k)
        t.c["b"]["source_family"]="a"
        self.assertFalse(t.ok())
