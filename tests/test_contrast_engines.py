# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Tests for the probability_method contract and both rank couplings."""
from decimal import Decimal
from fractions import Fraction
from math import comb
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

import scorepolicyaudit as audit
from examples.fixtures import write
from scorepolicyaudit._contrast_bounds import Boundary, Pair
from scorepolicyaudit._contrast_float import float_mass
from scorepolicyaudit._contrast_plan import Cost, ProbabilityLimit, _Budget, estimate
from scorepolicyaudit._contrast_probability import sign_mass


class ExplicitBudgetChecks(TestCase):
    def test_large_examples_route_only_explicit_exact(self):
        for m, d, D, E, t, T, work, states, why in [
            (700000, 10000, 200000, 405000, 350000, 500000, 112002664, 200001, "work_limit"),
            (500000, 250000, 500000, 1, 1, 1, 192002696, 500001, "state_limit"),
            (333333, 333332, 666667, 1, 1, 1, 232002320, 333334, "state_limit"),
        ]:
            pair = Pair(Boundary(E, m, d, t), Boundary(T, 1000000, D, T), m, t)
            self.assertEqual(pair.method(pair.limits()), "shared")
            cost = estimate(pair, "shared")
            self.assertEqual((cost.work, cost.states, cost.limit()), (work, states, why))
            large = cost.budget_for("exact", 1000000)
            self.assertIsNone(cost.limit(large))
            self.assertEqual(cost.select("exact", budget_type=large), ("exact", "explicit"))
            self.assertIs(cost.budget_for("exact", 1000001), _Budget)
            for req in ("auto", "float64"):
                self.assertIs(cost.budget_for(req, 1000000), _Budget)
            self.assertEqual(cost.select("auto"), ("float64", "cost_switch"))

    def test_expanded_preflight_includes_boundaries(self):
        ok = Cost(320000000, 500001, 50000)
        large = ok.budget_for("exact", 1000000)
        self.assertIsNone(ok.limit(large))
        self.assertIs(Cost(100000000, 250000, 50000).budget_for("exact", 1000000), _Budget)
        for cost, reason in [(Cost(320000001), "work_limit"),
                             (Cost(0, 500002), "state_limit"),
                             (Cost(100000001, 0, 50001), "frontier_limit")]:
            self.assertEqual(cost.limit(large), reason)
            self.assertEqual(cost.select("exact", budget_type=large), (None, "blocked"))

    def test_expanded_runtime_is_local_to_each_call(self):
        meter = Cost(100000001).budget_for("exact", 1000000)()
        meter.charge(320000000)
        with self.assertRaisesRegex(ProbabilityLimit, "work_limit"):
            meter.charge()
        meter.states = 500000
        meter.new_state(0)
        with self.assertRaisesRegex(ProbabilityLimit, "state_limit"):
            meter.new_state(0)
        meter.hold(50000)
        with self.assertRaisesRegex(ProbabilityLimit, "frontier_limit"):
            meter.hold(50001)
        fresh = _Budget()
        self.assertEqual((fresh.work, fresh.states, fresh.live), (0, 0, 0))
        self.assertEqual((fresh.MAX_WORK, fresh.MAX_STATES, fresh.MAX_FRONTIER),
                         (100000000, 250000, 50000))

    def test_stricter_guard_is_respected(self):
        for attr, cap in [("MAX_WORK", 5000000), ("MAX_STATES", 200000)]:
            with patch.object(_Budget, attr, cap):
                self.assertIs(Cost(100000001).budget_for("exact", 1000000), _Budget)

    def test_live_state_limit_is_never_raised(self):
        with patch.object(_Budget, "MAX_FRONTIER", 2):
            cost = Cost(100000001, 250001, 3)
            self.assertEqual(cost.limit(cost.budget_for("exact", 1000000)), "frontier_limit")


class EngineChecks(TestCase):
    def test_exchangeable_independent_draws_keep_exact_print_symmetry(self):
        # H(7,2,2) has weights 10, 10 and 1 over 21 outcomes.
        b = Boundary(2, 7, 2, 2)
        p = Pair(b, b, 7, 2)
        limits = p.limits("independent")
        (lt, eq, gt), _ = float_mass(p, limits, "independent")
        self.assertEqual(lt, gt)
        self.assertAlmostEqual(lt, 120 / 441, places=15)
        self.assertAlmostEqual(eq, 201 / 441, places=15)
        self.assertEqual(sign_mass(p, p.limits(), "fixed"), (0, 1, 0))

    def test_reference_counts_both_couplings(self):
        # Aggregate inputs and expected lower tails from the design controls.
        for n, m, t, d, k, h, total, shared, independent in (
                (5, 2, 1, 1, 1, 0, 2, "0.10", "0.20"),
                (871, 17, 9, 9, 9, 0, 156, "0.011725829141", "0.012432398630"),
                (113, 48, 8, 19, 23, 3, 15, "0.005131654005", "0.032342201034")):
            a = Boundary(total - h, m, d, t)
            b = Boundary(total, n, k, total)
            pair = Pair(a, b, m, t)
            for coupling, target in (("shared_rank", shared), ("independent", independent)):
                with self.subTest(n=n, coupling=coupling):
                    bounds = pair.limits(coupling)
                    method = pair.method(bounds, coupling)
                    masses = sign_mass(pair, bounds, method)
                    self.assertEqual(sum(masses), 1)
                    self.assertLess(abs(masses[0] - Fraction(target)), Fraction(1, 10**12))
                    floats, _ = float_mass(pair, bounds, method)
                    for w, ref in zip(floats, masses):
                        self.assertLess(abs(Fraction(w) - ref), Fraction(1, 10**12))
                    self.assertEqual(bounds.mean, pair.limits().mean)
                    if coupling == "independent":
                        self.assertEqual((bounds.minimum, bounds.maximum),
                                         (bounds.outer_min, bounds.outer_max))

    def test_previous_resource_failures_have_exact_headroom(self):
        for n, m, t, d, k, h, total, work in (
                (21521, 4347, 1061, 2070, 4304, 1126, 5865, 15532940),
                (50000, 10024, 2535, 4930, 10000, 2575, 13903, 84590163)):
            pair = Pair(Boundary(total - h, m, d, t), Boundary(total, n, k, total), m, t)
            with patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError):
                cost = estimate(pair, "shared")
            self.assertEqual(cost, Cost(work, k + 1, 13 if n == 21521 else 14))
            self.assertEqual(cost.select("auto"), ("float64", "cost_switch"))
            self.assertEqual(cost.select("exact"), ("exact", "explicit"))
            self.assertIsNone(cost.limit())

    def test_thresholds_include_the_endpoint(self):
        self.assertEqual(Cost(5_000_000).select("auto"), ("exact", "within_budget"))
        self.assertEqual(Cost(5_000_001).select("auto"), ("float64", "cost_switch"))
        self.assertIsNone(Cost(100_000_000, 250_000, 50_000).limit())
        for cost, reason in ((Cost(100_000_001), "work_limit"),
                             (Cost(0, 250_001), "state_limit"),
                             (Cost(0, 0, 50_001), "frontier_limit")):
            self.assertEqual(cost.limit(), reason)
            self.assertEqual(cost.select("exact"), (None, "blocked"))
            self.assertEqual(cost.select("auto"), ("float64", "cost_switch"))

    def test_float64_keeps_nonzero_values_below_subnormals(self):
        pair = Pair(Boundary(1, 0, 0, 0), Boundary(1000, 2000, 1000, 1000), 0, 0)
        tiny = Fraction(1, comb(2000, 1000))
        self.assertEqual(float(tiny), 0)
        (lt, eq, gt), cut = float_mass(pair, pair.limits(), "single")
        self.assertGreater(lt, 0)
        self.assertGreater(eq, 0)
        self.assertEqual(gt, 1)
        self.assertLess(abs(Fraction(lt) / tiny - 1), Fraction(1, 10**10))
        self.assertLess(abs(Fraction(eq) / (1000**2 * tiny) - 1), Fraction(1, 10**10))
        self.assertLessEqual(Decimal(cut), Decimal("1e-12"))

    def test_extreme_tail_two_counts(self):
        # Opposite extreme outcomes of two independent fair urns.
        pair = Pair(Boundary(1199, 1200, 600, 600), Boundary(600, 1200, 600, 600),
                    1200, 600)
        lim = pair.limits("independent")
        masses, _ = float_mass(pair, lim, "independent")
        self.assertGreater(masses[2], 0)
        self.assertEqual(float(masses[2]), 0)
        self.assertLess(abs(Fraction(masses[2]) * comb(1200, 600)**2 - 1),
                        Fraction(1, 10**10))

    def test_touching_zero_preserves_tie_probability(self):
        pair = Pair(Boundary(0, 0, 0, 0), Boundary(1, 2, 1, 1), 0, 0)
        lim = pair.limits()
        self.assertEqual((lim.minimum, lim.maximum), (0, 1))
        self.assertEqual(float_mass(pair, lim, "single")[0], (0, 0.5, 0.5))
        self.assertEqual(sign_mass(pair, lim, "single"), (0, Fraction(1, 2), Fraction(1, 2)))


class PublicEngineChecks(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.out = path / "out"
        folder = write(path / "sample", values=(".9", ".9", ".8", ".1", ".1"),
                       labels=(0, 1, 0, 0, 0), ids=("01", "1", "3", "4", "5"))
        policy = audit.freeze(cutoff="0.50", reason="synthetic reference")
        scores, labels = audit.load_scores(folder), audit.load_labels(folder)

        def run(rule):
            return audit.evaluate(audit.apply(scores, policy, withholding=(rule, ".2")), labels)

        self.left, self.right = run("Highest"), run("Random")

    def contrast(self, method="auto", coupling="shared_rank"):
        value = audit.contrast_bounds(self.left, self.right, probability_method=method,
                                      coupling=coupling, out=self.out)
        saved = self.out / value["contrast_id"] / "contrast.json"
        self.assertEqual(value, json.loads(saved.read_bytes()))
        return value

    def test_two_rank_models_and_three_requested_engines(self):
        for coupling, probs, work in [("shared_rank", (0.1, 0.7, 0.2), 10),
                                      ("independent", (0.2, 0.5, 0.3), 6)]:
            for engine in ("auto", "exact", "float64"):
                value = self.contrast(engine, coupling)
                self.assertEqual(value["schema"], "contrast-3")
                self.assertEqual(value["coupling"], coupling)
                self.assertEqual(value["requested_method"], engine)
                self.assertEqual(value["used_method"], "exact" if engine == "auto" else engine)
                self.assertEqual(value["estimated_work"], work)
                self.assertEqual(value["truncation_bound"], "0")
                self.assertEqual(value["bounds"]["mean"], "0.1")
                result = value["probability"]
                self.assertEqual(result["lt"], result["reversal"])
                for name, ref in zip(("lt", "eq", "gt"), probs):
                    self.assertAlmostEqual(float(result[name]), ref, places=15)

    def test_auto_checks_cost_before_starting_exact(self):
        with (patch.object(_Budget, "AUTO_WORK", 9),
              patch("scorepolicyaudit.contrast.sign_mass", side_effect=AssertionError)):
            value = self.contrast()
        self.assertEqual(value["selection_reason"], "cost_switch")
        self.assertEqual(value["used_method"], "float64")
        self.assertEqual(self.contrast("exact")["used_method"], "exact")

    def test_recovery_only_when_auto_can_afford_exact(self):
        failure = ProbabilityLimit("numerical_limit")
        with (patch.object(_Budget, "AUTO_WORK", 9),
              patch("scorepolicyaudit.contrast.float_mass", side_effect=failure)):
            recovered = self.contrast()
            unavailable = self.contrast("float64")
            with patch.object(_Budget, "MAX_WORK", 9):
                blocked = self.contrast()
        self.assertEqual(recovered["selection_reason"], "exact_recovery")
        self.assertEqual(recovered["used_method"], "exact")
        for value in (unavailable, blocked):
            self.assertEqual(value["limit_stage"], "runtime")
            self.assertEqual(value["reason"], "numerical_limit")
            self.assertEqual(value["used_method"], "float64")
            self.assertEqual(value["bounds"], recovered["bounds"])
            self.assertIsNone(value["probability"])

    def test_explicit_exact_never_substitutes_float(self):
        with (patch.object(_Budget, "MAX_WORK", 9),
              patch("scorepolicyaudit.contrast.float_mass", side_effect=AssertionError),
              patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError)):
            value = self.contrast("exact")
        self.assertEqual(value["limit_stage"], "preflight")
        self.assertIsNone(value["used_method"])
        self.assertIsNone(value["probability"])
        self.assertEqual(value["bounds"]["mean"], "0.1")

    def test_runtime_limit_keeps_attempted_method(self):
        with patch.object(_Budget, "charge", side_effect=ProbabilityLimit("work_limit")):
            value = self.contrast("exact")
        self.assertEqual((value["status"], value["limit_stage"]), ("probability_limit", "runtime"))
        self.assertEqual(value["used_method"], "exact")
        self.assertIsNone(value["probability"])
        self.assertIsNone(value["truncation_bound"])

    def test_disk_round_trip_preserves_tiny_positive_tail(self):
        # Highest takes exactly the 1,000 top-scoring rows, including 999
        # of the 1,000 FPs. Random can beat it only by taking all 1,000 FPs.
        n = 2000
        folder = write(self.out.parent / "rare", ids=list(map(str, range(n))),
                       values=[".9"] * 1000 + [".6"] + [".1"] * 999,
                       labels=[0] * 999 + [1, 0] + [0] * 999)
        policy = audit.freeze(cutoff=".5", reason="synthetic tail")
        scores, labels = audit.load_scores(folder), audit.load_labels(folder)
        a, b = (audit.evaluate(audit.apply(scores, policy, withholding=(r, ".5")), labels)
                for r in ("Highest", "Random"))
        for method in ("exact", "float64", "auto"):
            result = audit.contrast_bounds(a, b, probability_method=method, out=self.out)
            obj = json.loads((self.out / result["contrast_id"] / "contrast.json").read_bytes())
            text = obj["probability"]["reversal"]
            self.assertEqual(obj, result)
            self.assertEqual(obj["probability"]["lt"], text)
            self.assertEqual(float(text), 0)
            self.assertGreater(Decimal(text), 0)
            self.assertLess(abs(Fraction(text) * comb(n, 1000) - 1), Fraction(1, 10**10))

    def test_all_rules_metrics_and_couplings_by_direct_permutation(self):
        from collections import Counter
        from itertools import permutations, product

        raw = [4, 5, 6, 4, 6]
        truth = [1, 1, 0, 0, 1]
        folder = write(self.out.parent / "orders", ids=list("ABCDE"),
                       values=[f".{v}" for v in raw], labels=truth)
        scores, labels = audit.load_scores(folder), audit.load_labels(folder)
        threshold = audit.freeze(cutoff=".5", reason="synthetic orders")
        rules = ("Closest", "Random", "Highest", "Highest-below")
        for k in (1, 2):
            runs = {r: audit.evaluate(audit.apply(scores, threshold, withholding=(r, str(k / 5))),
                                      labels) for r in rules}
            counts = {r: [] for r in rules}
            for order in permutations(range(5)):
                rankings = {
                    "Random": order,
                    "Highest": sorted(order, key=lambda i: -raw[i]),
                    "Closest": sorted(order, key=lambda i: abs(raw[i] - 5)),
                    "Highest-below": sorted((i for i in order if raw[i] < 5), key=lambda i: -raw[i]),
                }
                for name, ranked in rankings.items():
                    rest = set(order).difference(ranked[:k])
                    counts[name].append((sum(raw[i] < 5 and truth[i] == 1 for i in rest),
                                         sum(raw[i] >= 5 and truth[i] == 0 for i in rest)))
            for left, right in product(rules, repeat=2):
                for idx, metric in enumerate(("remaining_fn", "remaining_fp")):
                    x = [v[idx] for v in counts[left]]
                    y = [v[idx] for v in counts[right]]
                    independent = Counter()
                    for a, wa in Counter(x).items():
                        for b, wb in Counter(y).items():
                            independent[b - a] += wa * wb
                    shared = Counter(b - a for a, b in zip(x, y))
                    for coupling, law in [("shared_rank", shared), ("independent", independent)]:
                        for engine in ("exact", "float64", "auto"):
                            got = audit.contrast_bounds(runs[left], runs[right], metric=metric,
                                                        coupling=coupling, probability_method=engine)
                            limit = got["bounds"]
                            self.assertEqual((limit["min"], limit["max"]), (min(law), max(law)))
                            for name, sign in (("lt", -1), ("eq", 0), ("gt", 1)):
                                num = sum(w for z, w in law.items() if (z > 0) - (z < 0) == sign)
                                ref = Fraction(num, sum(law.values()))
                                value = Fraction(got["probability"][name])
                                self.assertEqual(value > 0, ref > 0)
                                self.assertLess(abs(value - ref), Fraction(1, 10**12))
