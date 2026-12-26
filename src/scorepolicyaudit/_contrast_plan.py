# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Count work before allocating probability states or expanding combinations."""
from dataclasses import dataclass

from ._contrast_bounds import Draw, Pair


class ProbabilityLimit(Exception):
    """A declared resource or numerical limit prevented a probability result."""


_DIRECT_RESERVATION = 100_000_000
_BASE_STATES = 250_000
_BAND_FRONTIER = 50_000
_EXACT_ROWS = 1_000_000


class _Budget:
    MAX_STATES = _BASE_STATES
    MAX_FRONTIER = 50_000
    MAX_WORK = _DIRECT_RESERVATION
    AUTO_WORK = 5_000_000

    def __init__(self):
        self.states = self.work = self.live = self.peak_live = 0

    def new_state(self, live):
        if self.states >= self.MAX_STATES:
            raise ProbabilityLimit("state_limit")
        self.hold(live + 1)
        self.states += 1

    def hold(self, count):
        """Retained prefix blocks, including a transient merge destination."""
        if count > self.MAX_FRONTIER:
            raise ProbabilityLimit("frontier_limit")
        if count < 0:
            raise ArithmeticError("invalid live count")
        self.live = count
        self.peak_live = max(count, self.peak_live)

    def combine(self, join, a, b):
        # Keep both operands charged until the parent has been constructed.
        if self.live < 2:
            raise ArithmeticError("missing merge inputs")
        self.hold(self.live + 1)
        value = join(a, b)
        self.hold(self.live - 2)
        return value

    def charge(self, cost=1):
        if self.work + cost > self.MAX_WORK:
            raise ProbabilityLimit("work_limit")
        self.work += cost


class _ExpandedBudget(_Budget):
    """Per-call allowance for explicit exact on validated inputs up to one million rows."""

    MAX_WORK = 320_000_000
    MAX_STATES = 500_001


@dataclass(frozen=True, slots=True)
class Cost:
    work: int = 0
    states: int = 0
    frontier: int = 0

    def budget_for(self, requested, n):
        """Use the larger allowance only for an otherwise blocked explicit request."""
        if requested != "exact" or not 1 <= n <= _EXACT_ROWS:
            return _Budget
        # A lower, explicitly imposed guard must still apply. Never change a
        # class attribute or the direct/sweep crossover to admit one request.
        if (_Budget.MAX_WORK, _Budget.MAX_STATES) != (_DIRECT_RESERVATION, _BASE_STATES):
            return _Budget
        if self.limit() in ("state_limit", "work_limit"):
            return _ExpandedBudget
        return _Budget

    def limit(self, budget_type=_Budget):
        if self.states > budget_type.MAX_STATES:
            return "state_limit"
        if self.frontier > budget_type.MAX_FRONTIER:
            return "frontier_limit"
        if self.work > budget_type.MAX_WORK:
            return "work_limit"
        return None

    def select(self, requested, *, budget_type=_Budget):
        """Return the engine and a machine-readable selection reason."""
        if requested == "auto":
            if self.limit() or self.work > _Budget.AUTO_WORK:
                return "float64", "cost_switch"
            return "exact", "within_budget"
        if requested == "exact" and self.limit(budget_type):
            return None, "blocked"
        return requested, "explicit"


def reduced(offset, terms):
    """Fold constant counts and strict one-sign supports into the offset."""
    draws = []
    low = high = offset
    for d in terms:
        lo, hi = d.low, d.high
        low += lo
        high += hi
        if lo == hi:
            offset += lo
        else:
            draws.append(d)
    if low > 0 or high < 0:
        return low, ()
    return offset, tuple(draws)


def _work(offset, terms):
    if not terms:
        return 0
    a = terms[0].high - terms[0].low + 1
    if len(terms) == 1:
        return a
    b = terms[1].high - terms[1].low + 1
    return a + b + min(a, b)


@dataclass(frozen=True, slots=True)
class Plan:
    """Orient a nested comparison with the smaller boundary on the left.

    For independent draws (also disjoint shared sets), choose a canonical
    orientation so both argument orders use identical floating-point sums.
    """
    pair: Pair
    reverse: bool
    outer: Draw | None

    def at(self, j=0):
        """Return a constant plus at most two independent positive counts."""
        a, b = self.pair.left, self.pair.right
        if self.outer is None:
            return reduced(self.pair.offset - b.d, (a.draw, b.draw.complement()))
        # j is the number of rows that the larger draw takes from a.
        # In the common prefix only the segment of length |a.d - j| survives.
        gap = a.d - j
        shared = Draw(a.m, a.t if gap >= 0 else a.m - a.t, abs(gap))
        outside = Draw(b.m - a.m, b.m - a.m - b.t + a.t, b.d - j)
        return reduced(self.pair.offset - outside.h + min(gap, 0), (shared, outside))

    def segments(self):
        """Descending prefixes. Use the complementary sample above the smaller draw."""
        a, b = self.pair.left, self.pair.right
        lo, hi = self.outer.low, self.outer.high
        if lo <= a.d:
            first = min(hi, a.d)
            yield first, lo, a.d-first, self.pair.offset
        if hi > a.d:
            yield hi, max(lo, a.d+1), a.m+a.d-hi, self.pair.offset-a.t

    def sweep_frontier(self):
        """Each segment starts empty. Before leaf i we retain popcount(i-1) blocks."""
        width = max(f-l+1 for f, l, _, _ in self.segments())
        return width.bit_length() + (width > 1)

    def wide_charge(self):
        """Reserve setup, updates and reduction for a streamed wide support.

        A binomial of order k costs 8(min(k, n-k) + 1) units. Groups of
        binomials may use the looser sum of their k's. Each seed and each
        transition onto an edge occurs at most once per diagonal.
        """
        a, b = self.pair.left, self.pair.right
        o, u = b.m - a.m, b.t - a.t
        order = min(b.d, b.m - b.d) + 1  # final normalization
        support = steps = overhead = 0
        for first, last, g, _ in self.segments():
            r = b.d - first
            warm = min(g, r)
            x, y = g - warm, r - warm
            size = first - last + 1
            steps += warm + size
            # The seed has at least one empty draw. Its entire 1-D support
            # covers both lower and complementary tail evaluation.
            support += 1 + min(x, a.m-x, a.t, a.m-a.t) + min(y, o-y, u, o-u)
            order += 2 * (x + y + 2)  # denominator and endpoint weights
            # Two diagonals, each initialized at the seed and at most one
            # later edge. For either call the four lower indices sum to g+r.
            order += 4 * (g + r + 2 * (size - 1) + 4)
            order += min(first, a.m-first) + min(g, a.m-g) + 2
            overhead += 1024
        return 8 * order + 32 * support + 256 * steps + overhead

    def sweep_work(self):
        """Conservative setup and update reservations, including warm-up."""
        if self.outer.high - self.outer.low + 1 > _BAND_FRONTIER:
            return self.wide_charge()
        b = self.pair.right
        steps = sum(first-last+1+min(g, b.d-first)
                    for first, last, g, _ in self.segments())
        return 64*b.m + 256*steps

    def heavy_prefixes(self):
        """Identify costly repeated big-integer work without making any weights.

        C(n,k) needs at most n bits and at most k*(2+bit_length(n//k))
        bits for k = min(k,n-k) > 0. The volume across all prefixes is a
        crossover heuristic, not a peak byte count or a hard memory limit.
        """
        a, b = self.pair.left, self.pair.right
        lo, hi = self.outer.low, self.outer.high
        if max(min(x.d, x.m-x.d) for x in (a, b)) > _BAND_FRONTIER:
            return True

        def bits(n, k):
            return min(n, k*(2+(n//k).bit_length())) if k else 1

        q = min(a.m//2, max(abs(a.d-lo), abs(a.d-hi)))
        volume = bits(b.m, min(b.d, b.m-b.d)) + bits(a.m, q)
        return volume*(hi-lo+1) > 8*1024*1024

    def estimate(self):
        if self.outer is None:
            return Cost(_work(*self.at()))
        lo, hi = self.outer.low, self.outer.high
        width = hi - lo + 1
        if width > _BAND_FRONTIER:
            # Price the streaming path without building the direct prefix array.
            return Cost(self.wide_charge(), width, self.sweep_frontier())
        direct = 2 * width + sum(_work(*self.at(j)) for j in range(lo, hi + 1))
        sweep = self.sweep_work()
        # Retain prior work estimates for admissible direct requests.
        reserved = direct if direct <= _DIRECT_RESERVATION else min(direct, sweep)
        frontier = self.sweep_frontier() if sweep <= reserved else width
        if sweep > reserved and self.heavy_prefixes():
            markers = sparse_reservation(self.pair)
            if markers is None or markers > reserved:
                # Avoid a large central binomial on short streams. Bound
                # both outer width and the total conditional support work.
                if width == 1 or (width <= 1024 and direct <= 250_000):
                    frontier = 1
                else:
                    reserved, frontier = sweep, self.sweep_frontier()
        return Cost(reserved, width, frontier)


def prepare(pair, method):
    """The four supported rules give disjoint, equal or nested boundaries."""
    def key(b):
        return b.m, b.d, b.t, b.E

    reverse = key(pair.left) > key(pair.right)
    if reverse:
        pair = Pair(pair.right, pair.left, pair.common, pair.errors)
    outer = None
    if method == "shared":
        if pair.common != pair.left.m:
            raise ArithmeticError("partially intersecting boundaries require joint prefixes")
        outer = Draw(pair.right.m, pair.common, pair.right.d)
    return Plan(pair, reverse, outer)


def sparse_reservation(pair):
    """Cap the degree of the two conditional sign polynomials."""
    a, b = sorted((pair.left, pair.right), key=lambda side: side.m)
    degree = min(b.t, b.m-b.t)
    if degree > 32 or pair.common != a.m:
        return None
    width = 1 + min(a.m, b.m-a.m, b.d, b.m-b.d)
    # Include setup of central binomials even when a closed form saves
    # the prefix traversal. This keeps very large Auto calls conservative.
    return 17*width + 4*(degree+1)**3


def estimate(pair, method, *, limits=None, n=None):
    """General reservation, optionally tightened for a verified public call.

    A caller without the row count and sharp bounds receives the conservative
    general plan. Do not widen automatic selection beyond the row envelope.
    """
    if method in ("fixed", "one_sided"):
        return Cost()
    shortcuts = limits is not None and n is not None and 1 <= n <= _EXACT_ROWS
    if shortcuts and limits.maximum - limits.minimum == 1:
        return Cost(1)
    cost = prepare(pair, method).estimate()
    if shortcuts and method == "shared":
        needed = sparse_reservation(pair)
        if needed is not None and needed <= cost.work:
            return Cost(needed)
    return cost
