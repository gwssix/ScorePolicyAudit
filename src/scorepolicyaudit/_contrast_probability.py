# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Exact sign probabilities for right minus left for both rank couplings."""
from fractions import Fraction
from math import comb

from ._contrast_bounds import Draw
from ._contrast_exact import conditional, nested, sparse
from ._contrast_plan import _Budget, ProbabilityLimit, estimate, prepare, reduced, sparse_reservation


def _certain(value):
    return (Fraction(value < 0), Fraction(value == 0), Fraction(value > 0))


def _weights(draw, budget, descending=False):
    """Stream hypergeometric integer weights, using adjacent ratios.

    Exchanging sample size and the number of successes preserves the law.
    Use the smaller binomial denominator to avoid enormous common factors.
    """
    lo, hi = draw.low, draw.high
    budget.charge(hi - lo + 1)
    n, t, h = draw.n, draw.t, draw.h
    if min(t, n - t) < min(h, n - h):
        t, h = h, t
    den = comb(n, h)

    def stream():
        x = hi if descending else lo
        w = comb(t, x) * comb(n - t, h - x)
        total = 0
        while True:
            yield x, w
            total += w
            if descending:
                if x == lo:
                    break
                w = w * x * (n - t - h + x) // ((t - x + 1) * (h - x + 1))
                x -= 1
            else:
                if x == hi:
                    break
                w = w * (t - x) * (h - x) // ((x + 1) * (n - t - h + x + 1))
                x += 1
        if total != den:
            raise ArithmeticError("invalid hypergeometric mass")

    return den, stream()


def _parts(negative, equal, denominator):
    positive = denominator - negative - equal  # exact integer subtraction
    if min(negative, equal, positive) < 0:
        raise ArithmeticError("negative probability mass")
    return tuple(Fraction(x, denominator) for x in (negative, equal, positive))


def _conditional(offset, terms, budget):
    offset, varying = reduced(offset, terms)
    if len(varying) <= 2:
        return conditional(offset, varying, budget)
    # General intersections occur only in the internal count-level oracle.
    varying = sorted(varying, key=lambda d: d.high - d.low)
    denominator, counts = _weights(varying[0], budget)
    negative = equal = 0
    # Sum integer counts with the same two inner denominators for each outer value.
    # Fraction preserves exactness even when an inner event is deterministic.
    for value, w in counts:
        lt, eq, _ = _conditional(offset + value, varying[1:], budget)
        negative += w * lt
        equal += w * eq
    return _parts(negative, equal, denominator)


def _prefixes(pair, budget):
    """Joint law of the two selected common-prefix lengths.

    Stop as soon as either quota is met. The remaining slots on the other
    side are a uniform sample of its remaining exclusive and shared rows.
    """
    c = pair.common
    u, v = pair.left.m - c, pair.right.m - c
    l, r = pair.left.d, pair.right.d
    result = {}
    layer, following = {}, {}

    def add(bucket, key, mass):
        if key in bucket:
            bucket[key] += mass
        else:
            budget.new_state(len(layer) + len(following) + len(result))
            bucket[key] = mass

    def complete(left_done, k, remaining, shared, slots, probability):
        den, values = _weights(Draw(remaining + shared, shared, slots), budget)
        for extra, weight in values:
            budget.charge()
            key = (k, k + extra) if left_done else (k + extra, k)
            add(result, key, probability * Fraction(weight, den))

    if u == v == 0:
        add(result, (l, r), Fraction(1))
    elif not u or not v:
        # A contained boundary always selects its full quota from the shared set.
        sample = Draw(u + v + c, c, r if not u else l)
        # Each point produces one distinct, retained state. Check the known
        # frontier before allocating potentially large exact binomial weights.
        width = sample.high - sample.low + 1
        if width > min(budget.MAX_STATES, budget.MAX_FRONTIER):
            if budget.MAX_STATES <= budget.MAX_FRONTIER:
                raise ProbabilityLimit("state_limit")
            raise ProbabilityLimit("frontier_limit")
        den, values = _weights(sample, budget)
        for k, weight in values:
            budget.charge()
            add(result, (l, k) if not u else (k, r), Fraction(weight, den))
    else:
        add(layer, (0, 0, 0), Fraction(1))
    while layer:
        for (i, j, k), p in layer.items():
            if i + k == l and j + k == r:
                add(result, (k, k), p)
            elif i + k == l:
                complete(True, k, v - j, c - k, r - j - k, p)
            elif j + k == r:
                complete(False, k, u - i, c - k, l - i - k, p)
            else:
                remaining = u + v + c - i - j - k
                for count, target in ((u - i, (i + 1, j, k)),
                                      (v - j, (i, j + 1, k)),
                                      (c - k, (i, j, k + 1))):
                    if count:
                        budget.charge()
                        add(following, target, p * Fraction(count, remaining))
        layer, following = following, {}
    if sum(result.values()) != 1:
        raise ArithmeticError("invalid common-prefix distribution")
    return result


def _stream(plan, budget):
    """Direct small-width mixture with integer weights and one live prefix.

    For large quotas, switch the outer draw to its smaller representation in
    _weights and normalize just once. No table of reduced fractions is built.
    """
    denominator, weights = _weights(plan.outer, budget)
    budget.charge(plan.outer.high - plan.outer.low + 1)
    low = tie = 0
    for j, weight in weights:
        budget.new_state(0)
        lt, eq, _ = conditional(*plan.at(j), budget)
        low += weight * lt
        tie += weight * eq
        budget.hold(0)
    result = _parts(low, tie, denominator)
    return result[::-1] if plan.reverse else result


def sign_mass(pair, limits, method, *, cost=None, budget_type=None):
    """Return exact (negative, equal, positive) probabilities or raise ProbabilityLimit."""
    budget = (budget_type or _Budget)()
    if method in ("fixed", "one_sided"):
        return _certain(limits.minimum)
    partial = method == "shared" and pair.common < min(pair.left.m, pair.right.m)
    if not partial:
        cost = cost or estimate(pair, method)
        limit = cost.limit(type(budget))
        if limit:
            raise ProbabilityLimit(limit)
    if limits.maximum - limits.minimum == 1:
        # A nonconstant integer difference with two adjacent outcomes and
        # zero in its support is determined by the unrounded rational mean.
        budget.charge()
        mean = limits.mean
        result = (max(-mean, Fraction(0)), 1 - abs(mean), max(mean, Fraction(0)))
    elif method in ("single", "disjoint", "independent"):
        offset, terms = reduced(pair.offset - pair.right.d,
                                (pair.left.draw, pair.right.draw.complement()))
        result = conditional(offset, terms, budget)
    elif (not partial and (needed := sparse_reservation(pair)) is not None
          and needed <= cost.work):
        result = sparse(prepare(pair, method), budget, needed)
    elif not partial:
        plan = prepare(pair, method)
        if cost.work < plan.sweep_work() and plan.heavy_prefixes():
            result = _stream(plan, budget)
        else:
            result = nested(plan, budget, cost)
    else:
        # Partial intersections are confined to the internal count-level oracle.
        probabilities = [Fraction(0) for _ in range(3)]
        mean = Fraction(0)
        for (x, y), mass in _prefixes(pair, budget).items():
            offset, terms = pair.terms(x, y)
            mean += mass * (offset + sum(d.mean for d in terms))
            for i, p in enumerate(_conditional(offset, terms, budget)):
                probabilities[i] += mass * p
        if mean != limits.mean:
            raise ArithmeticError("inconsistent mean under shared order")
        result = tuple(probabilities)
    if sum(result) != 1 or min(result) < 0:
        raise ArithmeticError("invalid sign distribution")
    if ((result[0] > 0) != (limits.minimum < 0) or
            (result[2] > 0) != (limits.maximum > 0) or
            (0 in (limits.minimum, limits.maximum) and not result[1])):
        raise ArithmeticError("sign distribution disagrees with extrema")
    return result
