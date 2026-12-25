# Comparing two withholding rules

This project inherits the original ScoreRuleDiff 1.1.0 contrast and the independent rankings and numerical methods introduced in the reviewed 1.2.0 development build. Record product name, version and calculation source fingerprint.

```python
from scorepolicyaudit import contrast_bounds

result = contrast_bounds(left, right, metric="remaining_fp", coupling="shared_rank",
                         probability_method="auto", out=None)
```

Only `left` and `right` are positional. Both must represent the same observations evaluated under the same fixed policy, apart from the withholding rule. The result concerns one **count** at a time. Define Δ as the residual count on the **right minus the left**. A negative value means fewer errors on the right.

## Five-row example

Run [the complete example](../examples/contrast_demo.py) from the source root using the [README instructions](../README.md). It registers synthetic scores, applies both policies before loading labels, saves and replays both runs, reads back the contrast and checks the reverse direction.

| Row | Score | Label | Base error |
| --- | ---: | ---: | --- |
| 01 | 0.9 | 0 | FP |
| 1 | 0.9 | 1 | None |
| 3 | 0.8 | 0 | FP |
| 4 | 0.1 | 0 | None |
| 5 | 0.1 | 0 | None |

With cutoff 0.50 and rate 0.20 there is one slot. Highest takes the first ranked of rows 01 and 1. Random takes the first ranked of all five. The two selections use the **same** random ordering of the five rows. Highest leaves 1.5 FPs on average and Random leaves 1.6.

```python
result = contrast_bounds(highest, random, out="runs")
if result["status"] == "ok":
    print(result["bounds"]["mean"], result["probability"]["reversal"])
```

Over all 120 equally likely orders, Random leaves fewer, equal or more FPs in 12, 84 and 24 orders respectively. Thus Δ ranges from -1 to 1, its mean is 0.1 and the strict reversal probability is 0.1. Swapping the inputs negates the mean and exchanges the negative and positive masses. The reversal probability remains 0.1.

### Choose a rank model

If both policies use a single shuffled review queue, choose `shared_rank`. If a new order is drawn for each policy, choose `independent`. The choice changes which outcomes can occur together. Each policy retains its own marginal distribution.

| Five-row example | Mean Δ | P(Δ < 0) | P(Δ = 0) | P(Δ > 0) |
| --- | ---: | ---: | ---: | ---: |
| Shared order | 0.1 | 0.1 | 0.7 | 0.2 |
| Independent orders | 0.1 | 0.2 | 0.5 | 0.3 |

Run `python -B -m examples.rank_couplings` from the installed source checkout to reproduce [both calculations](../examples/rank_couplings.py). Two independent runs of the same rule can differ when the boundary contains both errors and non-errors.

## Input contract

- Each argument accepts an evaluated `Run`, a run directory or its `record.json`. A `Run` with a path is read from disk. A memory-only run has a null run ID. The two input forms can be mixed. Both saved inputs follow the [run record compatibility rules](RELIABILITY.md), including earlier releases. An archived `contrast.json` is a result and cannot serve as a run.
- Use `remaining_fp` (default) or `remaining_fn`. Set `coupling` to `shared_rank` (default) or `independent`. Choose among Random, Closest, Highest and Highest-below. The no-withholding rule can enter a zero-rate contrast. A self-comparison is valid.
- The API validates both runs and aligns **all** rows by exact observation ID. File order may change. Scores in the registered representation, base decisions, group assignments, labels and protected target metadata must agree. Two unlabeled runs can be checked for compatibility. One labeled and one unlabeled run cannot be paired.
- Both runs must match on cutoff, comparison, selection reason, source registration, sensitivity target, transfer permissions, rounding, ties, numerical rate and integer quota. A shared quota alone is insufficient. Use [compare](API.md) to trace changed observations, replacement scores or a new cutoff.
- Saved records, policies, table headers, digests, decisions, allocations, contributions and metrics are checked against the reconstructed target calculation. An in-memory source-based cutoff must also occur in the validation scores. The original validation labels are needed to verify threshold selection. **Replay both saved runs against trusted original inputs** for provenance. Preserve the source, environment, run and contrast digests separately.

## Reading the result

The [contrast-3 schema](../src/scorepolicyaudit/schemas/contrast-3.schema.json) specifies the current output. Read predecessor files under their own schema as described in the [schema index](API.md#schema-index). Leave archived bytes unchanged. Check `status` before reading nested values.

| Status | Reason | Interpretation |
| --- | --- | --- |
| `insufficient_candidates` | `insufficient_candidates` | Highest-below has fewer than k eligible rows. Candidate counts and availability remain available. |
| `labels_absent` | `labels_absent` | Neither run has labels. As in a shortage, boundaries, intersection, bounds and probabilities are null. |
| `probability_limit` | `state_limit`, `frontier_limit`, `work_limit` or `numerical_limit` | The exact extrema and mean calculation succeeded. The entire probability object is null. |
| `ok` | `expected_tie` | Mean Δ is exactly zero. All three masses are reported. Reversal is null because there is no expected ordering. |
| `ok` | `complete` | All quantities are available, including a strict reversal probability. |

`left` and `right` report the rule, run ID, candidate count, availability and normalized boundary. For each error type, E counts the errors remaining after definite selections, m is the size of the partially selected tie, d is the number of its selected slots and t is its error count. When there is no partial tie, m, d and t are zero. `intersection` reports m and t for rows common to both partial ties. The emitted rate is the requested decimal rate. The achieved withholding fraction is k/n.

`bounds.min` and `bounds.max` are attainable under the selected coupling. Independent orders attain both marginal outer bounds. The outer limits `outer_min` and `outer_max` subtract separate marginal extrema. Read the two `*_attained` flags to see which outer endpoints are possible. A shared-order self-comparison of a variable tie can have wide outer limits and actual limits [0, 0]. `both_signs` requires a strictly negative and a strictly positive attainable difference.

`probability.lt`, `eq` and `gt` are the masses below, at and above zero. If mean Δ is positive, `reversal` equals `lt`. If negative, it equals `gt`. A tie never counts as a reversal. The mean and non-null probabilities are decimal **strings**. The mean and exact probabilities use up to 34 significant digits, rounded once with ties to even. Binary64 probabilities use at most 17 significant digits. Use `decimal.Decimal` to parse them. An individual value can round to `"1"` while the opposite tail remains positive. Read the tail directly.

## Calculation and limits

The observation set and all base errors are fixed. A shared order uses one uniform permutation of observations. Independent orders use two separate permutations. A group ID is an alignment constraint. Sampling is at the observation level. These are conditional allocation probabilities. They provide no sampling confidence interval, clinical effect estimate or forecast of post-review outcomes. FN and FP endpoints are separate and need not be attainable together.

For each rule the number X of selected boundary errors has a hypergeometric law with population m, t errors and d draws. Residual errors equal E - X and their expectation is E - d t / m, or E for an empty boundary. For shared ranks with overlap, partition the boundaries into left-only, right-only and common rows. If the two rules take x and y common rows, their common prefixes cancel through min(x,y). Only the next |x-y| common positions affect Δ. The remaining counts follow conditional hypergeometric laws. Their conditional extrema are piecewise linear in x and y. The implementation checks all corners and intersections of the relevant break lines.

| Method | Calculation |
| --- | --- |
| `none` | No error statistics are available. |
| `fixed` | One attainable value, possibly nonzero. |
| `one_sided` | All attainable differences have the same strict sign. |
| `single` | One varying marginal count. |
| `disjoint` | Two independent restrictions of one uniform order. |
| `independent` | Two varying counts from separate orders. |
| `shared` | Joint common-prefix probabilities, then conditional error counts. Identical or nested boundaries use the corresponding reduced law. |

### How the engines work

The four rules produce identical, nested or disjoint partial boundaries. For a smaller boundary of size m inside a larger boundary of size M, condition on J, the number drawn from the smaller set by the larger rule. With D slots on the larger side, J follows H(M, m, D). Given J = j, the common prefix cancels. Only the segment of length |d − j| in the small boundary and the D − j outside draws remain. Their error counts are conditionally independent. Reversing the orientation exchanges the tails. With independent orders, combine the two original marginal counts directly.

The `exact` engine accumulates integer counts, forms rational probabilities and checks the support and sum before rounding. For two adjacent integer outcomes that include zero, the exact mean determines both probabilities. For nested boundaries with up to 32 errors or up to 32 non-errors on the larger boundary, the engine can integrate two conditional count polynomials over the common prefix. This method uses truncated hypergeometric moments and a fixed denominator on each side of the cut.

For other nested boundaries a short mixture can use one prefix at a time. The dense sweep carries three moments of the equality diagonal. Its change in strict lower mass uses two consecutive first moments of that same diagonal. When both populations are balanced and reflection reverses the sign for every conditional draw, the two strict tails have equal mass. The engine can then propagate equality alone. A separate sum of outer weights checks the total over the segments. Large central binomials use a bounded local sieve and products of prime powers. Calls run in a single process.

`float64` starts at a hypergeometric mode, applies adjacent ratios in both directions and uses `math.fsum` for normalization and weighted sums. Each strict tail is accumulated directly. If the next weight is w and the remaining ratios are at most q < 1, the omitted mass is bounded by w/(1 − q). The engine re-centres rare events on a largest contributing mass and stores the decimal exponent separately when needed. Use `Decimal(probability["lt"])` to preserve values below the binary64 subnormal range. A printed `gt` of 1 can coexist with a positive lower tail.

### Selection and resource limits

| Request | Behaviour |
| --- | --- |
| `auto` | Use exact through 5,000,000 estimated work units within all exact limits. Otherwise select float64 before generating exact weights. A numerical failure permits exact recovery only within the original budget (100,000,000 work units, 250,000 cumulative states, 50,000 live states). |
| `exact` | Through 1,000,000 rows, allow up to 320,000,000 work units and 500,001 cumulative states. Larger inputs keep the original budget. Every request retains the limit of 50,000 live states. A blocked request keeps the bounds and mean. |
| `float64` | Use the binary64 engine. Return a numerical limit if a valid distribution cannot be represented. |

`method` describes the boundary structure. `requested_method` records the call and `used_method` the calculation. `selection_reason` distinguishes explicit choice, an automatic decision, recovery, blocked requests and unavailable data. `limit_stage` distinguishes `preflight` from `runtime`. When no computation starts, `used_method` is null.

The larger allowance is local to an explicit `exact` call. Identify its use from `requested_method="exact"`, `n` through 1,000,000 and either `estimated_work` above 100,000,000 or `estimated_states` above 250,000. The selection reason stays `explicit` on admission. The result still uses exact integer and rational arithmetic before rounding to 34 significant digits. Large requests can take many minutes. Auto retains its usual switch and recovery limits.

For the four supported rules, partial boundaries are equal, nested or disjoint. With nested sizes m ≤ M and D slots on the larger boundary, at most 1 + min(m, M−m, D, M−D) common prefix counts are possible. This is at most 500,001 at one million rows. A streamed segment of length L holds at most floor(log₂ L) + 2 blocks, including a merge destination. Short, direct bands retain the existing 50,000 cap. The largest conservative work bound through one million rows is 318,669,224 units. These statements concern the three internal guards on compatible, labelled inputs with sufficient candidates. Machine resources and run times still depend on the input and environment.

Through one million rows the adjacent-outcome shortcut reserves one unit. The sparse option reserves 17W + 4(s+1)³ units for W prefix lengths and s marks. It is used only if that reservation fits the general plan. These options can lower the estimated work and change the engine selected by `auto`. The automatic threshold stays at 5,000,000.

For an ordinary band, the direct reservation counts prefix operations, distribution widths and cumulative lookups. At most 50,000 prefix lengths qualify for direct work. Large quotas or a high estimated volume of repeated integer operations can trigger a streamed mixture or a sweep using 64M + 256S units. M is the larger population and S counts steps including warm-up. This volume estimate helps choose a calculation and does not predict resident memory.

For wider bands the engine prices a streaming sweep before starting. It reserves 8B + 32U + 256S + 1024G units. B bounds the total binomial orders including setup, boundary seeds and normalization. Each order includes one plus the smaller of k and n−k, or a conservative upper bound. U sums the widths of the initial distributions and G counts at most two segments. See [the cost calculation](../src/scorepolicyaudit/_contrast_plan.py).

`estimated_states` counts the cumulative prefix states. `estimated_frontier` bounds simultaneous states. A streamed segment of length L holds at most the bit length of L plus one extra parent for L > 1, including the merge before both children are released. The components use integer arithmetic. Work and state reservations do not specify elapsed time, integer bit complexity or resident memory. `abs_error_target` is the verification target of 1e-12. `truncation_bound` bounds omitted probability mass only, excluding binary64 rounding and decimal serialization. It is zero for untrimmed results and null when probabilities are unavailable. A numerical limit returns null probabilities, preserving the mean and bounds.

## Output and failures

With `out=None` the function writes nothing. With a parent directory it verifies and publishes a fresh `<out>/<contrast_id>/contrast.json` and returns the same dictionary. Retrieve the file using `result["contrast_id"]`. The result contains aggregates and run references. It omits row IDs, individual scores, labels and local paths. Keep linkage information private.

A malformed or incompatible input raises `AuditError`. A file access or write failure raises `OSError`. Failed arithmetic checks raise `ArithmeticError` and resource failures such as `MemoryError` propagate. Declared calculation ceilings and detected numerical limits produce `probability_limit`. A failed write leaves previous successful results intact.
