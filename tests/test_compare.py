# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from examples.fixtures import write, S2
from scorepolicyaudit import AuditError, freeze, apply, load_scores, load_labels, evaluate, compare, replay

class Comparisons(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.a=self.make("a")

    def make(self,name,wh=None,c=".5",**kwargs):
        d=write(self.d/name,**kwargs)
        r=apply(load_scores(d),freeze(cutoff=c,reason="same"),withholding=wh)
        return evaluate(r,load_labels(d),out=self.d)

    def test_example_a(self):
        b=self.make("b",values=S2)
        with self.assertRaises(AuditError):
            compare(self.a,b)
        result=compare(self.a.path,b,allow_changes=["scores"],out=self.d)
        self.assertEqual(result["changed_ids"],["A","C"])
        self.assertEqual(result["decision_change_rate"],.5)
        self.assertEqual(result["introduced_fn"],["C"])
        self.assertEqual(result["resolved_fn"],["A"])
        with (Path(result["path"])/"changes.csv").open() as f:
            self.assertEqual([float(r["delta_fn"]) for r in csv.DictReader(f)],[-1,1])
        for k in ("tp","tn","fp","fn"):
            self.assertEqual(self.a.metrics[k].value,1)
            self.assertEqual(self.a.metrics[k],b.metrics[k])

    def test_reorder(self):
        b=self.make("b",order=(3,2,1,0))
        self.assertEqual(replay(self.a.path,inputs=self.d/"b")["status"],"FAIL")
        delta=compare(self.a,b)
        self.assertFalse(delta["score_hash_equal"])
        self.assertEqual(delta["weight_changed_ids"],[])
        self.assertEqual(delta["changed_ids"],[])

    def test_rules(self):
        a=self.make("r",("Random",".25"))
        b=self.make("c",("Closest",".25"))
        self.assertEqual(len(compare(a,b,allow_changes=["rule"])["weight_changed_ids"]),4)
        with self.assertRaises(AuditError):
            compare(a,self.make("h",("Highest",".50")),allow_changes=["rule"])
        with self.assertRaises(AuditError):
            compare(self.a,self.make("low",c=".25"),allow_changes=["scores"])
        self.assertEqual(compare(self.a,self.make("high",c=".7"),allow_changes=["cutoff"])["resolved_fp"],["B"])

    def test_immutable(self):
        for i,kw in enumerate([dict(labels=(0,1,1,0)),dict(ids=("01","B","C","D")),
                               dict(unit="other"),dict(cohort="other"),dict(fold="1"),dict(window="other")]):
            b=self.make("b"+str(i),**kw)
            with self.assertRaises(AuditError):
                compare(self.a,b,allow_changes=["scores"])
        b=self.make("exp",values=S2,fold="1")
        self.assertEqual(compare(self.a,b,allow_changes=["scores","fold"])["changed_ids"],["A","C"])

    def test_source_and_late_labels(self):
        d=write(self.d/"late",labels=None)
        s=load_scores(d)
        r=apply(s,freeze(cutoff=".5",reason="late"))
        self.assertIsNone(compare(evaluate(r),evaluate(r))["label_hash_equal"])
        y=self.d/"a"/"labels.csv"
        first=evaluate(r,load_labels(self.d/"a"),out=self.d)
        h,*body=y.read_text().splitlines()
        (d/"labels.csv").write_text("\n".join([h,*reversed(body)])+"\n")
        second=evaluate(r,load_labels(d))
        self.assertFalse(compare(first,second)["label_hash_equal"])
        pair=[]
        for name in ("val1","val2"):
            src=write(self.d/name,cohort=name,split="validation")
            pair.append(evaluate(apply(s,freeze(src,target_sensitivity=".9"))))
        with self.assertRaises(AuditError):
            compare(*pair,allow_changes=["cutoff"])
