# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""End-to-end tests of the new operation using only synthetic observations."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Inexact, localcontext
from fractions import Fraction
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import inspect
import json

import scorepolicyaudit as audit
from examples.fixtures import write
from scorepolicyaudit._contrast_probability import _Budget


class RuleContrasts(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "results"
        self.policy = audit.freeze(cutoff="0.500", reason="synthetic operating point")
        self.inputs = write(self.root / "sample")

    def make(self, rule, rate=".25", *, folder=None, save=False, labels=True, policy=None):
        folder = folder or self.inputs
        rows = audit.apply(audit.load_scores(folder), policy or self.policy,
                           withholding=(rule, rate) if rule else None)
        return audit.evaluate(rows, audit.load_labels(folder) if labels else None,
                              out=self.out if save else None)

    def asymmetric(self):
        return write(self.root / "asymmetric", ids=("01", "1", "C", "D", "E"),
                     values=(".9", ".9", ".8", ".1", ".1"), labels=(0, 1, 0, 0, 0))

    def test_signature_and_version(self):
        self.assertEqual(audit.__version__, "1.0.0")
        self.assertIn("contrast_bounds", audit.__all__)
        params = inspect.signature(audit.contrast_bounds).parameters
        self.assertEqual(list(params), ["left", "right", "metric", "coupling", "probability_method", "out"])
        for p in ("metric", "coupling", "probability_method", "out"):
            self.assertEqual(params[p].kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertEqual(params["metric"].default, "remaining_fp")
        self.assertEqual(params["coupling"].default, "shared_rank")
        self.assertEqual(params["probability_method"].default, "auto")

    def test_hand_calculated_asymmetric(self):
        data = self.asymmetric()
        a = self.make("Highest", ".2", folder=data)
        b = self.make("Random", "2e-1", folder=data)
        x = audit.contrast_bounds(a, b)
        self.assertEqual(x["direction"], "right_minus_left")
        self.assertEqual(x["assumptions"], "fixed_rows_uniform_shared_rank_per_metric")
        self.assertEqual((x["method"], x["status"], x["reason"]), ("shared", "ok", "complete"))
        self.assertEqual((x["n"], x["k"], x["rate"], x["cutoff"]), (5, 1, "0.2", "0.5"))
        self.assertEqual(x["left"]["boundary"], dict(E=2, m=2, d=1, t=1))
        self.assertEqual(x["right"]["boundary"], dict(E=2, m=5, d=1, t=2))
        self.assertEqual(x["intersection"], dict(m=2, t=1))
        self.assertEqual(x["bounds"], dict(min=-1, max=1, mean="0.1", outer_min=-1, outer_max=1,
                                           outer_min_attained=True, outer_max_attained=True, both_signs=True))
        self.assertEqual(x["probability"], dict(lt="0.1", eq="0.7", gt="0.2", reversal="0.1"))
        y = audit.contrast_bounds(b, a)
        self.assertEqual(y["probability"], dict(lt="0.2", eq="0.7", gt="0.1", reversal="0.1"))
        self.assertEqual(y["bounds"]["mean"], "-0.1")
        self.assertFalse(self.out.exists())

    def test_self_contrast_sharp_limits(self):
        a = self.make("Closest")
        x = audit.contrast_bounds(a, a)
        self.assertEqual((x["method"], x["reason"]), ("fixed", "expected_tie"))
        self.assertEqual(x["bounds"], dict(min=0, max=0, mean="0", outer_min=-1, outer_max=1,
                                           outer_min_attained=False, outer_max_attained=False, both_signs=False))
        self.assertEqual(x["probability"], dict(lt="0", eq="1", gt="0", reversal=None))

    def test_equal_means_with_genuine_variation(self):
        # Two disjoint tied pairs, each containing one FP.
        d = write(self.root / "tie", values=(".6", ".6", ".9", ".9"), labels=(0, 1, 0, 1))
        x = audit.contrast_bounds(self.make("Closest", folder=d), self.make("Highest", folder=d))
        self.assertEqual(x["reason"], "expected_tie")
        self.assertEqual(x["method"], "disjoint")
        self.assertEqual(x["probability"], dict(lt="0.25", eq="0.5", gt="0.25", reversal=None))
        self.assertTrue(x["bounds"]["both_signs"])

    def test_four_rows_both_error_types_and_all_orders(self):
        for metric in ("remaining_fn", "remaining_fp"):
            a = self.make("Closest")
            for i, order in enumerate(permutations(range(4))):
                data = write(self.root / f"order{i}", order=order)
                for rule, expected in (("Highest", ("0.5", "0.5")), ("Random", ("0.75", "0.25"))):
                    b = self.make(rule, folder=data)
                    x = audit.contrast_bounds(a, b, metric=metric)
                    self.assertEqual(x["probability"], dict(lt="0", eq=expected[0],
                                                              gt=expected[1], reversal="0"))
                    self.assertEqual(x["bounds"]["mean"], expected[1])
                    self.assertEqual(x["metric"], metric)

    def test_decimal_and_binary64_distances_are_not_merged(self):
        for precision, expected in (("decimal", 2), ("binary64", 0)):
            data = write(self.root / precision, values=(".3", ".7", ".95", ".05"),
                         precision=precision)
            a, b = (self.make(r, folder=data, save=True) for r in ("Closest", "Random"))
            x = audit.contrast_bounds(a, b)
            self.assertEqual(x["precision"], precision)
            self.assertEqual(x["left"]["boundary"]["m"], expected)

    def test_equality_is_positive_and_zero_positives_is_valid(self):
        data = write(self.root / "negative", values=(".5", ".5", ".2", ".8"), labels=(0,)*4)
        a, b = (self.make(r, folder=data) for r in ("Closest", "Highest"))
        x = audit.contrast_bounds(a, b)
        self.assertEqual(x["left"]["boundary"], dict(E=3, m=2, d=1, t=2))
        y = audit.contrast_bounds(a, b, metric="remaining_fn")
        self.assertEqual(y["status"], "ok")
        self.assertEqual(y["probability"]["eq"], "1")

    def test_no_budget_and_full_budget(self):
        for rule, rate in ((None, "0"), ("Highest", "1")):
            x = audit.contrast_bounds(self.make(rule, rate), self.make("Random", rate))
            self.assertEqual(x["method"], "fixed")
            self.assertEqual(x["bounds"]["mean"], "0")
            for s in ("left", "right"):
                self.assertEqual(x[s]["boundary"]["m"], 0)
                self.assertEqual(x[s]["boundary"]["d"], 0)

    def test_fully_consumed_tied_boundary_is_deterministic(self):
        a = self.make("Closest", ".5")
        self.assertEqual((a.rows.allocation.d, a.rows.allocation.m), (2, 2))
        b = self.make("Random", ".50")
        x = audit.contrast_bounds(a, b)
        self.assertEqual(x["left"]["boundary"], dict(E=0, m=0, d=0, t=0))
        self.assertEqual(x["method"], "single")
        self.assertEqual(x["probability"]["eq"], "0.5")

    def test_shortage_precedes_both_unlabeled(self):
        for labeled in (False, True):
            a = self.make("Highest-below", ".75", labels=labeled, save=True)
            b = self.make("Random", ".75", labels=labeled)
            x = audit.contrast_bounds(a, b, out=self.out)
            self.assertEqual((x["status"], x["reason"]), ("insufficient_candidates",)*2)
            self.assertEqual(x["left"]["candidates"], 2)
            self.assertFalse(x["left"]["available"])
            self.assertTrue(x["right"]["available"])
            self.assertEqual(x["k"], 3)
            for name in ("bounds", "probability", "intersection"):
                self.assertIsNone(x[name])
            for side in ("left", "right"):
                self.assertIsNone(x[side]["boundary"])

    def test_unlabeled_runs(self):
        d = write(self.root / "late", labels=None)
        a = self.make("Highest", labels=False, folder=d)
        b = self.make("Random", labels=False, folder=d, save=True)
        x = audit.contrast_bounds(a, b.path / "record.json")
        self.assertEqual((x["status"], x["method"]), ("labels_absent", "none"))
        self.assertIsNone(x["probability"])
        self.assertIsNone(x["bounds"])
        self.assertIsNone(x["intersection"])

    def test_late_labels_are_supported(self):
        d = write(self.root / "late", labels=None)
        (d / "labels.csv").write_bytes((self.inputs / "labels.csv").read_bytes())
        a = self.make("Highest", folder=d)
        b = self.make("Random", save=True)
        self.assertEqual(audit.contrast_bounds(a, b)["status"], "ok")

    def test_source_policy_and_mixed_paths(self):
        src = write(self.root / "validation", split="validation", cohort="separate", fold="2")
        policy = audit.freeze(src, target_sensitivity=".75")
        def calculate(rule, out):
            rows = audit.apply(audit.load_scores(self.inputs), policy, withholding=(rule, ".25"),
                               allow_transfer=("fold",))
            return audit.evaluate(rows, audit.load_labels(self.inputs), out=out)
        left = calculate("Random", self.out)
        right = calculate("Highest", self.out)
        memory = calculate("Highest", None)
        ref = audit.contrast_bounds(left, right)
        for a in (left, left.path, str(left.path / "record.json")):
            for b in (right, right.path, memory):
                observed = audit.contrast_bounds(a, b)
                self.assertEqual(observed["bounds"], ref["bounds"])
                self.assertEqual(observed["probability"], ref["probability"])
                self.assertEqual(observed["left"]["run_id"], left.path.name)
                self.assertEqual(observed["right"]["run_id"], None if b is memory else right.path.name)
        self.assertEqual(audit.replay(left.path, inputs=self.inputs, source=src)["status"], "PASS")

    def test_context_isolation_and_nonterminating_fraction(self):
        d = write(self.root / "third", ids=("a", "b", "c"), values=(".5", ".7", ".9"), labels=(0, 1, 1))
        a, b = (self.make(rule, ".333", folder=d) for rule in ("Closest", "Random"))
        with localcontext() as ctx:
            ctx.prec = 3
            ctx.traps[Inexact] = True
            x = audit.contrast_bounds(a, b)
            self.assertEqual(ctx.prec, 3)
        self.assertEqual(x["probability"]["eq"], "0." + "3"*34)
        self.assertLess(abs(Fraction(x["bounds"]["mean"])-Fraction(2, 3)), Fraction(1, 10**33))

    def test_full_precision_operating_point_and_near_half_quota(self):
        # The quota stays zero. Rounding its rate to 0.125 prematurely gives one.
        rate = "0.124" + "9"*80
        cutoff = "0.5" + "0"*80 + "1"
        policy = audit.freeze(cutoff=cutoff,reason="full precision")
        a = self.make("Closest", rate, policy=policy)
        b = self.make("Random", rate+"0", save=True, policy=policy)
        result = audit.contrast_bounds(a,b)
        self.assertEqual((result["cutoff"],result["rate"],result["k"]),(cutoff,rate,0))
        self.assertEqual(result["probability"],dict(lt="0",eq="1",gt="0",reversal=None))

    def test_limits_only_suppress_probabilities(self):
        d = self.asymmetric()
        a, b = (self.make(r, ".2", folder=d) for r in ("Highest", "Random"))
        baseline = audit.contrast_bounds(a, b)
        for cap, reason in (("MAX_STATES", "state_limit"), ("MAX_FRONTIER", "frontier_limit"),
                            ("MAX_WORK", "work_limit")):
            with patch.object(_Budget, cap, 1):
                x = audit.contrast_bounds(a, b, probability_method="exact", out=self.out)
                auto = audit.contrast_bounds(a, b)
            self.assertEqual((x["used_method"], x["limit_stage"]), (None, "preflight"))
            self.assertEqual((auto["status"], auto["used_method"]), ("ok", "float64"))
            self.assertEqual(auto["selection_reason"], "cost_switch")
            self.assertEqual((x["status"], x["reason"]), ("probability_limit", reason))
            self.assertEqual(x["bounds"], baseline["bounds"])
            self.assertIsNone(x["probability"])
        self.assertEqual(audit.contrast_bounds(a, b)["status"], "ok")

    def test_do_not_hide_arithmetic_or_memory_errors(self):
        a, b = self.make("Highest"), self.make("Random")
        for cls in (ArithmeticError, MemoryError):
            with patch("scorepolicyaudit.contrast.sign_mass", side_effect=cls), self.assertRaises(cls):
                audit.contrast_bounds(a, b, out=self.out)
        self.assertFalse(self.out.exists())

    def test_atomic_output_and_concurrency(self):
        a, b = self.make("Closest", save=True), self.make("Random", save=True)
        original = {p: p.read_bytes() for d in (a.path,b.path) for p in d.iterdir()}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: audit.contrast_bounds(a,b,out=self.out), range(8)))
        self.assertEqual(len({r["contrast_id"] for r in results}), 8)
        for result in results:
            path = self.out / result["contrast_id"]
            self.assertEqual(list(path.iterdir()), [path / "contrast.json"])
            self.assertEqual(json.loads((path / "contrast.json").read_bytes()), result)
            self.assertNotIn(str(self.root), str(result))
        before = set(self.out.iterdir())
        with (patch.object(Path, "write_bytes", side_effect=OSError("synthetic target")),
              self.assertRaises(OSError) as error):
            audit.contrast_bounds(a, b, out=self.out)
        self.assertNotIn("synthetic target", str(error.exception))
        self.assertEqual(before, set(self.out.iterdir()))
        self.assertEqual({p:p.read_bytes() for p in original}, original)
        self.assertEqual(audit.contrast_bounds(a,b,out=self.out)["status"], "ok")
