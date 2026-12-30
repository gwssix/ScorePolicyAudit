# Decision and allocation rules

For a requested fraction `r` and `N` observations, the slot count is `floor(r × N + 0.5)`. Coverage is `1 − k/N`. Scores at the cutoff are positive.

| Rule | Priority |
| --- | --- |
| Random | All rows share the same weight `k/N` |
| Closest | Increasing distance to the cutoff |
| Highest | Decreasing score |
| Highest-below | Decreasing score among scores strictly below the cutoff |

If only `d` slots remain for `m` tied rows, each receives weight `d/m`. An error contributes `1 − weight` to the expected remaining error count. A partial boundary yields separate attainable bounds for false negatives and false positives. Their extrema can require different assignments.

When comparing rules under [one shared random order](Contrast.md), subtracting marginal bounds yields outer limits. The enhanced calculation uses the common rows and their error count to determine which endpoints can occur together.

A shortage under Highest-below has its own status. Reducing the slot count would change the comparison. See the [example](Usage.md) and [verification matrix](#verification-matrix).

## Design principles

Make decisions before joining evaluation labels. Align by observation ID and declare allowed changes. Retain the original denominators and registered precision. Switching between decimal and binary64 representations can change a tie boundary. Never use file order to settle a tie.

For rule comparisons, specify whether the rules share a uniform order or use independent orders. Keep equality separate from reversals. Report an unavailable probability explicitly. The [contrast guide](Contrast.md) explains numerical limits.

The [four-row references](../examples/expected.json) contain hand calculations. The [subset oracle](../benchmarks/oracle.py) enumerates eligible subsets independently. Derive the expected values before testing a new implementation.

## Verification matrix

| Layer | Acceptance criterion | Evidence to reproduce |
| --- | --- | --- |
| Decision logic | Exact calls at the cutoff and stable string keys | [Threshold](../tests/test_threshold.py) and [input](../tests/test_input.py) checks |
| Four-row allocation | 176,000 feasible settings, 24,000 expected refusals, zero mismatches | [Independent enumerator](../benchmarks/oracle.py) and [comparison driver](../benchmarks/exhaustive.py) |
| Model substitution | Explicit fields, identical policy, four error events, protected inputs and disk parity | [Model comparison tests](../tests/test_model_comparison.py) |
| Ordering | Permutations preserve aligned results | [Permutation tests](../tests/test_permutations.py) |
| Replay | A changed artifact fails at the appropriate stage | [Replay checks](../tests/test_replay.py) |
| Saved paths | All three operations resolve four path forms and check the actual folder name | [Path checks](../tests/test_run_paths.py) |
| Version compatibility | Three 1.0.0 writer wheels, unknown fingerprints, strict mode, historical records, recalculation, write failures and concurrency | [Replay compatibility](../tests/test_replay_compatibility.py) |
| Rule contrasts | Fixed orientation, status precedence, atomic writes and label handling | [Contrast tests](../tests/test_contrast.py) |
| Input integrity | Recomputed allocations, protected fields and complete tables agree | [Negative controls](../tests/test_contrast_validation.py) |
| Probability engines | Both rank couplings, resource preflight, exact reference cases, nonzero rare tails and saved output | [Engine checks](../tests/test_contrast_engines.py) and [worked example](../examples/rank_couplings.py) |
| Shared ranks | Attainable limits and sign masses match direct permutation counts | [Independent orders and limits](../tests/test_contrast_math.py) |
| Audit | Eligibility, saved and in-memory inputs, bidirectional movement, blocked results, explicit replay and CLI | [Audit checks](../tests/test_audit.py) |
| Packaging | Installed metadata, readable schemas, synthetic comparison and artifact checks | [Distribution checks](../tests/test_distribution.py) and [packaging tests](../tests/test_packaging.py) |

Run the [source and installation checks](../README.md) separately. These tests measure software behaviour on synthetic data. Clinical effectiveness, user productivity and performance on other systems remain outside their scope.
