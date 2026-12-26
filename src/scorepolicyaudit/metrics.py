# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Expected errors use the original N and P, never the decided denominators."""
from math import fsum
from types import MappingProxyType
from .core import AuditError, Labels, Metric, Rows, Run
from .validation import aligned


def _metric(num, den=1, unit="count"):
    if num is None:
        return Metric(None, den, None, unit, "insufficient_candidates")
    if not den:
        return Metric(num, 0, None, unit, "zero_denominator")
    return Metric(num, den, num if den == 1 else num / den, unit, "ok")


def _bounds(errors, weights, allocation):
    # E counts errors before partial selection, t counts those at the partial edge.
    e = sum(weights[i] < 1 for i in errors)
    t = sum(0 < weights[i] < 1 for i in errors)
    m, d = allocation.m, allocation.d
    expected = fsum(1 - weights[i] for i in errors)
    if not m or d == m:
        return e, expected, e
    return e - min(d, t), expected, e - max(0, d - (m - t))


def _mix(whole, partial, share):
    """Correctly rounded sum of a repeated binary64 weight and whole units."""
    p, q = share.as_integer_ratio()
    return (whole*q + partial*p) / q


def _counts(pred, y, w, a):
    # All partial rows use exactly one share. Keep the general fsum
    # implementation for independently constructed, noncanonical inputs.
    share = a.d / a.m if a.m else 0.0
    fn = fp = done_fn = done_fp = tie_fn = tie_fp = done_pos = tie_pos = 0
    for label, decision, v in zip(y, pred, w, strict=True):
        if v == 1.0:
            if label:
                done_pos += 1
                if not decision:
                    done_fn += 1
                    fn += 1
            elif decision:
                done_fp += 1
                fp += 1
        elif v == 0.0:
            if label:
                if not decision:
                    fn += 1
            elif decision:
                fp += 1
        elif v == share and 0.0 < v < 1.0:
            if label:
                tie_pos += 1
                if not decision:
                    tie_fn += 1
                    fn += 1
            elif decision:
                tie_fp += 1
                fp += 1
        else:
            return None

    def limits(count, done, tied):
        e = count - done
        return (e - min(a.d, tied), _mix(e-tied, tied, 1.0-share),
                e - max(0, a.d - (a.m-tied)))
    return (fn, fp, limits(fn, done_fn, tie_fn), limits(fp, done_fp, tie_fp),
            _mix(done_pos, tie_pos, share))


def summarize(rows: Rows, y: tuple[int, ...]) -> dict[str, Metric]:
    a, pred = rows.allocation, rows.decisions
    n, p = len(y), sum(y)
    w = a.weights
    result1 = (_counts(pred, y, w, a) if n >= 4096 and w is not None
               and len(pred) == len(w) == n else None)
    if result1 is not None:
        fn_n, fp_n, (lo,rfn,hi), (low,rfp,high), withheld_pos = result1
    else:
        fn = [i for i in range(n) if y[i] and not pred[i]]
        fp = [i for i in range(n) if pred[i] and not y[i]]
        fn_n, fp_n = len(fn), len(fp)
        if w is not None:
            lo, rfn, hi = _bounds(fn, w, a)
            low, rfp, high = _bounds(fp, w, a)
            withheld_pos = fsum(w[i] for i in range(n) if y[i])
        else:
            lo = rfn = hi = low = rfp = high = withheld_pos = None
    result = {k: _metric(v) for k, v in dict(n=n,p=p,k=a.k,fn=fn_n,fp=fp_n,
              tp=p-fn_n,tn=n-p-fp_n).items()}
    result.update(remaining_fn=_metric(rfn), remaining_fp=_metric(rfp),
                  fn_min=_metric(lo), fn_max=_metric(hi),
                  fp_min=_metric(low), fp_max=_metric(high),
                  mpr=_metric(rfn,p,"fraction"), wpf=_metric(withheld_pos,p,"fraction"),
                  fp_per_1000=_metric(None if rfp is None else 1000*rfp,n,"per_1000"),
                  coverage=_metric(None if w is None else n-a.k,n,"fraction"))
    return result


def evaluate(rows: Rows, labels: Labels | None = None, *, out=None, reference=None) -> Run:
    """Join optional labels, compute error bounds and optionally save a new run."""
    if reference is not None and (not isinstance(reference,str) or not reference.strip()):
        raise AuditError("reference must be a run identifier")
    metrics = {} if labels is None else summarize(rows, aligned(rows.scores,labels))
    run = Run(rows,labels,MappingProxyType(metrics))
    if out is None:
        return run
    from .storage import save
    return save(run,out,reference)
