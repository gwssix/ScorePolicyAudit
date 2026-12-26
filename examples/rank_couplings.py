# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Compare a shared queue with fresh random ranks using five synthetic rows."""
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.fixtures import write
from scorepolicyaudit import apply, contrast_bounds, evaluate, freeze, load_labels, load_scores


def main():
    with TemporaryDirectory() as root:
        path = write(Path(root) / "sample", ids=("01", "1", "3", "4", "5"),
                     values=(".9", ".9", ".8", ".1", ".1"), labels=(0, 1, 0, 0, 0))
        scores, labels = load_scores(path), load_labels(path)
        policy = freeze(cutoff=".50", reason="synthetic operating point")

        def run(rule):
            return evaluate(apply(scores, policy, withholding=(rule, ".2")), labels)

        highest, random = run("Highest"), run("Random")
        print("Random minus Highest, remaining FP")
        for coupling, expected in [("shared_rank", "0.1"), ("independent", "0.2")]:
            result = contrast_bounds(highest, random, coupling=coupling, probability_method="auto")
            if result["status"] != "ok":
                raise RuntimeError(result["reason"])
            mean, p = result["bounds"]["mean"], result["probability"]
            assert mean == "0.1" and p["reversal"] == expected
            assert sum(Decimal(p[k]) for k in ("lt", "eq", "gt")) == 1
            print(coupling, result["used_method"], f"mean={mean}", f"lt={p['lt']}",
                  f"eq={p['eq']}", f"gt={p['gt']}", f"reversal={p['reversal']}")


if __name__ == "__main__":
    main()
