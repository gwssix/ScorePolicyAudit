"""Only new project logic. Inputs satisfy the pre-existing checked data contract."""
import math
from fractions import Fraction
import pandas as pd


def single_factor(allow):
    return "cutoff" not in allow or set(allow) == {"cutoff"}


def residual(folder, metadata, cutoff, rule, rate):
    scores = pd.read_csv(folder / "scores.csv", dtype={"observation_id": "string"},
                         converters={"score": float}, keep_default_na=False)
    scores = scores.set_index("observation_id", verify_integrity=True).score
    n = len(scores)
    rate = Fraction(rate)
    k = (2 * n * rate.numerator + rate.denominator) // (2 * rate.denominator)
    if rule == "Closest":
        priority = (scores - float(cutoff)).abs()
    elif rule == "Random":
        priority = scores * 0
    else:
        raise ValueError("unsupported rule")
    edge = priority.nsmallest(k).iloc[-1]
    full, tied = priority < edge, priority == edge
    d, m = int(k - full.sum()), int(tied.sum())
    weights = full.astype(float) + tied * (d / m)
    pred = scores >= float(cutoff)
    labels = pd.read_csv(folder / "labels.csv", dtype={"observation_id": "string"}, keep_default_na=False)
    actual = labels.set_index("observation_id", verify_integrity=True).y_true
    if set(actual.index) != set(scores.index):
        raise ValueError("different rows")
    actual = actual.reindex(pred.index).astype(bool)
    def interval(error):
        e, t = int((error & ~full).sum()), int((error & tied).sum())
        return e - min(t, d), math.fsum(1 - weights[error]), e - max(0, d - (m - t))
    return k, weights.to_dict(), interval(actual & ~pred), interval(~actual & pred)