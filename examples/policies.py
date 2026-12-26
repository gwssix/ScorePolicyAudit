# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Compare four withholding rules, then inspect an unavailable budget."""
from pathlib import Path
from tempfile import TemporaryDirectory

from scorepolicyaudit import apply, compare, evaluate, freeze, load_labels, load_scores, replay
from examples.fixtures import write


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = write(root / "test")
        unlabeled = write(root / "blind", labels=None)
        policy = freeze(cutoff="0.5", reason="fixed in the synthetic protocol")
        blind = evaluate(apply(load_scores(unlabeled), policy), out=root)
        assert not blind.metrics and not (blind.path / "metrics.csv").exists()
        assert replay(blind.path, inputs=unlabeled)["status"] == "PASS"
        scores = load_scores(target)
        labels = load_labels(target)
        runs = {}
        # Manual expectations on A (FN), B (FP), C (TP) and D (TN).
        expected = {"Random": (.75, .75), "Closest": (.5, .5),
                    "Highest": (1, 1), "Highest-below": (0, 1)}
        for rule, values in expected.items():
            rows = apply(scores, policy, withholding=(rule, "0.25"))
            run = evaluate(rows, labels, out=root)
            runs[rule] = run
            errors = tuple(run.metrics["remaining_" + key].value for key in ("fn", "fp"))
            assert errors == values and run.metrics["coverage"].value == .75
            print(rule, *errors)
        delta = compare(runs["Random"], runs["Closest"], allow_changes=("rule",), out=root)
        assert not delta["changed_ids"] and len(delta["weight_changed_ids"]) == 4
        rows = apply(scores, policy, withholding=("Highest-below", "0.75"))
        result = evaluate(rows, labels)
        assert rows.allocation.weights is None
        assert result.metrics["coverage"].status == "insufficient_candidates"
        print("Candidate shortage detected")


if __name__ == "__main__":
    main()
