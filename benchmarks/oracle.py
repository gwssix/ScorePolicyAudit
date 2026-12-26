# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Independent four-row reference for synthetic policies. Only the standard library is used.

For every size-k subset, compute its total utility. Every maximizing subset
counts once. The draws directly yield error distributions and selection
frequencies, without ranking rows or applying a boundary formula.
"""

from fractions import Fraction
from functools import lru_cache
from itertools import combinations, product
from typing import NamedTuple

SCORES = (0.125, 0.375, 0.5, 0.625, 0.875)
RULES = ("Random", "Closest", "Highest", "Highest-below")
CUTOFF = 0.5


class Bounds(NamedTuple):
    minimum: int
    mean: Fraction
    maximum: int


class Expected(NamedTuple):
    decisions: tuple[int, ...]
    weights: tuple[Fraction, ...]
    fn: Bounds
    fp: Bounds
    mpr: Fraction | None
    fp_per_1000: Fraction
    wpf: Fraction | None
    coverage: Fraction


@lru_cache(maxsize=20)
def _draws(scores, k, rule):
    # The grid is exactly representable in eighths, even after summing four terms.
    candidates = []
    for withheld in combinations(range(4), k):
        if rule == "Highest-below" and any(scores[i] >= CUTOFF for i in withheld):
            continue
        if rule == "Random":
            utility = 0
        elif rule == "Closest":
            utility = -sum(abs(scores[i] - CUTOFF) for i in withheld)
        else:
            utility = sum(scores[i] for i in withheld)
        candidates.append((utility, withheld))
    if not candidates:
        return None
    best = max(u for u, _ in candidates)
    choices = [subset for u, subset in candidates if u == best]
    frequencies = tuple(Fraction(sum(i in s for s in choices), len(choices)) for i in range(4))
    return choices, frequencies


def _distribution(values):
    return Bounds(min(values), Fraction(sum(values), len(values)), max(values))


def oracle(scores, labels, k, rule):
    """Return the exact reference, or None for an infeasible quota."""
    scores, labels = tuple(scores), tuple(labels)
    if len(scores) != 4 or any(s not in SCORES for s in scores):
        raise ValueError("Expected four scores from the predefined grid")
    if len(labels) != 4 or any(y not in (0, 1) for y in labels):
        raise ValueError("Expected four binary labels")
    if type(k) is not int or k not in range(5) or rule not in RULES:
        raise ValueError("Invalid quota or rule")
    draws = _draws(scores, k, rule)
    if draws is None:
        return None
    choices, frequencies = draws
    decisions = tuple(int(s >= CUTOFF) for s in scores)
    fn, fp, withheld_positive = [], [], 0
    for subset in choices:
        # Count realized errors on each retained subset; no expected weights here.
        retained = [(y, decisions[i]) for i, y in enumerate(labels) if i not in subset]
        fn.append(retained.count((1, 0)))
        fp.append(retained.count((0, 1)))
        withheld_positive += sum(labels[i] for i in subset)
    total_positive = sum(labels) * len(choices)
    return Expected(
        decisions, frequencies, _distribution(fn), _distribution(fp),
        Fraction(sum(fn), total_positive) if total_positive else None,
        Fraction(1000 * sum(fp), 4 * len(choices)),
        Fraction(withheld_positive, total_positive) if total_positive else None,
        Fraction(4 - k, 4),
    )


def cases():
    """Yield all ordered score/label assignments for every quota and rule."""
    for scores in product(SCORES, repeat=4):
        for k, rule in product(range(5), RULES):
            for labels in product((0, 1), repeat=4):
                yield scores, labels, k, rule, oracle(scores, labels, k, rule)


if __name__ == "__main__":
    total = infeasible = 0
    for _, _, k, rule, expected in cases():
        total += 1
        if expected is None:
            infeasible += 1
            if rule != "Highest-below":
                raise AssertionError("Unexpected infeasible policy")
        elif sum(expected.weights) != k:
            raise AssertionError("Selection frequencies do not conserve the quota")
    print(f"Oracle only: total={total} feasible={total - infeasible} unavailable={infeasible}")
