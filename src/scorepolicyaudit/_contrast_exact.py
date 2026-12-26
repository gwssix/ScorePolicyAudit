# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Integer tail sums with adjacent ratios, including the shared-prefix mixture.

A block carries integer weights for its first and next points, and the sum
in the half-open interval. Two blocks share an endpoint. Matching their
endpoint weights with a gcd cancels common factors *before* multiplication.
No division rounds, including the normalization back to binomial counts.
"""
from fractions import Fraction
from math import comb as _small_comb, gcd, isqrt

from ._contrast_bounds import Draw
from ._contrast_plan import _work


def comb(n, k):
    """Exact large binomials via prime powers and a balanced product.

    Only use a local sieve within the million-row envelope when its size
    fits the order of the choice. No table survives the call.
    """
    order = min(k, n-k)
    if order < 4096 or n > 1_000_000 or n > 8*order:
        return _small_comb(n, k)
    bits = bytearray(b"\x01")*(n+1)
    for prime in range(2, isqrt(n)+1):
        if bits[prime]:
            start = prime*prime
            bits[start::prime] = bytes(1+(n-start)//prime)
    # In the factorial ratio each p^i contributes either zero or one
    # factor p. Keep at most one product of each approximate bit length.
    blocks = {}
    p = bits.find(1, 2)
    while p >= 0:
        power = p
        factor = 1
        while power <= n:
            if n//power > k//power + (n-k)//power:
                factor *= p
            power *= p
        if factor > 1:
            rank = factor.bit_length().bit_length()
            while rank in blocks:
                factor *= blocks.pop(rank)
                rank = factor.bit_length().bit_length()
            blocks[rank] = factor
        p = bits.find(1, p+1)
    result = 1
    for rank in sorted(blocks):
        result *= blocks[rank]
    return result


class Binomials:
    """One cursor per role and population. Adjacent prefixes change few counts."""

    def __init__(self):
        self.previous = {}

    def __call__(self, n, k, role):
        index = role, n
        item = self.previous.get(index)
        if item is None or abs(k - item[0]) > 2:
            value = comb(n, k)
        else:
            i, value = item
            while i < k:
                value = value * (n - i) // (i + 1)
                i += 1
            while i > k:
                value = value * i // (n - i + 1)
                i -= 1
        self.previous[index] = k, value
        return value

    def weight(self, d, x, role):
        return self(d.t, x, (role, 0)) * self(d.n - d.t, d.h - x, (role, 1))


def _divide(value, by):
    quotient, remainder = divmod(value, by)
    if remainder:
        raise ArithmeticError("nonintegral combinatorial count")
    return quotient


def _series(t, h, a, start, stop):
    """Return relative next weight, initial weight and sum for [start, stop)."""
    if stop - start <= 16:
        p = q = 1
        total = 0
        for i in range(start, stop):
            divisor = (i + 1) * (a + i + 1)
            common = gcd(p, divisor)
            scale = divisor // common
            total = (total + p) * scale
            p = (p // common) * (t - i) * (h - i)
            q *= scale
        return p, q, total
    mid = (start + stop) // 2
    p, q, total = _series(t, h, a, start, mid)
    u, v, rest = _series(t, h, a, mid, stop)
    common = gcd(p, v)
    left, right = v // common, p // common
    return u * right, q * left, total * left + rest * right


def _band(x, y, target, start, stop):
    """Align X_i with Y_(target-i) for equality, scanning Y backwards.

    Return (next, first) for X and Y, both sums, the diagonal sum and
    the strict lower tail within this band. Every X in the left block
    combines with every Y in the right block to give a strict lower sum.
    """
    if stop - start <= 16:
        t, h, a = x
        u, d, b = y
        p = q = r = s = 1
        sx = sy = equal = lower = 0
        for i in range(start, stop):
            j = target - i
            v, w = (i + 1) * (a + i + 1), (u - j + 1) * (d - j + 1)
            gx, gy = gcd(p, v), gcd(r, w)
            ax, ay = v // gx, w // gy
            both = ax * ay
            lower = (lower + sx * r) * both
            equal = (equal + p * r) * both
            sx, sy = (sx + p) * ax, (sy + r) * ay
            p = (p // gx) * (t - i) * (h - i)
            r = (r // gy) * j * (b + j)
            q *= ax
            s *= ay
        return p, q, r, s, sx, sy, equal, lower
    mid = (start + stop) // 2
    p, q, r, s, sx, sy, eq, lt = _band(x, y, target, start, mid)
    a, b, c, d, ux, uy, e, l = _band(x, y, target, mid, stop)
    gx, gy = gcd(p, b), gcd(r, d)
    xl, xr, yl, yr = b // gx, p // gx, d // gy, r // gy
    left, right = xl * yl, xr * yr
    sx *= xl
    uy *= yr
    return (a * xr, q * xl, c * yr, s * yl, sx + ux * xr, sy * yl + uy,
            eq * left + e * right, lt * left + l * right + sx * uy)


def _below(d, stop, den, choose, role):
    """Strict lower count. Exact subtraction allows summing the shorter side."""
    if stop <= d.low:
        return 0
    if stop > d.high:
        return den
    if stop - d.low > d.high - stop + 1:
        return den - _below(d.complement(), d.h - stop + 1, den, choose, role)
    _, first, total = _series(d.t, d.h, d.n - d.t - d.h, d.low, stop)
    return _divide(total * choose.weight(d, d.low, role), first)


def _counts(target, terms, choose):
    """Integer negative count, equality count and common denominator."""
    if not terms:
        return int(target > 0), int(target == 0), 1
    x = terms[0]
    dx = choose(x.n, x.h, "x")
    if len(terms) == 1:
        return _below(x, target, dx, choose, "head"), choose.weight(x, target, "at"), dx
    y = terms[1]
    dy = choose(y.n, y.h, "y")
    lo, hi = max(x.low, target - y.high), min(x.high, target - y.low)
    if hi < lo:
        raise ArithmeticError("missing equality band")
    a = x.t, x.h, x.n - x.t - x.h
    b = y.t, y.h, y.n - y.t - y.h
    _, q, _, s, sx, _, eq, lt = _band(a, b, target, lo, hi + 1)
    wx, wy = choose.weight(x, lo, "first"), choose.weight(y, target - lo, "last")
    unit, scale = wx * wy, q * s
    # Two non-overlapping rectangles lie outside the equality band.
    lower = _below(x, lo, dx, choose, "head-x") * dy
    lower += _divide(sx * wx, q) * _below(y, target - hi, dy, choose, "head-y")
    return lower + _divide(lt * unit, scale), _divide(eq * unit, scale), dx * dy


def _parts(lt, eq, den):
    gt = den - lt - eq
    if min(lt, eq, gt) < 0 or den <= 0:
        raise ArithmeticError("invalid exact counts")
    return tuple(Fraction(i, den) for i in (lt, eq, gt))


def conditional(offset, terms, budget):
    """Sum one or two independent counts after fixed signs have been folded."""
    budget.charge(_work(offset, terms))
    # Interchanging sample size and successes minimizes each denominator.
    draws = tuple(Draw(d.n, d.h, d.t) if min(d.t, d.n - d.t) < min(d.h, d.n - d.h)
                  else d for d in terms)
    return _parts(*_counts(-offset, draws, Binomials()))


def _choose_polynomial(x, k):
    """Evaluate the binomial polynomial at an integer, including extrapolation."""
    return comb(x, k) if x >= 0 else (-1)**k * comb(k - x - 1, k)


def _marker_counts(pop, marked, draw):
    # For fixed marked count, each entry is a polynomial in draw.
    return [_choose_polynomial(draw, i) * _choose_polynomial(pop - draw, marked - i)
            for i in range(marked + 1)]


def _conditional_polynomials(m, o, t, u, d, D, offset, upper):
    """Newton coefficients for each sign count on one side of J=d.

    Marks are placed in uniformly chosen positions. The denominators
    C(m,t)*C(o,u) do not depend on the common-prefix length J. Values
    outside this side are used only for polynomial interpolation.
    """
    values = []
    for j in range(t + u + 1):
        gap = j - d if upper else d - j
        left = _marker_counts(m, t, gap)
        outside = _marker_counts(o, u, D - j)
        signs = [0, 0, 0]
        for i, a in enumerate(left):
            for k, b in enumerate(outside):
                delta = offset + (-i if upper else i) - k
                signs[1 + (delta > 0) - (delta < 0)] += a*b
        values.append(signs)
    while values:
        yield values[0]
        values = [[y - x for x, y in zip(a, b)] for a, b in zip(values, values[1:])]


def _prefix_moments(draw, d, degree, total, point):
    """Unnormalised sums of C(J,i), split at d, using one marginal CDF.

    Write H_i(j)=(j)_i w(j), with falling factorial and hypergeometric
    weight w. Shift j by i, then sum the adjacent-weight identity up to d.
    Its endpoint is (t-d)(h-d)H_i(d). The full sum has no endpoint.
    """
    n, t, h = draw.n, draw.t, draw.h
    low = _below(draw, d + 1, total, Binomials(), "prefix")
    end = (t-d)*(h-d)*point
    for i in range(degree+1):
        yield low, total-low
        if i < degree:
            top = (t-i)*(h-i)
            bottom = (n-i)*(i+1)
            low = _divide(top*low-end, bottom)
            total = _divide(top*total, bottom)
            end = _divide(end*(d-i), i+1)


def sparse(plan, budget, reservation):
    """Exact nested signs when the larger set has few errors or few successes."""
    budget.charge(reservation)
    a, b = plan.pair.left, plan.pair.right
    m, M, d, D = a.m, b.m, a.d, b.d
    # Exchanging the sample and the marked set keeps J's law unchanged.
    draw = plan.outer
    if min(m, M-m) < min(D, M-D):
        draw = Draw(M, D, m)
    total = comb(M, draw.h)
    point = 0
    if draw.low <= d <= draw.high:
        point = Binomials().weight(draw, d, "cut")
    opposite = b.t > M-b.t
    t, u, offset = a.t, b.t-a.t, plan.pair.offset
    if opposite:
        t, u, offset = m-t, M-m-u, D-d-offset
    degree = t+u
    if degree == t == 1 and not offset:
        # E[(J-d)+] = ((m-d)(D-d)P(J=d) + (mD-Md)P(J>d))/M.
        # A single common marker is drawn exclusively on the right with
        # conditional probability (J-d)+/m.
        slope = m*D-M*d
        tail = 0 if not slope else total-_below(draw, d+1, total, Binomials(), "cut")
        negative = (m-d)*(D-d)*point + slope*tail
        positive = negative - slope*total
        denominator = m*M*total
        result = _parts(negative, denominator-negative-positive, denominator)
    else:
        coeff = [_conditional_polynomials(m,M-m,t,u,d,D,offset,side)
                 for side in (False, True)]
        counts = [0, 0, 0]
        for moments in _prefix_moments(draw, d, degree, total, point):
            for weights, moment in zip(coeff, moments):
                for i, count in enumerate(next(weights)):
                    counts[i] += count*moment
        den = total*comb(m,t)*comb(M-m,u)
        if sum(counts) != den:
            raise ArithmeticError("invalid sparse prefix mass")
        result = _parts(counts[0], counts[1], den)
    return result[::-1] if plan.reverse != opposite else result


def _common_denominator(m, lo, hi):
    """LCM of C(m, q) for lo <= q <= hi by small factors only.

    Maintain result = factor * C(m, q). The next binomial is
    C(m, q) * (m-q)/(q+1), so the missing factor is known by one gcd.
    """
    result, factor = comb(m, lo), 1
    for q in range(lo, hi):
        factor *= q + 1
        g = gcd(factor, m - q)
        result *= (m - q) // g
        factor //= g
    return result


def _bands(plan, budget):
    """Mix conditional sign counts over J without repeated Fraction reduction.

    For the small boundary m inside M, let q = |d-j| and r = D-j.
    The outer probability has numerator C(m,j) C(M-m,r). The conditional
    denominator is C(m,q) C(M-m,r). Cancel the outside factor, and scale
    by a common multiple of the first denominator. Keep a running check
    of the full prefix mass independently of the sign counts.
    """
    a, b = plan.pair.left, plan.pair.right
    lo, hi = plan.outer.low, plan.outer.high
    budget.charge(2 * (hi - lo + 1))
    qmin, qmax = max(0, lo - a.d, a.d - hi), max(abs(lo - a.d), abs(hi - a.d))
    common = _common_denominator(a.m, qmin, qmax)
    total = comb(b.m, b.d)
    choose = Binomials()
    check = lt = eq = 0
    for j in range(lo, hi + 1):
        budget.new_state(j - lo)
        offset, terms = plan.at(j)
        budget.charge(_work(offset, terms))
        x = choose(a.m, abs(a.d - j), "x")
        y = choose(b.m - a.m, b.d - j, "y")
        first = choose(a.m, j, "prefix")
        check += first * y
        low, tie, den = _counts(-offset, terms, choose)
        if not low and not tie:
            continue
        scale = first * _divide(common, x)
        if len(terms) < 2:
            # A folded constant contributes all its possible selections.
            scale *= _divide(x * y, den)
        lt += low * scale
        eq += tie * scale
    if check != total:
        raise ArithmeticError("invalid prefix weights")
    result = _parts(lt, eq, total * common)
    return result[::-1] if plan.reverse else result


def _diag(g, r, h, t, w, u, v):
    """Moments on H+X-Y=0 at a support edge with at most one feasible X."""
    x = min(g, t, r-h)
    y = h+x
    if not (0 <= x <= t and 0 <= y <= u and 0 <= g-x <= w and 0 <= r-y <= v):
        return 0, 0, 0
    z = comb(t, x)*comb(w, g-x)*comb(u, y)*comb(v, r-y)
    return z, x*z, x*x*z


def _advance(moments, g, r, h, t, w, u, v):
    """Move from draws (g-1,r-1) to (g,r), using only three integer moments."""
    if g+h <= 0 or r <= h:
        if g+h < 0 or r < h:
            return 0, 0, 0
        return _diag(g, r, h, t, w, u, v)
    z, x, xx = moments
    a, b = w-g+1, v-r+1+h
    c = u-h
    # Let q(x) count pairs on y=x+h. Two binomial shifts express
    # q(g,r;x)*(g-x)*(r-y) and q(g,r;x+1)*(x+1)*(y+1) from q(g-1,r-1;x).
    # Subtract first moments of both identities to cancel the cubic term.
    diff = a*b - t*c
    slope = a+b+t+c
    second = (t*c)*z - (t+c)*x + xx
    one = _divide(diff*x + slope*xx + (g+r-1)*second, r*(g+h))
    zero = _divide(diff*z + slope*x + (g+r)*one, g*(r-h))
    return zero, one, second-h*one


def _reflected(m, o, g, r, h, width):
    """Equality only for balanced populations and 2h=r-g.

    Reflection gives 2*sum(x) = g*Z on the diagonal. Keep Z and twice
    sum(x*y) instead of three moments, with a single integral division.
    At the seed one sample is empty, hence the product moment is zero.
    """
    t, u = m//2, o//2
    warm = min(g, r)
    g -= warm
    r -= warm
    z = _diag(g, r, h, t, t, u, u)[0]
    twice = 0
    for i in range(warm+width):
        if i >= warm:
            if z < 0:
                raise ArithmeticError("negative reflected count")
            yield 0, z, None
        if i+1 == warm+width:
            return
        twice += (2*t*(u-h) - (t+u)*g)*z
        num = (m+o+1)*twice - (t+u-g-h)*(m-g)*(o-r)*z
        g += 1
        r += 1
        z = _divide(num, g*r*(g+h))


def _diagonals(m, t, o, u, g, r, h, width, *, compact=False):
    """Strict lower count, equality and total for consecutive draw pairs.

    When both samples grow, the net change across the boundary is
      (m-g)*((u-h)*Z-X) - (r+1)*X_next.
    Here Z,X are the mass and first x-moment of y=x+h. Count the
    equality pairs after removing the last two sampled positions, then
    cancel the flows crossing the strict cut in opposite directions.
    This avoids tracking a second diagonal. For balanced errors with
    2h=r-g the map (x,y) -> (g-x,r-y) also gives both tails for free.
    """
    w, v = m-t, o-u
    symmetric = t == w and u == v and 2*h == r-g
    if symmetric and compact:
        yield from _reflected(m, o, g, r, h, width)
        return
    warm = min(g, r)
    g -= warm
    r -= warm
    den = comb(m, g)*comb(o, r)
    below = 0
    if not symmetric:
        if g:
            below = _below(Draw(m,t,g), -h, den, Binomials(), "seed")
        else:
            below = den - _below(Draw(o,u,r), h+1, den, Binomials(), "seed")
    at = _diag(g, r, h, t, w, u, v)
    for i in range(warm+width):
        if i >= warm:
            if compact:
                # The sweep checks the segment total independently. In
                # symmetric cases it reconstructs both tails from equality.
                if below < 0 or at[0] < 0:
                    raise ArithmeticError("negative diagonal count")
                yield below, at[0], None
            elif symmetric:
                left = den-at[0]
                if left & 1:
                    raise ArithmeticError("unequal reflected tails")
                below = left >> 1
            if not compact:
                if below < 0 or at[0] < 0 or below+at[0] > den:
                    raise ArithmeticError("invalid diagonal counts")
                yield below, at[0], den
        if i+1 == warm+width:
            return
        head = (m-g)*(o-r)
        z, x, _ = at
        g += 1
        r += 1
        if not compact:
            den = _divide(den*head, g*r)
        at = _advance(at, g, r, h, t, w, u, v)
        if not symmetric:
            if r <= h:
                below = 0
            else:
                delta = (m-g+1)*((u-h)*z-x) - r*at[1]
                below = _divide(below*head + delta, g*r)


def _join(left, right):
    p, q, l, e = left
    a, b, u, v = right
    common = gcd(p, b)
    x, y = b//common, p//common
    return a*y, q*x, l*x+u*y, e*x+v*y


def _segment(plan, budget, first, last, start, offset, exchange):
    """Two conditional counts and an independent outer normalization check."""
    a, b = plan.pair.left, plan.pair.right
    m, o, u = a.m, b.m-a.m, b.t-a.t
    r = b.d-first
    symmetric = 2*a.t == m and 2*u == o and 2*offset == r-start
    blocks = []
    stream = _diagonals(m, a.t, o, u, start, r, offset, first-last+1, compact=True)
    for j, (low, tie, _) in zip(range(first,last-1,-1), stream, strict=True):
        budget.new_state(len(blocks))
        g = start+first-j
        # Ratio of C(m,j)/C(m,g) at consecutive prefix lengths.
        p, q = (j*(g+1), (m-j+1)*(m-g)) if j > last else (1,1)
        part = p, q, low*q, tie*q
        length = first-j+1
        while length % 2 == 0:
            part = budget.combine(_join, blocks.pop(), part)
            length >>= 1
        blocks.append(part)
    del part
    block = blocks.pop()
    while blocks:
        block = budget.combine(_join, blocks.pop(), block)
    if budget.live != 1:
        raise ArithmeticError("unfinished prefix reduction")
    _, q, low, tie = block
    den = comb(m, start)*q
    # Independently sum the outer distribution over this whole segment.
    # This replaces a second diagonal and a full normalizer at each step.
    if exchange:
        num = comb(b.d, first)*comb(b.m-b.d, m-first)
        den *= comb(o, r)
        initial = num
        params = b.m-b.d, m, b.d-m, m-first, m-last+1
    else:
        num = comb(m, first)
        initial = num*comb(o, r)
        params = o, b.d, m-b.d, r, b.d-last+1
    _, base, weight = _series(*params)
    full = _divide(initial*weight, base)
    eq = Fraction(tie*num, den)
    lt = (full-eq)/2 if symmetric else Fraction(low*num, den)
    if min(lt, eq, full-lt-eq) < 0:
        raise ArithmeticError("invalid segment mass")
    budget.hold(0)
    return lt, eq, full


def _sweep(plan, budget, segments, reserve):
    """Sum integer counts using relative prefix weights and a balanced product tree."""
    a, b = plan.pair.left, plan.pair.right
    budget.charge(reserve)
    o = b.m-a.m
    exchange = 5*o+6 <= min(b.d, b.m-b.d)
    lt = eq = count = 0
    for segment in segments:
        low, tie, full = _segment(plan, budget, *segment, exchange)
        lt += low
        eq += tie
        count += full
    total = comb(b.m, a.m if exchange else b.d)
    if count != total or min(lt, eq, total-lt-eq) < 0:
        raise ArithmeticError("invalid prefix mass")
    result = (lt/total, eq/total, (total-lt-eq)/total)
    return result[::-1] if plan.reverse else result


def nested(plan, budget, cost=None):
    """Use the faster plan only if its full reservation fits the selected budget."""
    work = (cost or plan.estimate()).work
    if plan.sweep_work() <= work:
        return _sweep(plan, budget, plan.segments(), work)
    return _bands(plan, budget)
