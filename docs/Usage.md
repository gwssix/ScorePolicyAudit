# Audit a fixed threshold on four synthetic observations

This example answers three questions.

1. Which threshold gives at least 75% sensitivity on a separate validation set?
2. What happens when two observations tie for the last withholding slot?
3. Can the same error counts hide a different set of decisions?

## Run the example

Follow the [quick start](../README.md) in a writable copy of the repository. The [executable example](../examples/quickstart.py) contains the block below. The example uses the package and the Python standard library. It creates an isolated temporary folder under the current directory and removes it upon exit.

```python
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
```

Expected output

```text
cutoff=0.50 k=1 remaining_fn=0.5 remaining_fp=0.5
replay=PASS reorder_changes=0 swap_changes=2
```

## Verify the arithmetic by hand

**Threshold.** Three of four positive validation examples must score at or above the cutoff. The third largest positive score is 0.50. Raising that cutoff would miss the sensitivity goal. This goal applies to the validation set alone.

**Withholding.** At a rate of 0.25 exactly one of the four test observations is withheld. Two scores are each 0.10 away from the cutoff in decimal arithmetic. The equal weighting gives each a one-half chance of occupying that slot.

| Synthetic ID | Score | Truth | Decision | Withholding weight | Remaining FN | Remaining FP |
|---|---:|---:|---:|---:|---:|---:|
| 0001 | 0.40 | 1 | 0 | 0.5 | 0.5 | 0 |
| 0002 | 0.60 | 0 | 1 | 0.5 | 0 | 0.5 |
| 0003 | 0.85 | 1 | 1 | 0 | 0 | 0 |
| 0004 | 0.15 | 0 | 0 | 0 | 0 | 0 |

Withholding 0001 leaves one false positive. Withholding 0002 leaves one false negative. The expected remaining counts are 0.5 each. Each has a range of 0 to 1, yet neither choice removes both errors. Coverage is 3/4, MPR is 0.5/2 and FP per 1,000 is 1,000 × 0.5/4 = 125.

**Order and substitution.** The reverse copy has different bytes, so strict replay must reject it. A fresh run on that registered copy has identical values by ID. Swapping scores between the two positive observations keeps all aggregate metrics fixed. The false negative moves from 0001 to 0003, changing 2/4 decisions.

## Adapt the workflow

- Write each input version into its own directory. Keep a stable string key for each observation and supply the same group identifiers across splits when repeated observations are possible.
- Register the original score precision. Changing from decimal to floating point can change a tie. A model's display precision may discard distinctions present in its saved scores.
- Without target labels, register with `labeled=False` and call `evaluate(rows, out=out)`. Decisions and weights are available. Error metrics require labels.
- For a predefined threshold, use `freeze(cutoff="0.50", reason="fixed in protocol")` and omit `source` from replay. To compare rules, evaluate the same scores twice at the same rate and use `allow_changes=("rule",)`.
- To retain the artifacts, replace the temporary folder with a fresh persistent directory and preserve both input directories as well as the output. Keep the generated run directory names unchanged. The [API reference](API.md) lists the files to inspect.

## Compare all four rules

Run `python -B -m examples.policies` from the repository root with the same interpreter and source path. The first check evaluates without labels and replays the score-only run. The second uses four scores (0.375, 0.625, 0.875, 0.125), labels (1, 0, 1, 0), cutoff 0.5 and one slot. The first item is a false negative and the second is a false positive.

| Rule | Expected remaining FN | Expected remaining FP | Explanation |
|---|---:|---:|---|
| Random | 0.75 | 0.75 | Each row has a 1/4 chance of being withheld. |
| Closest | 0.5 | 0.5 | The two errors share the last slot equally. |
| Highest | 1 | 1 | The highest score is a true positive. |
| Highest-below | 0 | 1 | The first row takes the slot. |

Comparing Random to Closest changes four weights but no classifications. Raising the Highest-below quota to three leaves only two eligible observations. The example checks for missing weights and the explicit metric status.

## Inspect a persistent run

Run `python -B -m examples.demo` and open the printed output folder. Read the policy and record together. Inspect denominators and status in metrics.csv before interpreting a value. The check folder contains validation.json. A comparison folder contains a summary and row changes. In this separate example the validation goal is 90% and the selected cutoff is 0.45. The manual score-swap comparison uses 0.5 and changes A and C. Keep the original folders together for future replay.
