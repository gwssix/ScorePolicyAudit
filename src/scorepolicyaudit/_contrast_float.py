# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Binary64 sign probabilities for independent and nested boundary draws.

Each relative PMF starts at a mode. Both tails are summed directly. Tiny
events are re-centred on the most likely contributing pair before scaling
back in log space, including events below the subnormal range of a float.
"""
from decimal import Decimal
from itertools import accumulate, chain
from math import exp, floor, fsum, isfinite, log, log1p, pi

from ._contrast_plan import ProbabilityLimit, prepare

# At most two omitted tails for J, plus two for each conditional draw.
# Reserve additional slack for the window tests and rare-event pass.
_EPS = 1e-22
_BOUND = "1E-20"


def _mode(d):
    return min(d.high, ((d.t + 1) * (d.h + 1)) // (d.n + 2))


def _window(d, pivot, tilt=1.0, tol=_EPS):
    """Relative weights around a mode of P(X=i) * tilt**i.

    Away from the mode the ratios decrease. The next term w bounds the
    whole remaining tail by w/(1-ratio). Use a factor of two of slack.
    """
    t, h, a = d.t, d.h, d.n - d.t - d.h
    lo, hi = d.low, d.high
    weights = []
    append = weights.append
    w = 1.0
    for i in range(pivot, lo, -1):
        ratio = (i * (a + i)) / ((t - i + 1) * (h - i + 1)) / tilt
        w *= ratio
        if w <= tol and 2 * w <= tol * (1 - ratio):
            break
        append(w)
    start = pivot - len(weights)
    weights.reverse()
    append(1.0)
    w = 1.0
    for i in range(pivot, hi):
        ratio = ((t - i) * (h - i)) / ((i + 1) * (a + i + 1)) * tilt
        w *= ratio
        if w <= tol and 2 * w <= tol * (1 - ratio):
            break
        append(w)
    return start, weights, start > lo or start + len(weights) <= hi


def _pmf(d):
    lo, weights, cut = _window(d, _mode(d))
    scale = fsum(weights)
    return lo, [w / scale for w in weights], cut


def _outside(d, mode, distance, high):
    """Prove that the ordinary window has ended by this distance.

    Outward ratios decrease. From halfway to the requested distance,
    bound every ratio by the first one. Use a stricter test than the
    window, falling through to it whenever the bound is inconclusive.
    """
    if distance > (d.high-mode if high else mode-d.low):
        return True
    mid = distance // 2
    a, t, h = d.n - d.t - d.h, d.t, d.h
    if high:
        i = mode + mid
        ratio = ((t-i)*(h-i))/((i+1)*(a+i+1))
    else:
        i = mode - mid
        ratio = i*(a+i)/((t-i+1)*(h-i+1))
    return ratio < 1.0 and 8.0*ratio**(distance-mid) <= _EPS*(1.0-ratio)


def _far(offset, terms):
    if len(terms) != 2:
        return None
    x, y = terms
    a, b = _mode(x), _mode(y)
    diff = -offset - a - b
    if abs(diff) < 128:
        return None
    high = diff > 0
    # Allocate more of the distance to the wider distribution.
    rx = x.high-a if high else a-x.low
    ry = y.high-b if high else b-y.low
    steps = abs(diff)+1
    d = max(1, min(steps-1, (steps*(rx+1))//(rx+ry+2)))
    if _outside(x, a, d, high) and _outside(y, b, steps-d, high):
        return ((1.0, 0.0, 0.0) if high else (0.0, 0.0, 1.0)), True
    return None


def _ordinary(offset, terms):
    if not terms:
        return (float(offset < 0), float(offset == 0), float(offset > 0)), False
    early = _far(offset, terms)
    if early is not None:
        return early
    lo, x, cut = _pmf(terms[0])
    z = -offset - lo
    if len(terms) == 1:
        i = min(max(z, 0), len(x))
        return (fsum(x[:i]), x[z] if 0 <= z < len(x) else 0.0,
                fsum(x[max(0, z + 1):])), cut
    base, y, more = _pmf(terms[1])
    z -= base
    if len(x) > len(y):
        x, y = y, x
    # Outside the retained bands only one sign contributes to this pass.
    if z < 0:
        return (0.0, 0.0, 1.0), cut or more
    if z > len(x) + len(y) - 2:
        return (1.0, 0.0, 0.0), cut or more
    first, stop = max(0, z - len(y) + 1), min(len(x), z + 1)
    prefix = list(accumulate(y, initial=0.0))
    suffix = list(accumulate(reversed(y), initial=0.0))
    lt = fsum(x[i] * prefix[z - i] for i in range(first, stop)) + fsum(x[:first])
    eq = fsum(x[i] * y[z - i] for i in range(first, stop))
    gt = fsum(x[i] * suffix[len(y) - 1 - z + i] for i in range(first, stop)) + fsum(x[stop:])
    return (lt, eq, gt), cut or more


def _central(plan):
    if plan.outer is None and plan.pair.left == plan.pair.right:
        # Independent, identically distributed counts. The two strict
        # triangles are transposes. Use one direct sum for both, so that
        # changing the argument order preserves even the last printed bit.
        _, pmf, cut = _pmf(plan.pair.left.draw)
        prefix = accumulate(pmf, initial=0.0)
        tail = fsum(w * c for w, c in zip(pmf, prefix))
        return (tail, fsum(w * w for w in pmf), tail), cut
    if plan.outer is None:
        return _ordinary(*plan.at())
    start, weights, cut = _pmf(plan.outer)
    negative, equal, positive = [], [], []
    for j, w in enumerate(weights, start):
        (lt, eq, gt), trim = _ordinary(*plan.at(j))
        cut |= trim
        negative.append(w * lt)
        equal.append(w * eq)
        positive.append(w * gt)
    return (fsum(negative), fsum(equal), fsum(positive)), cut


def _stirling(n):
    """Remainder after the leading log-factorial terms, for positive n."""
    if n < 16:
        from math import lgamma
        return lgamma(n + 1) - ((n + 0.5) * log(n) - n + 0.5 * log(2 * pi))
    v = 1.0 / (n * n)
    return (1/12 + v * (-1/360 + v * (1/1260 + v * (-1/1680 + v / 1188)))) / n


def _deviance(k, numerator, denominator):
    # k * log(k / mean) - (k - mean), with the difference formed in integers.
    diff = k * denominator - numerator
    return k * log1p(diff / numerator) - diff / denominator


def _log_binomial(n, k, r, s):
    """Log binomial PMF with p = r/s in (0,1), without large log-factorials."""
    if not k:
        return n * (log1p(-r / s) if 2 * r < s else log((s - r) / s))
    if k == n:
        return n * (log1p(-(s - r) / s) if 2 * r > s else log(r / s))
    return fsum((_stirling(n), -_stirling(k), -_stirling(n - k),
                 -_deviance(k, n * r, s), -_deviance(n - k, n * (s - r), s),
                 -0.5 * log(2 * pi * k * (n - k) / n)))


def _log_mass(d, x):
    """Condition two binomials on their sum, choosing p=h/n."""
    if d.low == d.high:
        return 0.0
    n, t, h = d.n, d.t, d.h
    return fsum((_log_binomial(t, x, h, n), _log_binomial(n - t, h - x, h, n),
                 -_log_binomial(n, h, h, n)))


def _pivot(draws, z, equality):
    """Find the largest product mass in sum == z or sum <= z."""
    if not draws:
        return () if (z == 0 or (z > 0 and not equality)) else None
    if len(draws) == 1:
        x = draws[0]
        if z < x.low or (equality and z > x.high):
            return None
        return (z if equality else min(z, _mode(x)),)
    x, y = draws
    if not equality:
        a, b = _mode(x), _mode(y)
        if a + b <= z:
            return a, b
    low, high = max(x.low, z - y.high), min(x.high, z - y.low)
    if low > high:
        return None
    # The ratio at consecutive points of the diagonal is nonincreasing.
    while low < high:
        i = (low + high) // 2
        j = z - i
        num = (x.t - i) * (x.h - i) * j * (y.n - y.t - y.h + j)
        den = (i + 1) * (x.n - x.t - x.h + i + 1) * (y.t - j + 1) * (y.h - j + 1)
        if num > den:
            low = i + 1
        else:
            high = i
    return low, z - low


def _equal_band(draws, pivot, tilt, tol):
    """Intersect the two tilted windows while advancing opposite indices.

    Use the same binary64 ratios and stopping tests as _window. Once
    either marginal ends, the remaining diagonal products are all absent.
    """
    def side(x, i, y, j):
        a, b = x.n-x.t-x.h, y.n-y.t-y.h
        t, h, u, r = x.t, x.h, y.t, y.h
        left = right = 1.0
        for k in range(min(x.high-i, j-y.low)):
            rx = (t-i)*(h-i) / ((i+1)*(a+i+1)) * tilt
            left *= rx
            if left <= tol and 2*left <= tol*(1-rx):
                break
            ry = j*(b+j) / ((u-j+1)*(r-j+1)) / tilt
            right *= ry
            if right <= tol and 2*right <= tol*(1-ry):
                break
            yield left * right
            i += 1
            j -= 1
    x, y = draws
    i, j = pivot
    return fsum(chain((1.0,), side(x, i, y, j), side(y, j, x, i)))


def _relative(draws, pivot, z, equality):
    """Sum relative to the constrained maximum using one common tilt.

    Choose the smallest tilt giving each pivot its modal weight. All
    retained products for equality have cancelling tilt factors. For
    a lower tail, removing the tilt multiplies by tilt**(z-i-j) <= 1.
    """
    if not draws or (equality and len(draws) == 1):
        return 1.0
    tilt = 0.0
    for d, i in zip(draws, pivot):
        if i > d.low:
            tilt = max(tilt, i * (d.n - d.t - d.h + i) / ((d.t - i + 1) * (d.h - i + 1)))
    if not equality and sum(pivot) < z:
        tilt = 1.0
    if not tilt:
        return 1.0
    # The other relative PMF has at most width terms, each <= 1.
    tol = _EPS / max(d.high - d.low + 1 for d in draws)
    if equality:
        return _equal_band(draws, pivot, tilt, tol)
    a, x, _ = _window(draws[0], pivot[0], tilt, tol)
    if len(draws) == 1:
        return fsum(w * tilt ** (pivot[0] - i) for i, w in enumerate(x, a) if i <= z)
    b, y, _ = _window(draws[1], pivot[1], tilt, tol)
    z -= a + b
    acc = 0.0
    for j, w in enumerate(y):
        acc = w + tilt * acc
        y[j] = acc
    last = len(y) - 1
    return fsum(w * (y[z - i] if z - i <= last else acc * tilt ** (z - i - last))
                for i, w in enumerate(x) if i <= z)


def _outer_weights(d, cutoff=None):
    """Iterate each monotone side separately, in descending probability."""
    if d is None:
        yield 0, 0.0
        return
    mode = _mode(d)
    yield mode, _log_mass(d, mode)
    t, h, a = d.t, d.h, d.n - d.t - d.h
    for step, stop in ((1, d.high + 1), (-1, d.low - 1)):
        mass = _log_mass(d, mode)
        correction = 0.0
        for j in range(mode + step, stop, step):
            if step == 1:
                increment = log((t-j+1) * (h-j+1) / (j * (a+j)))
            else:
                increment = log((j+1) * (a+j+1) / ((t-j) * (h-j)))
            # Below -8192 one binary64 log step can exceed 1e-12.
            # Compensate long runs of adjacent log weights in that tail.
            if mass <= -8192:
                adjusted = increment - correction
                updated = mass + adjusted
                correction = (updated - mass) - adjusted
                mass = updated
            else:
                mass += increment
            if cutoff is not None and mass < cutoff():
                break
            yield j, mass


def _event(plan, j, sign):
    offset, terms = plan.at(j)
    if sign == 2:
        # A strict upper tail is a lower tail of the failure counts.
        return offset + sum(d.h for d in terms) - 1, tuple(d.complement() for d in terms)
    return -offset - int(sign == 0), terms


def _small(plan, sign):
    """Re-centre a rare event, preserving the scale of its largest summand."""
    equality = sign == 1
    width = 1 if plan.outer is None else plan.outer.high - plan.outer.low + 1
    # Each event has <= width * (M+1)^2 summands. A discarded block has
    # every term below exp(best-gap), so the omitted total is <= exp(-60).
    gap = 60 + log(width) + 2 * log(plan.pair.right.m + 1)
    best = -float("inf")
    candidates = []
    for j, outer_log in _outer_weights(plan.outer, lambda: best - gap):
        if outer_log < best - gap:
            continue
        z, draws = _event(plan, j, sign)
        pivot = _pivot(draws, z, equality)
        if pivot is None:
            continue
        point = outer_log + fsum(_log_mass(d, i) for d, i in zip(draws, pivot))
        if point >= best - gap:
            best = max(best, point)
            candidates.append((point, j, pivot))
    if not candidates or not isfinite(best):
        raise ProbabilityLimit("numerical_limit")

    def contributions():
        for point, j, pivot in candidates:
            if point >= best - gap:
                z, draws = _event(plan, j, sign)
                yield exp(point - best) * _relative(draws, pivot, z, equality)

    relative = fsum(contributions())
    if not isfinite(relative) or relative <= 0:
        raise ProbabilityLimit("numerical_limit")
    log_value = best + log(relative)
    if log_value >= -690:
        return exp(log_value)
    # Keep a binary64 significand and a separate integer decimal exponent.
    exponent = floor(log_value / log(10))
    mantissa = exp(log_value - exponent * log(10))
    return Decimal(f"{mantissa}E{exponent}")


def float_mass(pair, limits, method):
    """Return three nonnegative masses and an absolute truncation bound."""
    if method in ("fixed", "one_sided"):
        value = limits.minimum
        return (float(value < 0), float(value == 0), float(value > 0)), "0"
    plan = prepare(pair, method)
    raw, cut = _central(plan)
    total = fsum(raw)
    if not isfinite(total) or abs(total - 1) > 1e-12 or min(raw) < 0:
        raise ProbabilityLimit("numerical_limit")
    result = [w / total for w in raw]
    possible = (limits.minimum < 0, limits.minimum <= 0 <= limits.maximum, limits.maximum > 0)
    if plan.reverse:
        possible = possible[::-1]
    for i, exists in enumerate(possible):
        if exists and (result[i] == 0 or (cut and result[i] < 1e-9)):
            precise = _small(plan, i)
            if abs(float(precise) - result[i]) > 1e-12:
                raise ProbabilityLimit("numerical_limit")
            result[i] = precise
            cut = True
        if not 0 <= result[i] <= 1 or (result[i] > 0) != exists:
            raise ProbabilityLimit("numerical_limit")
    if abs(fsum(result) - 1) > 1e-12:
        raise ProbabilityLimit("numerical_limit")
    return tuple(reversed(result) if plan.reverse else result), _BOUND if cut else "0"
