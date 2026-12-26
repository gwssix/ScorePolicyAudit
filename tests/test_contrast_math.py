# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Independent shared-order enumeration, count identities and resource contracts."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from itertools import permutations, product
from math import comb, factorial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from examples.fixtures import write
from scorepolicyaudit import apply, contrast_bounds, evaluate, freeze, load_labels, load_scores
from scorepolicyaudit._contrast_bounds import Boundary, Pair
from scorepolicyaudit._contrast_probability import _Budget, ProbabilityLimit, sign_mass
from scorepolicyaudit.contrast import _decimal34, _signs


def direct_counts(scores, labels, k):
    """For a single actual ordering, stable sorting breaks all ties by that order."""
    totals = Counter()
    for order in permutations(range(len(scores))):
        pairs = {
            "Closest": sorted(order, key=lambda j: abs(scores[j]-4)),
            "Highest": sorted(order, key=lambda j: -scores[j]),
            "Highest-below": sorted((j for j in order if scores[j]<4), key=lambda j: -scores[j]),
            "Random": order,
        }
        values = {}
        for name, ranked in pairs.items():
            if len(ranked)<k:
                continue
            retained = set(order).difference(ranked[:k])
            values[name] = (sum(scores[j]>=4 and labels[j]==0 for j in retained),
                            sum(scores[j]<4 and labels[j]==1 for j in retained))
        for a,b in product(values,repeat=2):
            for i,metric in enumerate(("remaining_fp","remaining_fn")):
                totals[a,b,metric,values[b][i]-values[a][i]] += 1
    return totals


class ExactChecks(TestCase):
    def test_public_interface_against_shared_orders(self):
        # All scores are integer multiples of 1/8, exact in both representations.
        cases = [((3,5,7,1),(1,0,1,0)), ((5,5,5,5),(1,0,1,0)),
                 ((1,3,3,5,5,7),(0,1,0,0,1,0)), ((4,4,2,2,7),(0,1,1,0,1))]
        rules = ("Random","Closest","Highest","Highest-below")
        with TemporaryDirectory() as tmp:
            for i,(scores,y) in enumerate(cases):
                ids = tuple(str(j).zfill(3) for j in range(len(scores)))
                n = len(ids)
                folder = write(Path(tmp)/str(i), values=tuple(s/8 for s in scores),
                               ids=ids, labels=y, precision="binary64" if i%2 else "decimal")
                target, labels = load_scores(folder),load_labels(folder)
                policy = freeze(cutoff="0.5",reason="synthetic enumeration")
                for k in range(n+1):
                    ref = direct_counts(scores,y,k)
                    runs = {rule:evaluate(apply(target,policy,withholding=(rule,str(k/n))),labels)
                            for rule in rules}
                    for a,b,metric in product(rules,rules,("remaining_fp","remaining_fn")):
                        with self.subTest(case=i, k=k, left=a, right=b, metric=metric):
                            got = contrast_bounds(runs[a],runs[b],metric=metric)
                            law = {z:ref[a,b,metric,z] for z in range(-n,n+1) if ref[a,b,metric,z]}
                            if not law:
                                self.assertEqual(got["status"],"insufficient_candidates")
                                continue
                            mean = Fraction(sum(z*m for z,m in law.items()), factorial(n))
                            limits = got["bounds"]
                            self.assertEqual((limits["min"],limits["max"]),(min(law),max(law)))
                            self.assertLess(abs(Fraction(limits["mean"])-mean),Fraction(1,10**32))
                            self.assertEqual(limits["outer_min_attained"],min(law)==limits["outer_min"])
                            self.assertEqual(limits["outer_max_attained"],max(law)==limits["outer_max"])
                            p = got["probability"]
                            for name,sign in (("lt",-1),("eq",0),("gt",1)):
                                exact = Fraction(sum(w for z,w in law.items() if (z>0)-(z<0)==sign),factorial(n))
                                if exact==0:
                                    self.assertEqual(p[name],"0")
                                else:
                                    self.assertLess(abs(Fraction(p[name])/exact-1),Fraction(1,10**32))
                            self.assertEqual(p["reversal"],p["lt"] if mean>0 else p["gt"] if mean<0 else None)

    def test_overlap_is_not_independent(self):
        b = Boundary(E=1,m=2,d=1,t=1)
        p = Pair(b,b,1,1)
        lim = p.limits()
        self.assertEqual(sign_mass(p,lim,p.method(lim)),(Fraction(1,6),Fraction(2,3),Fraction(1,6)))

    def test_extreme_tail_below_double_range(self):
        p = Pair(Boundary(1,0,0,0),Boundary(1000,2000,1000,1000),0,0)
        lim = p.limits()
        self.assertEqual(p.method(lim),"single")
        mass = sign_mass(p,lim,"single")
        self.assertEqual(mass[0],Fraction(1,comb(2000,1000)))
        self.assertEqual(float(mass[0]),0)
        encoded = _signs(mass,lim.mean)
        self.assertGreater(Decimal(encoded["reversal"]),0)
        self.assertEqual(encoded["gt"],"1")
        self.assertLess(abs(Fraction(encoded["lt"])/mass[0]-1), Fraction(1,10**32))

    def test_fraction_rounds_to_even(self):
        self.assertEqual(_decimal34(Fraction(1,3)),"0."+"3"*34)
        self.assertEqual(_decimal34(Fraction(10**36-1,10**36)),"1")
        self.assertEqual(_decimal34(Fraction(10**34+5,10**35)),"0.1"+"0"*33)
        self.assertEqual(_decimal34(Fraction(10**34+15,10**35)),"0.1"+"0"*32+"2")

    def test_resource_boundaries_are_inclusive(self):
        budget = _Budget()
        self.assertEqual((budget.MAX_STATES,budget.MAX_FRONTIER,budget.MAX_WORK),(250000,50000,100000000))
        with patch.object(_Budget, "MAX_WORK", 5000000):
            original = _Budget()
            original.charge(5000000)
            with self.assertRaisesRegex(ProbabilityLimit,"work_limit"):
                original.charge()
        budget.charge(100000000)
        with self.assertRaisesRegex(ProbabilityLimit,"work_limit"):
            budget.charge()
        budget.new_state(49999)
        with self.assertRaisesRegex(ProbabilityLimit,"frontier_limit"):
            budget.new_state(50000)
        budget.states = 249999
        budget.new_state(0)
        with self.assertRaisesRegex(ProbabilityLimit,"state_limit"):
            budget.new_state(0)

    def test_default_limits_before_large_binomial_expansion(self):
        # 50,002 streamed prefixes need at most 16 simultaneously live blocks.
        nested = Pair(Boundary(50000,50001,25000,25000),
                      Boundary(50000,100002,50001,50000),50001,25000)
        # The single draw has 5,000,001 weights. No binomial needs to be built.
        wide = Pair(Boundary(1,0,0,0),Boundary(5000000,10000000,5000000,5000000),0,0)
        current = Pair(Boundary(1,0,0,0),
                       Boundary(100000000,200000000,100000000,100000000),0,0)
        for pair,reason,cap in ((nested,"frontier_limit",100000000),
                                (wide,"work_limit",5000000), (current,"work_limit",100000000)):
            lim = pair.limits()
            with (patch.object(_Budget,"MAX_WORK",cap),
                  patch.object(_Budget,"MAX_FRONTIER",15 if pair is nested else 50000),
                  patch("scorepolicyaudit._contrast_probability.comb",side_effect=AssertionError),
                  patch("scorepolicyaudit._contrast_exact.comb",side_effect=AssertionError),
                  self.assertRaisesRegex(ProbabilityLimit,reason)):
                sign_mass(pair,lim,pair.method(lim))

    def test_invalid_intersection_or_population(self):
        b = Boundary(1,2,1,1)
        for m,t in ((3,1),(2,0),(2,2),(0,1),(-1,0)):
            with self.assertRaises(ArithmeticError):
                Pair(b,b,m,t)
        for args in ((1,2,2,1),(0,3,1,1),(3,0,1,0),(3,1,0,0)):
            with self.assertRaises(ArithmeticError):
                Boundary(*args)
