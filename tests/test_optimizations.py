# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Regression tests for input, ordering, tie and storage optimisations."""
import csv
from dataclasses import replace
from decimal import Decimal, ROUND_CEILING, getcontext, localcontext
from fractions import Fraction
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase

from examples.fixtures import write
import scorepolicyaudit as s
from scorepolicyaudit._contrast_input import _unique
from scorepolicyaudit.withholding import allocate


class LargeRegressions(TestCase):
    def test_decimal_context_is_local(self):
        with TemporaryDirectory() as temp:
            path = write(Path(temp)/"case")
            answers = []
            for places in [16, 28, 34, 50, 90, 128]:
                with localcontext() as ctx:
                    ctx.prec = places
                    ctx.rounding = ROUND_CEILING
                    before = repr(getcontext())
                    scores, labels = s.load_scores(path), s.load_labels(path)
                    args = [s.evaluate(s.apply(scores, s.freeze(cutoff=".5", reason="test"),
                                             withholding=(rule,".25")),labels)
                            for rule in ("Closest","Random")]
                    result = s.contrast_bounds(*args)
                    del result["contrast_id"]
                    answers.append(result)
                    self.assertEqual(repr(getcontext()), before)
            self.assertTrue(all(v == answers[0] for v in answers))

    def test_continuous_and_repeated_priorities(self):
        n = 5000
        rng = Random(7)
        for base in (10000, 100, 1):
            values = [Decimal(i%base)/10000 for i in range(n)]
            rng.shuffle(values)
            for cutoff in map(Decimal, ("0", ".125", "1")):
                for rule in ("Closest", "Highest", "Highest-below"):
                    for rate in ("0", ".0002", ".1113", ".2", ".5", ".9998", "1"):
                        with self.subTest(base=base, cutoff=cutoff, rule=rule, rate=rate):
                            k = int(Fraction(rate)*n+Fraction(1,2))
                            answer = allocate(tuple(values), cutoff, (rule,rate))
                            rank = {i: (abs(x-cutoff) if rule=="Closest" else -x)
                                    for i,x in enumerate(values)
                                    if rule!="Highest-below" or x<cutoff}
                            self.assertEqual(answer.candidates, len(rank))
                            if k>len(rank):
                                self.assertIsNone(answer.weights)
                            elif not k:
                                self.assertEqual(answer.weights, (0.0,)*n)
                            else:
                                edge = sorted(rank.values())[k-1]
                                before = sum(v<edge for v in rank.values())
                                tied = sum(v==edge for v in rank.values())
                                expected = [0.0]*n
                                for i,v in rank.items():
                                    if v<=edge:
                                        expected[i] = 1.0 if v<edge else (k-before)/tied
                                self.assertEqual(answer.weights, tuple(expected))
                                self.assertEqual((answer.strict,answer.m,answer.d),
                                                 (before,tied,k-before))

    def test_sorted_then_duplicate_and_rare_keys(self):
        ids = tuple(map(str,range(65540)))
        self.assertTrue(_unique(ids))
        self.assertFalse(_unique((*ids,ids[0])))
        with TemporaryDirectory() as temp:
            p = write(Path(temp)/"case", ids=("000","001","002","000"))
            with self.assertRaises(s.AuditError):
                s.load_scores(p)

    def test_repeated_csv_output_matches_general_writer(self):
        n = 5100
        with TemporaryDirectory() as temp:
            ids = [str(i).zfill(6) for i in range(n)]
            ids[:5] = ["α,β", "한글", 'X"Q', "A\nB", "row\r\n2"]
            left = ["0","0.0","-0","0.9","0.900","0.5"]*(n//6)
            right = ["-0","0.00","0","0.90","0.9","0.500"]*(n//6)
            labels = [i%3==1 for i in range(n)]
            root = Path(temp)
            policy = s.freeze(cutoff=".5",reason="test")
            runs = []
            for key, values, rule, order in (("a",left,"Random",None),
                                              ("b",right,"Closest",reversed(range(n)))):
                p = write(root/key, values, list(map(int,labels)), ids=ids, order=order)
                runs.append(s.evaluate(s.apply(s.load_scores(p),policy,withholding=(rule,".2")),
                                       s.load_labels(p)))
            fast = s.compare(*runs,allow_changes=("rule",),out=root/"fast")
            independent = replace(runs[0].rows.scores, values=tuple(Decimal(str(v)) for v
                                                                   in runs[0].rows.scores.values))
            plain = replace(runs[0], rows=replace(runs[0].rows,scores=independent))
            expected = s.compare(plain,runs[1],allow_changes=("rule",),out=root/"slow")
            for filename in ["changes.csv", "summary.json"]:
                self.assertEqual((Path(fast["path"])/filename).read_bytes(),
                                 (Path(expected["path"])/filename).read_bytes())
            with (Path(fast["path"])/"changes.csv").open(encoding="utf8",newline="") as f:
                self.assertEqual([r["observation_id"] for r in csv.DictReader(f)],sorted(ids))

    def test_repeated_input_rejects_changed_representation(self):
        n = 5000
        with TemporaryDirectory() as temp:
            p = write(Path(temp)/"case", values=["0.4"]*n, labels=[0]*n, ids=list(map(str,range(n))))
            scores = s.load_scores(p)
            policy = s.freeze(cutoff=".5",reason="test")
            a = s.evaluate(s.apply(scores,policy,withholding=("Random",".2")),s.load_labels(p))
            bad = replace(scores, values=(*scores.values[:-1],0.4))
            b = replace(a, rows=replace(a.rows,scores=bad))
            with self.assertRaises(s.AuditError):
                s.contrast_bounds(a,b)

    def test_grouped_csv_large_rejects_malformed_or_duplicate(self):
        from scorepolicyaudit.validation import _table
        from examples.fixtures import META
        heads = ((b"observation_id,y_true\n", b",1", "y_true", None),
                 (b"observation_id,score,group_id\n", b",0.25,g", "score", META))
        for header, rest, col, meta in heads:
            body = header + b"".join(f"{i:08}".encode() + rest + b"\n" for i in range(7000))
            self.assertGreater(len(body), 65536)
            for line in (b"00000000"+rest, b" x"+rest, b"X\x00"+rest, b"X", b"", b"X,,", b"X,NA",
                         b"Y"+rest+b",extra", b"Z,2" if meta is None else b"Z,0.25,g "):
                with self.subTest(col=col, line=line), self.assertRaises(s.AuditError):
                    _table(body+line+b"\n", col, meta)
            x = _table(body+b"000"+rest+b"\n", col, meta)
            self.assertEqual(list(x if meta is None else x[0])[-1], "000")
            self.assertEqual(x, _table(body.replace(b"00000000", b'"00000000"')+b"000"+rest+b"\n",
                                      col, meta))

    def test_shuffled_join_is_bijective_and_has_no_side_effects(self):
        from scorepolicyaudit.validation import aligned
        with TemporaryDirectory() as temp:
            p = write(Path(temp)/"a", ids=("0001", "1", "2", "3"), order=(3,2,1,0))
            scores, labels = s.load_scores(p), s.load_labels(p)
            for _ in range(2):
                self.assertEqual(aligned(scores, labels), (0,1,0,1))
                for ids in (("3","2","1","1"), ("3","2","1","01"), ("3","2","1")):
                    with self.assertRaises(s.AuditError):
                        aligned(replace(scores, ids=ids), labels)
            self.assertEqual(tuple(labels.values), ("0001","1","2","3"))

    def test_large_weight_only_output_is_byte_identical(self):
        from math import fsum
        from scorepolicyaudit.metrics import _bounds
        n = 8200
        ids = sorted(["A\nB", "x,y", 'x"y', "A\r\nB", "가나다"] +
                     [f"{i:08}" for i in range(n-5)])
        values = ["0","0.00","-0","0.700","0.5"]*(n//5)
        y = [int(i%5 in (0,2,4)) for i in range(n)]
        groups = [f"g{i//8}" for i in range(n)]
        policy = s.freeze(cutoff=".5",reason="test")
        with TemporaryDirectory() as temp:
            root = Path(temp)
            cases = []
            for part, order in (("left",range(n)), ("right",range(n-1,-1,-1))):
                path = write(root/part,values,y,ids=ids,groups=groups,order=order)
                cases.append((s.load_scores(path), s.load_labels(path)))
            for rate in ("0","0.23","0.40","0.67","1"):
                runs = []
                for rule,(sc,labels) in zip(("Random","Closest"), cases):
                    r = s.evaluate(s.apply(sc,policy,withholding=(rule,rate)),labels)
                    runs.append(r)
                    a = r.rows.allocation
                    truth = tuple(map(labels.values.__getitem__,sc.ids))
                    for error,label in (("fn",1),("fp",0)):
                        bad = [i for i,p in enumerate(r.rows.decisions)
                               if truth[i] == label and p != label]
                        self.assertEqual(_bounds(bad,a.weights,a), tuple(r.metrics[k].value
                            for k in (error+"_min","remaining_"+error,error+"_max")))
                    self.assertEqual(r.metrics["wpf"].numerator,
                                     fsum(w for t,w in zip(truth,a.weights) if t))
                a,b = runs
                fast = s.compare(a,b,allow_changes=("rule",),out=root/"fast")
                uncached = replace(a.rows.scores, values=tuple(Decimal(str(x)) for x
                                                              in a.rows.scores.values))
                slow = s.compare(replace(a,rows=replace(a.rows,scores=uncached)),b,
                                 allow_changes=("rule",),out=root/"slow")
                for k in ("changes.csv","summary.json"):
                    self.assertEqual((Path(fast["path"])/k).read_bytes(),
                                     (Path(slow["path"])/k).read_bytes())
                self.assertEqual(fast["weight_changed_ids"],slow["weight_changed_ids"])
