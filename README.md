# ScorePolicyAudit

**Version 1.0.0** · Python 3.11 or later · MIT · No runtime dependencies outside the standard library

Two classifiers can miss the same number of positives and miss different people. ScorePolicyAudit checks whether two runs can be compared, identifies changed decisions and separates new errors from resolved ones. It can also calculate expected errors when a fixed number of predictions go to review.

Use saved binary scores. The package does not train models or predict what happens after review.

## Inspect this local build

See the [build record](BUILD_RECORD.md) for attribution, development history and the scope of the installation evidence. This is a local review copy. No public release is claimed.

- [Six local archives](archives/) and [checksums](archives/SHA256SUMS.txt)
- [Reproduction guide](reproduction/README.md) and [analysis plan](reproduction/extensions/PROTOCOL.md)
- [Worked example](docs/Usage.md) and [API manual](docs/API.md)

For the full study, use the checkout option in the reproduction guide. Use the release option only after the versioned files are published and available. For offline verification, supply the three previously obtained reference inputs with the inputs option. The frozen source ZIP contains the developer version of this README.

## Try it in a fresh environment

Install the local wheel from the directory containing it. A checkout can instead be installed from its root with `python -m pip install .`. For a source archive, pass `scorepolicyaudit-1.0.0.tar.gz` to pip. A source build requires setuptools 80.9 or later. No public package index or DOI is required.

```text
python -m pip install --no-index --no-deps ./scorepolicyaudit-1.0.0-py3-none-any.whl
python -m scorepolicyaudit demo
```

The example below uses only the two synthetic tables in the installation. Run it from any working directory.

```python
from importlib.resources import files
import scorepolicyaudit as sr

policy = sr.freeze(cutoff="0.50", reason="synthetic example")
def run(model):
    folder = files("scorepolicyaudit") / "samples" / model
    rows = sr.apply(sr.load_scores(folder), policy)
    return sr.evaluate(rows, sr.load_labels(folder))

diff = sr.compare(run("alpha"), run("beta"), allow_changes=["model", "scores"])
print(diff["resolved_fn"], diff["introduced_fn"])
```

Expected output with the four synthetic observations included in the installation

```text
['A'] ['C']
```

Both models miss one positive. Model beta corrects the miss on A and introduces a miss on C. The total alone hides the exchange. The comparison explicitly permits a model and score change. A different task, observation set or label still fails validation.

## Decide what to compare

Keep the two runs in memory for this continuation of the example.

```python
left, right = run("alpha"), run("beta")
allowed = ("model", "scores")
check = sr.check_eligibility(left, right, allow_changes=allowed)
assert check["eligible"]
report = sr.audit_report(left, right, allow_changes=allowed)
print(sr.format_report(report))
```

The total shows one error introduced, one resolved, a net change of zero and two decisions changed. The example has no saved records to replay. Its replay status is `not_checked`.

| Question | Function | Interpretation |
| --- | --- | --- |
| Can these runs be compared? | `check_eligibility` | Inspect allowed fields, observed differences and specific reasons for a block. |
| Where did decisions or weights change? | `compare` | Keep the ID-level result in a protected local folder. |
| Did the original files produce these results? | `replay` | Check each original input and recalculate the saved run. |
| How much error moved in either direction? | `audit_report` | Report aggregate increases and decreases, the net change and how much cancels. |
| Do two rules tie after random allocation? | `contrast_bounds` | Compare eligible rules at fixed scores, threshold and quota under a stated coupling. |

With two saved runs, the command below checks a declared rule change and then recomputes both runs. Replace the directory names with your own. Use `--sources` for validation-derived thresholds. Each manual side takes `-` when the other side requires a source.

```text
python -m scorepolicyaudit check run-left run-right --allow rule
python -m scorepolicyaudit report run-left run-right --allow rule --inputs input-left input-right --json
```

Models and policy rules answer different questions. A change of model and scores permits an error comparison. It cannot establish a rule-only probability contrast. A shortage, an unevaluated outcome and a resource limit each have a separate status. Read statuses before values.

## Work with your own tables

1. Register `scores.csv` with string `observation_id` and finite `score`. Keep optional `labels.csv` separate. Record the task, cohort, split, units, model, score scale and transformation.
2. Choose a manual cutoff with a reason or freeze one from a separate validation set. Apply it to the target scores. A score equal to the cutoff is positive.
3. Evaluate and save the run. A label file must match every observation exactly once. Keep the original inputs, policy, software build and run folder together.
4. Specify permitted changes explicitly. Use preflight before interpreting counts. The aggregate report omits IDs, but small counts may still be identifying. Review outputs before sharing.

Read the [worked example](docs/Usage.md), [API guide](docs/API.md), [probability methods](docs/Contrast.md), [replay rules](docs/RELIABILITY.md), [architecture](ARCHITECTURE.md) and [troubleshooting guide](docs/Troubleshooting.md) in the source distribution.

## Verify a source checkout

Run the following commands from the source root after installing a wheel or source archive in a clean environment. The exhaustive enumeration is separate from the unit tests.

```text
python -I -B tools/check_install.py
python -I -B -m unittest discover -s tests -t . -v
python -I -B examples/verify_install.py
python -B -m benchmarks.exhaustive
```

[Contributing](CONTRIBUTING.md) describes the build and independent checks. Read [data handling](docs/SECURITY.md) before reporting issues.

The original [MIT notice](LICENSE.txt) is retained.