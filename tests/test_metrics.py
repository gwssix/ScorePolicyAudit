# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import csv
import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from examples.fixtures import write
from scorepolicyaudit import freeze, apply, load_scores, load_labels, evaluate

class Metrics(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.p=freeze(cutoff=".5",reason="synthetic expectation")

    def test_example_b(self):
        fixture=json.loads((Path(__file__).resolve().parents[1] / "examples/expected.json").read_bytes())
        d=write(self.d/"data")
        for rule, expected in fixture["B"]["policies"].items():
            r=apply(load_scores(d),self.p,withholding=(rule,.25))
            run=evaluate(r,load_labels(d),out=self.d)
            self.assertEqual(list(r.allocation.weights),expected["weights"])
            m=run.metrics
            self.assertEqual(m["mpr"].denominator,2)
            self.assertEqual(m["fp_per_1000"].denominator,4)
            self.assertEqual(m["wpf"].denominator,2)
            for key in ("mpr","wpf","fp_per_1000"):
                self.assertEqual(m[key].value,expected[key])
            for key in ("fn","fp"):
                self.assertEqual([m[name].value for name in (key+"_min","remaining_"+key,key+"_max")],expected[key])
            with (run.path/"metrics.csv").open() as f:
                for row in csv.DictReader(f):
                    self.assertAlmostEqual(float(row["numerator"])/int(row["denominator"]),float(row["value"]),delta=1e-12)

    def test_no_labels(self):
        r=apply(load_scores(write(self.d,labels=None)),self.p)
        run=evaluate(r,out=self.d)
        self.assertFalse(run.metrics)
        self.assertFalse((run.path/"metrics.csv").exists())

    def test_no_positives(self):
        d=write(self.d,labels=(0,0,0,0))
        r=apply(load_scores(d),self.p)
        m=evaluate(r,load_labels(d)).metrics
        for key in ("mpr","wpf"):
            self.assertEqual(m[key].status,"zero_denominator")
            self.assertIsNone(m[key].value)
        self.assertEqual(m["fp_per_1000"].value,500)
        r=apply(load_scores(d),self.p,withholding=("Highest-below",1))
        m=evaluate(r,load_labels(d)).metrics
        self.assertEqual(m["coverage"].status,"insufficient_candidates")
        self.assertIsNone(m["remaining_fp"].value)
        self.assertEqual(m["fp"].value,2)
