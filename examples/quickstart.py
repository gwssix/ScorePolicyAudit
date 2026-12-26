# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
from pathlib import Path
from tempfile import TemporaryDirectory

from scorepolicyaudit import (
    apply, compare, evaluate, freeze, load_labels, load_scores, register, replay,
)


def make_input(folder, split, rows):
    folder.mkdir()
    scores = "observation_id,score\n"
    labels = "observation_id,y_true\n"
    for key, score, label in rows:
        scores += f"{key},{score}\n"
        labels += f"{key},{label}\n"
    (folder / "scores.csv").write_text(scores, encoding="utf-8", newline="\n")
    (folder / "labels.csv").write_text(labels, encoding="utf-8", newline="\n")
    register(folder, {
        "task": "toy", "cohort": "batch", "unit": "item",
        "positive_definition": "class one", "window": "single",
        "split": split, "model": "example", "checkpoint": "v1",
        "fold": "0", "seed": "7", "scale": "probability",
        "transform": "identity", "precision": "decimal",
    })
    return folder


with TemporaryDirectory(dir=".") as tmp:
    root = Path(tmp)
    out = root / "output"
    source = make_input(root / "source", "validation", [
        ("v1", "0.90", 1), ("v2", "0.70", 1), ("v3", "0.50", 1),
        ("v4", "0.30", 1), ("v5", "0.20", 0),
    ])
    observations = [
        ("0001", "0.40", 1), ("0002", "0.60", 0),
        ("0003", "0.85", 1), ("0004", "0.15", 0),
    ]
    target = make_input(root / "target", "test", observations)
    policy = freeze(source, target_sensitivity="0.75")
    assert str(policy.cutoff) == "0.50"

    def run(folder):
        rows = apply(load_scores(folder), policy, withholding=("Closest", "0.25"))
        return evaluate(rows, load_labels(folder), out=out)

    first = run(target)
    alloc = first.rows.allocation
    assert (alloc.k, alloc.strict, alloc.m, alloc.d) == (1, 0, 2, 1)
    assert alloc.weights == (0.5, 0.5, 0.0, 0.0)
    fn = first.metrics["remaining_fn"].value
    fp = first.metrics["remaining_fp"].value
    assert (fn, fp) == (0.5, 0.5)
    check = replay(first.path, inputs=target, source=source, out=out)
    assert check["status"] == "PASS", check

    reverse = make_input(root / "reverse", "test", reversed(observations))
    strict = replay(first.path, inputs=reverse, source=source, out=out)
    assert strict["steps"]["target"] == "FAIL"
    same = compare(first, run(reverse), out=out)
    assert not same["score_hash_equal"]
    assert same["changed_ids"] == same["weight_changed_ids"] == []

    replacement = list(observations)
    replacement[0] = ("0001", "0.85", 1)
    replacement[2] = ("0003", "0.40", 1)
    other = run(make_input(root / "swap", "test", replacement))
    assert other.metrics == first.metrics
    diff = compare(first, other, allow_changes=("scores",), out=out)
    assert diff["changed_ids"] == ["0001", "0003"]
    assert diff["resolved_fn"] == ["0001"]
    assert diff["introduced_fn"] == ["0003"]

    print(f"cutoff={policy.cutoff} k={alloc.k} remaining_fn={fn} remaining_fp={fp}")
    print(f"replay={check['status']} reorder_changes={len(same['changed_ids'])} "
          f"swap_changes={len(diff['changed_ids'])}")
