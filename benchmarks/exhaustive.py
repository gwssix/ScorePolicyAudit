# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Compare every four-row assignment with an independent subset enumeration."""

import json
import math
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from scorepolicyaudit import apply, evaluate, freeze, load_labels, load_scores
from examples.fixtures import write
from .oracle import CUTOFF, RULES, cases

TOLERANCE = 1e-12
RESULTS = ("remaining_fn", "remaining_fp", "fn_min", "fn_max", "fp_min", "fp_max",
           "mpr", "wpf", "fp_per_1000", "coverage")


def _check(run, scores, labels, k, rule, expected):
    """Report field failures once per condition, and maximum finite absolute error."""
    wrong = set()
    maximum = 0.0

    def close(field, observed, reference):
        nonlocal maximum
        if observed is None or not math.isfinite(observed):
            wrong.add(field)
            return
        delta = abs(observed - float(reference))
        maximum = max(maximum, delta)
        if delta > TOLERANCE:
            wrong.add(field)

    metrics, allocation = run.metrics, run.rows.allocation
    pred = tuple(int(x >= CUTOFF) for x in scores)
    pairs = list(zip(labels, pred))
    n, p = len(labels), sum(labels)
    counts = dict(n=n, p=p, k=k, tp=pairs.count((1, 1)), tn=pairs.count((0, 0)),
                  fn=pairs.count((1, 0)), fp=pairs.count((0, 1)))
    if run.rows.decisions != pred:
        wrong.add("decisions")
    if (allocation.rule, allocation.k) != (rule, k):
        wrong.add("allocation")
    for key, count in counts.items():
        m = metrics[key]
        if (m.numerator, m.denominator, m.value, m.status) != (count, 1, count, "ok"):
            wrong.add(key)

    weights = allocation.weights
    if expected is None:
        if weights is not None:
            wrong.add("availability")
        for key in RESULTS:
            m = metrics[key]
            if (m.value, m.numerator, m.status) != (None, None, "insufficient_candidates"):
                wrong.add(key)
        return wrong, maximum

    if weights is None or len(weights) != n or not all(0 <= v <= 1 for v in weights):
        wrong.add("weights")
    else:
        for observed, reference in zip(weights, expected.weights):
            close("weights", observed, reference)
        close("weight_sum", math.fsum(weights), k)
    for key, bounds in (("fn", expected.fn), ("fp", expected.fp)):
        for suffix, count in (("_min", bounds.minimum), ("_max", bounds.maximum)):
            m = metrics[key + suffix]
            if (m.numerator, m.denominator, m.value, m.status) != (count, 1, count, "ok"):
                wrong.add(key + suffix)

    for key, reference, denominator in (
        ("remaining_fn", expected.fn.mean, 1), ("remaining_fp", expected.fp.mean, 1),
        ("mpr", expected.mpr, p), ("wpf", expected.wpf, p),
        ("fp_per_1000", expected.fp_per_1000, n), ("coverage", expected.coverage, n)
    ):
        m = metrics[key]
        if reference is None:
            if (m.value, m.numerator, m.denominator, m.status) != (None, 0, 0, "zero_denominator"):
                wrong.add(key)
            continue
        if m.denominator != denominator or m.status != "ok":
            wrong.add(key)
        close(key, m.value, reference)
        close(key + "_numerator", m.numerator, reference * denominator)
    return wrong, maximum


def run():
    """Parse 625 independent score tables and 16 label tables once, then run all pairs."""
    policy = freeze(cutoff=CUTOFF, reason="four-row exhaustive check")
    by_rule = {rule: dict(feasible=0, unavailable=0, mismatches=0) for rule in RULES}
    fields, first_failures = Counter(), []
    total = feasible = unavailable = mismatches = 0
    max_abs_error = 0.0
    Path("runs").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="runs") as directory:
        root = Path(directory)
        labels_by_value = {
            y: load_labels(write(root / f"labels-{i}", labels=y))
            for i, y in enumerate(product((0, 1), repeat=4))
        }
        previous = None
        for scores, labels, k, rule, expected in cases():
            if scores != previous:
                target = load_scores(write(root / f"scores-{total}", values=scores, labels=None))
                previous = scores
            total += 1
            try:
                rows = apply(target, policy, withholding=(rule, k / 4))
                result = evaluate(rows, labels_by_value[labels])
                if rows.allocation.weights is None:
                    unavailable += 1
                    by_rule[rule]["unavailable"] += 1
                else:
                    feasible += 1
                    by_rule[rule]["feasible"] += 1
                failures, error = _check(result, scores, labels, k, rule, expected)
                max_abs_error = max(max_abs_error, error)
            except Exception as exc:
                # A rejected condition is a failure. Keep checking all later cases.
                failures = {"exception." + type(exc).__name__}
            if failures:
                mismatches += 1
                by_rule[rule]["mismatches"] += 1
                fields.update(failures)
                if len(first_failures) < 5:
                    first_failures.append(dict(index=total, rule=rule, k=k, fields=sorted(failures)))

    passed = (total, feasible, unavailable, mismatches) == (200000, 176000, 24000, 0)
    return dict(total=total, feasible=feasible, unavailable=unavailable,
                mismatches=mismatches, max_abs_error=max_abs_error, tolerance=TOLERANCE,
                by_rule=by_rule, failures_by_field=dict(fields), first_failures=first_failures,
                status="PASS" if passed else "FAIL")


if __name__ == "__main__":
    summary = run()
    print(json.dumps(summary, indent=2, sort_keys=True))
    raise SystemExit(summary["status"] != "PASS")
