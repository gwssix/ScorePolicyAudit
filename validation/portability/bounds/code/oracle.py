"""Exhaustive truth tables for paired binary errors on a common label vector."""

from collections import Counter
from itertools import product


def enumerate_all() -> dict[tuple[int, int, int], Counter[tuple[int, int, int, int, int]]]:
    """Count ordered vector pairs by (n, a, b) and then by (I, R, C, T, D)."""
    tables = {}
    for n in range(9):
        # The empty vector contributes one ordered pair when n is zero.
        vectors = [(bits, sum(bits)) for bits in product((0, 1), repeat=n)]
        for left, a in vectors:
            for right, b in vectors:
                newly_wrong = resolved = both_wrong = both_correct = changes = 0
                for err_a, err_b in zip(left, right, strict=True):
                    if err_a:
                        if err_b:
                            both_wrong += 1
                        else:
                            resolved += 1
                    elif err_b:
                        newly_wrong += 1
                    else:
                        both_correct += 1
                    # With two classes and a shared label, disagreement flips correctness.
                    if err_a != err_b:
                        changes += 1

                key = (n, a, b)
                if key not in tables:
                    tables[key] = Counter()
                outcome = (newly_wrong, resolved, both_wrong, both_correct, changes)
                tables[key][outcome] += 1
    return tables
