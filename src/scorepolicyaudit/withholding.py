# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Fixed integer budgets and exact-priority ties, without label access."""
from collections import Counter
from bisect import bisect_left, bisect_right
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isfinite
from .core import Allocation, AuditError, RULES
from .validation import decimal


def budget(n, rate):
    r = Fraction(decimal(rate))
    if type(n) is not int or n <= 0 or not 0 <= r <= 1:
        raise AuditError("require N > 0 and 0 <= rate <= 1")
    return (2 * r.numerator * n + r.denominator) // (2 * r.denominator)


def _grouped(scores, cutoff, rule, rate, k):
    # Skip high-cardinality inputs, for which a second index costs more than sorting.
    if len(scores) < 4096 or len(set(scores[:4096])) > 2048:
        return None
    freq = Counter()
    for start in range(0, len(scores), 4096):
        freq.update(scores[start:start+4096])
        if len(freq) > 4096:
            return None
    if rule == "Closest":
        with localcontext() as ctx:
            ctx.prec = 4096
            ranks = {s: abs(s-cutoff) for s in freq}
        if isinstance(cutoff, float) and not all(map(isfinite, ranks.values())):
            raise AuditError("binary64 distance overflow")
    else:
        ranks = {s: s.copy_negate() if isinstance(s, Decimal) else -s
                 for s in freq if rule == "Highest" or s < cutoff}
    mass = Counter()
    for s, priority in ranks.items():
        mass[priority] += freq[s]
    count = sum(mass.values())
    if count < k:
        return Allocation(rule, rate, k, None, 0, 0, 0, count)
    if not k:
        return Allocation(rule, rate, k, (0.0,)*len(scores), 0, 0, 0, count)
    strict = 0
    for edge in sorted(mass):
        if strict+mass[edge] >= k:
            break
        strict += mass[edge]
    m, d = mass[edge], k-strict
    share = d/m
    result = {s: (0.0 if s not in ranks or ranks[s] > edge else
                  share if ranks[s] == edge else 1.0) for s in freq}
    return Allocation(rule, rate, k, tuple(map(result.__getitem__, scores)), strict, m, d, count)


def _nearest_decimal(scores, cutoff, rate, k):
    """Merge the two ordered sides at the quota without a full distance array."""
    n = len(scores)
    if not k:
        return Allocation("Closest", rate, 0, (0.0,) * n, 0, 0, 0, n)
    ordered = sorted(scores)
    pivot = bisect_left(ordered, cutoff)
    right = n - pivot
    with localcontext() as ctx:
        ctx.prec = 4096

        def left_key(i):
            return cutoff - ordered[pivot-1-i]

        def right_key(i):
            return ordered[pivot+i] - cutoff

        lo, hi = max(0, k-right), min(pivot, k)
        while lo <= hi:
            i = (lo+hi)//2
            j = k-i
            if i and j < right and left_key(i-1) > right_key(j):
                hi = i-1
            elif j and i < pivot and right_key(j-1) > left_key(i):
                lo = i+1
            else:
                edge = max(left_key(i-1) if i else 0, right_key(j-1) if j else 0)
                break
        else:
            raise ArithmeticError("missing distance boundary")
        # Bisect distances themselves, retaining both sides of a tied edge.
        sides = ((range(pivot), left_key), (range(right), right_key))
        strict = sum(bisect_left(a, edge, key=f) for a, f in sides)
        end = sum(bisect_right(a, edge, key=f) for a, f in sides)
        m, d = end-strict, k-strict
        share = d/m
        distances = (abs(s-cutoff) for s in scores)
        weights = tuple(0.0 if v > edge else share if v == edge else 1.0
                        for v in distances)
    return Allocation("Closest", rate, k, weights, strict, m, d, n)


def allocate(scores, cutoff, withholding) -> Allocation:
    if not isinstance(withholding, tuple) or len(withholding) != 2 or withholding[0] not in RULES:
        raise AuditError("expected (rule, rate)")
    rule, value = withholding
    n, rate = len(scores), str(decimal(value))
    k = budget(n, rate)
    if rule == "Random":
        partial = 0 < k < n
        return Allocation(rule, rate, k, (k / n,) * n, 0 if partial else k,
                          n if partial else 0, k if partial else 0, n)
    grouped = _grouped(scores, cutoff, rule, rate, k)
    if grouped is not None:
        return grouped
    if rule == "Closest" and type(cutoff) is Decimal and n >= 4096:
        return _nearest_decimal(scores, cutoff, rate, k)
    if rule == "Closest":
        # Do not let the default Decimal context merge distinct long decimals.
        with localcontext() as ctx:
            ctx.prec = 4096
            priority = [abs(s - cutoff) for s in scores]
        if isinstance(cutoff, float) and not all(map(isfinite, priority)):
            raise AuditError("binary64 distance overflow")
    else:
        priority = [(s.copy_negate() if isinstance(s, Decimal) else -s)
                    if rule == "Highest" or s < cutoff else None for s in scores]
    eligible = sorted(v for v in priority if v is not None)
    count = len(eligible)
    if count < k:
        return Allocation(rule, rate, k, None, 0, 0, 0, count)
    if k == 0:
        return Allocation(rule, rate, k, (0.0,) * n, 0, 0, 0, count)
    edge = eligible[k - 1]
    strict = bisect_left(eligible, edge)
    m, d = bisect_right(eligible, edge) - strict, k - strict
    share = d / m
    weights = tuple(0.0 if v is None or v > edge else share if v == edge else 1.0
                    for v in priority)
    return Allocation(rule, rate, k, weights, strict, m, d, count)
