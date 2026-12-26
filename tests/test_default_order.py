# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Direct tests of the public path, independent of the benchmark adapter."""
from dataclasses import replace
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import scorepolicyaudit as dpa
from scorepolicyaudit import comparison
from examples.fixtures import write, S2


class DefaultOrderTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(dir=".")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def sample(self, name, *, saved=False, **changes):
        config = {"ids":("01","1","03","3"),"groups":("x","x","y","y"),
                  "precision":"binary64"}
        folder = write(self.root/name, **(config|changes))
        rows = dpa.apply(dpa.load_scores(folder), dpa.freeze(cutoff=".50",reason="test"))
        y = dpa.load_labels(folder) if changes.get("labels", True) is not None else None
        return dpa.evaluate(rows, y, out=self.root if saved else None)

    def test_public_permutations_without_two_row_indexes(self):
        original = self.sample("src")
        with patch.object(comparison, "_index", side_effect=AssertionError("full row index")):
            for n, order in enumerate(permutations(range(4))):
                other = self.sample(str(n),values=S2,order=order)
                raw = other.rows
                with self.subTest(order=order):
                    event = dpa.compare(original, other, allow_changes=("scores",))
                    self.assertEqual(event["changed_ids"], ["01","03"])
                    self.assertEqual(event["resolved_fn"], ["01"])
                    self.assertEqual(event["introduced_fn"], ["03"])
                    self.assertFalse(event["score_hash_equal"])
                    self.assertEqual(event["decision_change_rate"], .5)
                    self.assertIs(other.rows, raw)
                    self.assertEqual(other.rows.scores.ids, tuple(original.rows.scores.ids[i] for i in order))

    def test_duplicate_or_missing_keys(self):
        a = self.sample("left")
        b = self.sample("right", order=(3,2,0,1))
        for ids in (("3","03","1","1"), ("3","03","01","absent"), ("3","03","01")):
            c = replace(b, rows=replace(b.rows,scores=replace(b.rows.scores,ids=ids)))
            for left,right in [(a,c),(c,a)]:
                with self.subTest(length=len(ids)),self.assertRaises(dpa.AuditError):
                    dpa.compare(left,right,allow_changes=("scores",))

    def test_permutation_hash_is_distinct_even_without_labels(self):
        x = self.sample("A",labels=None,groups=None)
        y = self.sample("B",labels=None,groups=None,order=(2,0,3,1))
        result = dpa.compare(x,y)
        self.assertFalse(result["score_hash_equal"])
        self.assertEqual(result["changed_fields"], [])
        self.assertEqual(result["changed_ids"], [])
        self.assertEqual(result["weight_changed_ids"], [])
        self.assertFalse(result["evaluated"])

    def test_tamper_in_saved_or_mixed_run_rejected(self):
        live = self.sample("one")
        saved = self.sample("two",saved=True,order=(1,0,3,2))
        with patch.object(comparison, "_align_memory", side_effect=AssertionError("bypassed files")):
            self.assertEqual(dpa.compare(live,saved)["changed_ids"],[])
            with (saved.path/"metrics.csv").open("ab") as f:
                f.write(b"\n")
            for args in [(saved,live),(live,saved.path),(saved.path,saved)]:
                with self.assertRaises(dpa.AuditError):
                    dpa.compare(*args)

    def test_mismatched_groups_and_truth(self):
        a = self.sample("reference")
        for n,additional in enumerate([dict(groups=None),dict(groups=("x","y","x","y")),
                                       dict(labels=None),dict(labels=(0,0,1,0)),dict(fold="8")]):
            b = self.sample(str(n),order=(2,0,3,1),**additional)
            with self.subTest(case=n),self.assertRaises(dpa.AuditError):
                dpa.compare(a,b,allow_changes=("scores",))
