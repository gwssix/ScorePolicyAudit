# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""The example answers are fixed by hand, independently of file and label order."""

import json
import unittest
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from scorepolicyaudit import apply, compare, evaluate, freeze, load_labels, load_scores
from examples.fixtures import write


class Permutations(unittest.TestCase):
    def test_all_orders_of_examples_a_and_b(self):
        ref = json.loads((Path(__file__).resolve().parents[1] / "examples/expected.json").read_bytes())
        a, b, ids = ref["A"], ref["B"], ref["ids"]
        policy = freeze(cutoff=ref["cutoff"], reason="four-row permutation test")
        orders = list(permutations(range(4)))
        self.assertEqual(len(orders), 24)
        Path("runs").mkdir(exist_ok=True)
        with TemporaryDirectory(dir="runs") as directory:
            root = Path(directory)
            for i, order in enumerate(orders):
                with self.subTest(example="A", order=order):
                    runs = []
                    for j in (1, 2):
                        # Reverse the second order so a positional zip cannot pass.
                        indices = order if j == 1 else order[::-1]
                        path = write(root / f"{i}-{j}", ids=ids, labels=ref["labels"],
                                     values=ref[f"scores_{j}"], order=indices)
                        scores, labels = load_scores(path), load_labels(path)
                        rows = apply(scores, policy)
                        self.assertEqual(dict(zip(scores.ids, rows.decisions)),
                                         dict(zip(ids, a[f"decisions_{j}"])))
                        self.assertEqual(rows.allocation.weights, (0, 0, 0, 0))
                        result = evaluate(rows, labels, out=root)
                        for name, expected in a["confusion_both"].items():
                            self.assertEqual(result.metrics[name].value, expected)
                        runs.append(result)
                    delta = compare(*runs, allow_changes=["scores"])
                    for key in ("changed_ids", "introduced_fn", "resolved_fn",
                                "introduced_fp", "resolved_fp"):
                        self.assertCountEqual(delta[key], a[key])
                    self.assertEqual(delta["decision_change_rate"], a["decision_change_rate"])

                if not runs:
                    continue  # The failed A subtest already recorded the fixture error.
                for rule, expected in b["policies"].items():
                    with self.subTest(example="B", order=order, rule=rule):
                        base = runs[0]
                        scores = base.rows.scores
                        rows = apply(scores, policy, withholding=(rule, b["rate"]))
                        allocation = rows.allocation
                        self.assertEqual(dict(zip(scores.ids, rows.decisions)),
                                         dict(zip(ids, a["decisions_1"])))
                        self.assertEqual(dict(zip(scores.ids, allocation.weights)),
                                         dict(zip(ids, expected["weights"])))
                        self.assertEqual(allocation.k, b["k"])
                        self.assertEqual(sum(allocation.weights), b["k"])
                        if rule == "Closest":
                            self.assertEqual((allocation.strict, allocation.m, allocation.d), (0, 2, 1))
                        metrics = evaluate(rows, base.labels).metrics
                        for key in ("n", "p", "k", "coverage"):
                            self.assertEqual(metrics[key].value, b[key])
                        for key, den in (("mpr", b["p"]), ("wpf", b["p"]),
                                         ("fp_per_1000", b["n"]), ("coverage", b["n"])):
                            value = b["coverage"] if key == "coverage" else expected[key]
                            metric = metrics[key]
                            self.assertEqual((metric.numerator, metric.denominator, metric.value,
                                              metric.status), (value * den, den, value, "ok"))
                        for key in ("fn", "fp"):
                            names = (key + "_min", "remaining_" + key, key + "_max")
                            for name, value in zip(names, expected[key]):
                                metric = metrics[name]
                                self.assertEqual((metric.numerator, metric.denominator, metric.value),
                                                 (value, 1, value))
