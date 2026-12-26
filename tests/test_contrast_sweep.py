# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Check the paired diagonal updates against integer combinations."""
from math import comb
from random import Random
from unittest import TestCase
from unittest.mock import patch

from scorepolicyaudit._contrast_bounds import Boundary, Pair
from scorepolicyaudit._contrast_exact import _bands, _diagonals, _sweep
from scorepolicyaudit._contrast_plan import _Budget, ProbabilityLimit, estimate, prepare
from scorepolicyaudit._contrast_probability import sign_mass


class PrefixChecks(TestCase):
    def test_moving_tails_against_integer_enumeration(self):
        rng = Random(19)
        for _ in range(120):
            m, o = rng.randint(1, 27), rng.randint(1, 26)
            t, u = rng.randint(0, m), rng.randint(0, o)
            g, r = rng.randint(0, m), rng.randint(0, o)
            h = rng.randint(-m, o)
            for i, actual in enumerate(_diagonals(m, t, o, u, g, r, h, min(m-g, o-r)+1)):
                a, b = g+i, r+i
                lower = equal = 0
                for x in range(a+1):
                    for y in range(b+1):
                        count = comb(t, x)*comb(m-t, a-x)*comb(u, y)*comb(o-u, b-y)
                        lower += count * (h+x < y)
                        equal += count * (h+x == y)
                self.assertEqual(actual, (lower, equal, comb(m, a)*comb(o, b)))

    def test_segments_and_both_orientations(self):
        rng = Random(112)
        for _ in range(160):
            m, n = rng.randint(2, 26), rng.randint(27, 74)
            t, u = rng.randint(0, m), rng.randint(0, n-m)
            a = Boundary(t+3, m, rng.randrange(1, m), t)
            b = Boundary(t+u+1, n, rng.randrange(1, n), t+u)
            for left, right in [(a, b), (b, a)]:
                plan = prepare(Pair(left, right, m, t), "shared")
                cost = plan.sweep_work()
                budget = _Budget()
                answer = _sweep(plan, budget, plan.segments(), cost)
                self.assertEqual(answer, _bands(plan, _Budget()))
                self.assertEqual(budget.work, cost)
                self.assertEqual(budget.states, plan.outer.high-plan.outer.low+1)

    def test_seed_both_sides_and_prefix_rescaling(self):
        pair = Pair(Boundary(20, 29, 11, 20), Boundary(54, 56, 4, 42), 29, 20)
        plan = prepare(pair, "shared")
        self.assertEqual(_sweep(plan, _Budget(), plan.segments(), plan.sweep_work()),
                         (0, 0, 1))

    def test_dense_budget_is_checked_before_weights(self):
        pair = Pair(Boundary(22379, 20000, 10000, 4948),
                    Boundary(27439, 100000, 20000, 27439), 20000, 4948)
        cost = estimate(pair, "shared")
        self.assertEqual(cost.work, 64*100000+256*20001)
        self.assertEqual(cost.select("auto"), ("float64", "cost_switch"))
        self.assertEqual(cost.select("exact"), ("exact", "explicit"))
        with (patch.object(_Budget, "MAX_WORK", cost.work-1),
              patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError),
              self.assertRaisesRegex(ProbabilityLimit, "work_limit")):
            sign_mass(pair, pair.limits(), "shared")

    def test_state_guard_is_unchanged(self):
        pair = Pair(Boundary(224427, 200000, 100000, 49865),
                    Boundary(274584, 1000000, 200000, 274584), 200000, 49865)
        cost = estimate(pair, "shared")
        self.assertEqual((cost.work, cost.states, cost.frontier), (81598344, 200001, 18))
        self.assertEqual(cost.select("exact"), ("exact", "explicit"))
        self.assertEqual(cost.select("auto"), ("float64", "cost_switch"))
        for name, value, reason in (("MAX_FRONTIER", 17, "frontier_limit"),
                                    ("MAX_STATES", 200000, "state_limit"),
                                    ("MAX_WORK", 81598343, "work_limit")):
            with (patch.object(_Budget, name, value),
                  patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError),
                  self.assertRaisesRegex(ProbabilityLimit, reason)):
                sign_mass(pair, pair.limits(), "shared")

    def test_live_blocks_release_at_segment_end(self):
        p = Pair(Boundary(35, 58, 32, 15), Boundary(50, 155, 64, 40), 58, 15)
        plan = prepare(p, "shared")
        b = _Budget()
        exact = _sweep(plan, b, plan.segments(), plan.wide_charge())
        self.assertEqual(exact, _bands(plan, _Budget()))
        self.assertEqual((b.live, b.states, b.peak_live), (0, 59, 7))
        with (patch.object(_Budget, "MAX_FRONTIER", 6),
              self.assertRaisesRegex(ProbabilityLimit, "frontier_limit")):
            _sweep(plan, _Budget(), plan.segments(), plan.wide_charge())

    def test_wide_plan_does_not_materialize_states(self):
        p = Pair(Boundary(113020, 100000, 50000, 25103),
                 Boundary(137889, 500000, 100000, 137889), 100000, 25103)
        with patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError):
            c = estimate(p, "shared")
        self.assertEqual((c.work, c.states, c.frontier), (40805960, 100001, 17))
        self.assertIsNone(c.limit())
        p = Pair(Boundary(300000, 400000, 200000, 50000),
                 Boundary(400000, 2000000, 400000, 400000), 400000, 50000)
        self.assertEqual(estimate(p, "shared").limit(), "state_limit")

    def test_fast_window_matches_boundary_products(self):
        from scorepolicyaudit._contrast_bounds import Draw
        from scorepolicyaudit._contrast_float import (_mode, _window, _far, _pivot,
                                                   _ordinary, _relative, _EPS)
        from math import fsum
        a, b = Draw(21001, 7019, 3212), Draw(23004, 8100, 5432)
        cases = [a.low+b.low, _mode(a)+_mode(b), a.high+b.high]
        for z in cases:
            if z != cases[1]:
                value, cut = _far(-z, (a,b))
                self.assertTrue(cut)
                self.assertEqual(value, (float(z==cases[2]), 0.0, float(z==cases[0])))
                self.assertEqual(_ordinary(-z, (a,b)), (value, True))
            pivot = _pivot((a,b), z, True)
            tilt = max([0.0] + [i*(d.n-d.t-d.h+i)/((d.t-i+1)*(d.h-i+1))
                                for i,d in zip(pivot,(a,b)) if i>d.low])
            if tilt:
                tol = _EPS/max(d.high-d.low+1 for d in (a,b))
                x0,x,_ = _window(a,pivot[0],tilt,tol)
                y0,y,_ = _window(b,pivot[1],tilt,tol)
                ref = fsum(w*y[z-i-y0] for i,w in enumerate(x,x0) if 0 <= z-i-y0 < len(y))
                self.assertEqual(_relative((a,b),pivot,z,True),ref)


class OptimizedProbabilities(TestCase):
    """Test each exact shortcut against a separate order or counting argument."""

    def test_two_adjacent_counts_use_exact_mean_in_both_directions(self):
        from fractions import Fraction
        from scorepolicyaudit._contrast_plan import Cost
        a = Boundary(1, 950001, 500000, 1)
        b = Boundary(1, 1000000, 500000, 1)
        extra = Fraction(500000, 950001) - Fraction(1, 2)
        for x, y, expected in ((a, b, (0, 1-extra, extra)), (b, a, (extra, 1-extra, 0))):
            p = Pair(x, y, a.m, 1)
            bounds = p.limits()
            c = estimate(p, "shared", limits=bounds, n=b.m)
            self.assertEqual(c, Cost(1))
            with (patch("scorepolicyaudit._contrast_probability._prefixes", side_effect=AssertionError),
                  patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError)):
                self.assertEqual(sign_mass(p, bounds, "shared", cost=c), expected)
            with (patch.object(_Budget, "MAX_WORK", 0),
                  self.assertRaisesRegex(ProbabilityLimit, "work_limit")):
                sign_mass(p, bounds, "shared", cost=c)

    def test_adjacent_strict_sign_is_certain(self):
        p = Pair(Boundary(3, 6, 3, 1), Boundary(6, 9, 3, 1), 6, 1)
        v = p.limits()
        self.assertEqual((v.minimum, v.maximum), (3, 4))
        self.assertEqual(sign_mass(p, v, p.method(v)), (0, 0, 1))

    def test_marker_interpolation_across_cut_and_complements(self):
        from scorepolicyaudit._contrast_exact import sparse
        from scorepolicyaudit._contrast_plan import sparse_reservation
        for d, k in [(1, 23), (23, 44), (28, 2), (1, 72), (30, 30)]:
            for t, u in [(1, 0), (0, 3), (5, 2), (12, 20), (26, 40)]:
                a, b = Boundary(73, 31, d, t), Boundary(76, 73, k, t+u)
                for x, y in [(a, b), (b, a)]:
                    p = Pair(x, y, a.m, t)
                    plan = prepare(p, "shared")
                    want = _bands(plan, _Budget())
                    self.assertEqual(sparse(plan, _Budget(), sparse_reservation(p)), want)

    def test_sparse_central_event_has_closed_form(self):
        from fractions import Fraction
        from scorepolicyaudit._contrast_exact import sparse
        from scorepolicyaudit._contrast_plan import sparse_reservation
        a, b = Boundary(1, 500, 250, 1), Boundary(1, 1000, 500, 1)
        p = Pair(a, b, 500, 1)
        v = Fraction(comb(500, 250)**2, 8*comb(1000, 500))
        with patch("scorepolicyaudit._contrast_exact._below", side_effect=AssertionError):
            self.assertEqual(sparse(prepare(p, "shared"), _Budget(), sparse_reservation(p)),
                             (v, 1-2*v, v))

    def test_sparsity_cutoff_keeps_general_plan(self):
        from scorepolicyaudit._contrast_plan import sparse_reservation
        for degree in [32, 33, 67, 68]:
            t = degree // 2
            p = Pair(Boundary(50, 50, 10, t), Boundary(70, 100, 32, degree), 50, t)
            self.assertEqual(sparse_reservation(p) is None, degree in (33, 67))

    def test_row_ceiling_and_auto_prices(self):
        from scorepolicyaudit._contrast_plan import Cost
        p = Pair(Boundary(1, 500000, 250000, 1), Boundary(1, 1000000, 500000, 1), 500000, 1)
        limits = p.limits()
        c = estimate(p, "shared", limits=limits, n=1000000)
        self.assertEqual(c, Cost(8500049))
        self.assertEqual(c.select("auto"), ("float64", "cost_switch"))
        self.assertEqual(c.select("exact"), ("exact", "explicit"))
        d = estimate(p, "shared", limits=limits, n=1000001)
        self.assertEqual(d, estimate(p, "shared"))
        self.assertEqual(d.limit(), "state_limit")

    def test_short_stream_has_one_live_state(self):
        from scorepolicyaudit._contrast_probability import _stream
        from fractions import Fraction
        m, n, d, t = 199936, 200000, 100000, 39
        p = Pair(Boundary(t, m, d, t), Boundary(t, n, d, t), m, t)
        plan, meter = prepare(p, "shared"), _Budget()
        c = estimate(p, "shared", limits=p.limits(), n=n)
        self.assertEqual((c.frontier, c.states), (1, 65))
        v = sum((-1)**i * Fraction(comb(m-i, t-i)*comb(d, i)*comb(n-m, i),
                                   comb(n, i)*comb(m, t)) for i in range(t+1))
        actual = _stream(plan, meter)
        self.assertEqual(actual, (0, v, 1-v))
        self.assertEqual((meter.states, meter.peak_live, meter.live, meter.work), (65, 1, 0, c.work))
        self.assertEqual(sign_mass(p, p.limits(), "shared", cost=c), actual)

    def test_heavy_direct_work_uses_bounded_storage(self):
        a = Boundary(50, 998976, 500000, 50)
        b = Boundary(50, 1000000, 500000, 50)
        p = Pair(a, b, a.m, 50)
        plan = prepare(p, "shared")
        c = estimate(p, "shared", limits=p.limits(), n=b.m)
        self.assertEqual((c.states, c.frontier, c.work), (1025, 12, plan.sweep_work()))
        with (patch("scorepolicyaudit._contrast_probability._prefixes", side_effect=AssertionError),
              patch("scorepolicyaudit._contrast_exact._bands", side_effect=AssertionError)):
            self.assertEqual(sum(sign_mass(p, p.limits(), "shared", cost=c)), 1)

    def test_reflected_equality_agrees_with_full_two_draw_counts(self):
        for m, o in [(2, 6), (16, 22), (36, 4), (44, 40)]:
            for g in range(m+1):
                r = (g % 2) + 2
                args = m, m//2, o, o//2, g, r, (r-g)//2, min(m-g, o-r)+1
                a, b = _diagonals(*args), _diagonals(*args, compact=True)
                for (lo, tie, total), candidate in zip(a, b, strict=True):
                    self.assertEqual(2*lo+tie, total)
                    self.assertEqual(candidate, (0, tie, None))

    def test_compact_update_preserves_strict_tail_at_edges(self):
        for h in range(-20, 21):
            args = 19, 2, 17, 11, 4, 6, h, 12
            for a, b in zip(_diagonals(*args), _diagonals(*args, compact=True), strict=True):
                self.assertEqual(a[:2], b[:2])

    def test_exchange_both_order_branches(self):
        for m in (89, 97, 99):
            for d in (4, 46, 50, 56, 80):
                a, b = Boundary(50, m, d, 41), Boundary(52, 100, 50, 42)
                plan = prepare(Pair(a, b, m, 41), "shared")
                self.assertEqual(_sweep(plan, _Budget(), plan.segments(), plan.sweep_work()),
                                 _bands(plan, _Budget()))

    def test_independent_outer_check_rejects_corrupt_weight(self):
        from scorepolicyaudit import _contrast_exact as exact
        p = Pair(Boundary(35, 58, 32, 15), Boundary(50, 155, 64, 40), 58, 15)
        plan = prepare(p, "shared")
        fn = exact._segment

        def invalid(*args):
            low, tie, full = fn(*args)
            return low, tie, full+1

        with (patch.object(exact, "_segment", side_effect=invalid),
              self.assertRaisesRegex(ArithmeticError, "prefix mass")):
            _sweep(plan, _Budget(), plan.segments(), plan.sweep_work())

class LargeIntegerChecks(TestCase):
    def test_binomial_product_crossover_and_out_of_range(self):
        from scorepolicyaudit._contrast_exact import comb as choose
        for n, k in [(8192, 4095), (8192, 4096), (10000, 5300), (65536, 8192),
                     (65537, 8192), (1000001, 2100), (12, 14), (7, 0)]:
            self.assertEqual(choose(n, k), comb(n, k))
            if n >= k:
                self.assertEqual(choose(n, n-k), comb(n, k))
        with self.assertRaises(ValueError):
            choose(8, -1)

    def test_many_large_conditionals_use_one_sweep(self):
        a = Boundary(250016, 63, 31, 31)
        b = Boundary(500000, 1000000, 500000, 500000)
        p = Pair(a, b, a.m, a.t)
        plan = prepare(p, "shared")
        c = estimate(p, "shared", n=b.m, limits=p.limits())
        self.assertEqual(c.work, plan.sweep_work())
        self.assertEqual(c.states, 64)
        self.assertLess(c.frontier, 10)

    def test_sparse_cost_and_strict_budget_floor(self):
        p = Pair(Boundary(1, 25000, 12500, 1), Boundary(1, 50000, 25000, 1), 25000, 1)
        limits = p.limits()
        c = estimate(p, "shared", limits=limits, n=50000)
        self.assertEqual((c.states, c.frontier), (0, 0))
        with (patch.object(_Budget, "MAX_WORK", c.work-1),
              patch("scorepolicyaudit._contrast_exact.comb", side_effect=AssertionError),
              self.assertRaisesRegex(ProbabilityLimit, "work_limit")):
            sign_mass(p, limits, "shared", cost=c)
