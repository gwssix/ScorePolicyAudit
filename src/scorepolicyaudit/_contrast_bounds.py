# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Exact extrema for two fixed-budget rules under shared or independent tie orders."""
from dataclasses import dataclass
from fractions import Fraction
from itertools import product


@dataclass(frozen=True, slots=True)
class Draw:
    """Number of errors among h uniformly chosen rows out of n containing t errors."""
    n: int
    t: int
    h: int

    def __post_init__(self):
        if not (0 <= self.t <= self.n and 0 <= self.h <= self.n):
            raise ArithmeticError("invalid finite population")

    @property
    def low(self):
        return max(0, self.h - self.n + self.t)

    @property
    def high(self):
        return min(self.t, self.h)

    @property
    def mean(self):
        return Fraction(self.t * self.h, self.n) if self.n else Fraction(0)

    def complement(self):
        """Failures in this draw. In particular, -X = failures - h."""
        return Draw(self.n, self.n - self.t, self.h)


@dataclass(frozen=True, slots=True)
class Boundary:
    """Residual errors before partial ties, boundary size, free slots and errors."""
    E: int
    m: int
    d: int
    t: int

    def __post_init__(self):
        if not (self.E >= self.t >= 0 and self.t <= self.m and
                (0 < self.d < self.m or self.m == self.d == 0)):
            raise ArithmeticError("invalid normalized boundary")

    @property
    def draw(self):
        return Draw(self.m, self.t, self.d)


@dataclass(frozen=True, slots=True)
class Limits:
    outer_min: int
    outer_max: int
    minimum: int
    maximum: int
    mean: Fraction


@dataclass(frozen=True, slots=True)
class Pair:
    left: Boundary
    right: Boundary
    common: int
    errors: int

    def __post_init__(self):
        for side in (self.left, self.right):
            if not (0 <= self.errors <= self.common and
                    0 <= side.t - self.errors <= side.m - self.common):
                raise ArithmeticError("invalid boundary intersection")

    @property
    def offset(self):
        return self.right.E - self.left.E

    def terms(self, x, y):
        """Conditional difference as a constant plus three *positive* draws.

        Given x,y common rows selected, both prefixes contain the first min(x,y).
        Only the next abs(x-y) positions in the common order affect the difference.
        """
        l, r, c, t = self.left, self.right, self.common, self.errors
        a = Draw(l.m - c, l.t - t, l.d - x)
        b = Draw(r.m - c, r.t - t, r.d - y)
        z = Draw(c, t, abs(x - y))
        return (self.offset - b.h - max(0, y - x),
                (a, b.complement(), z if x >= y else z.complement()))

    def _axis(self, side):
        # Breakpoints of min(h,t) and max(0,h-n+t) for the exclusive draws.
        n, t = side.m - self.common, side.t - self.errors
        lo, hi = max(0, side.d - n), min(side.d, self.common)
        points = {lo, hi, side.d - t, side.d - (n - t)}
        return lo, hi, {v for v in points if lo <= v <= hi}

    def vertices(self):
        """All vertices of the piecewise-linear envelope, even for a line or point."""
        x0, x1, xs = self._axis(self.left)
        y0, y1, ys = self._axis(self.right)
        t, f = self.errors, self.common - self.errors
        vertices = set(product(xs, ys))
        # The only other kinks are x-y in {0, +/-t, +/-f}. Every vertex is integral.
        for gap in {0, t, -t, f, -f}:
            vertices.update((x, x - gap) for x in xs if y0 <= x - gap <= y1)
            vertices.update((y + gap, y) for y in ys if x0 <= y + gap <= x1)
        return vertices

    def limits(self, coupling="shared_rank"):
        """Sharp coupling-specific extrema and marginal outer bounds for right - left."""
        a, b = self.left.draw, self.right.draw
        outer_min = self.offset + a.low - b.high
        outer_max = self.offset + a.high - b.low
        mean = self.offset + a.mean - b.mean
        low, high = outer_min, outer_max
        if self.common and coupling == "shared_rank":
            low, high = outer_max, outer_min
            for x, y in self.vertices():
                offset, terms = self.terms(x, y)
                low = min(low, offset + sum(d.low for d in terms))
                high = max(high, offset + sum(d.high for d in terms))
        if not outer_min <= low <= mean <= high <= outer_max:
            raise ArithmeticError("inconsistent contrast limits")
        return Limits(outer_min, outer_max, low, high, mean)

    def method(self, limits, coupling="shared_rank"):
        if limits.minimum == limits.maximum:
            return "fixed"
        if limits.minimum > 0 or limits.maximum < 0:
            return "one_sided"
        if any(b.draw.low == b.draw.high for b in (self.left, self.right)):
            return "single"
        if coupling == "independent":
            return "independent"
        return "shared" if self.common else "disjoint"


def from_runs(left, right, order, metric):
    """Compute sufficient counts from complete aligned observations, never changed rows."""
    fp = metric == "remaining_fp"
    a, b = left.rows.allocation, right.rows.allocation
    # The error type is the same per observation on both sides. A confirmed
    # choice on one side does not erase that row from the other side's boundary.
    e1 = e2 = t1 = t2 = common = errors = 0
    from .validation import ordered_keys
    ids, labels = left.rows.scores.ids, left.labels.values
    y = labels.values() if ordered_keys(ids, labels) else map(labels.__getitem__, ids)
    right_weights = b.weights if order == range(len(ids)) else map(b.weights.__getitem__, order)
    for decision, observed, w1, w2 in zip(left.rows.decisions, y, a.weights, right_weights, strict=True):
        error = decision == fp and observed != fp
        partial1, partial2 = 0.0 < w1 < 1.0, 0.0 < w2 < 1.0
        if partial1 and partial2:
            common += 1
            errors += error
        if error:
            e1 += w1 < 1
            e2 += w2 < 1
            t1 += partial1
            t2 += partial2

    def boundary(allocation, E, t):
        if 0 < allocation.d < allocation.m:
            return Boundary(E, allocation.m, allocation.d, t)
        return Boundary(E, 0, 0, t)

    return Pair(boundary(a, e1, t1), boundary(b, e2, t2), common, errors)
