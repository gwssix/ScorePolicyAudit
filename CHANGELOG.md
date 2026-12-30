# ScorePolicyAudit changes

## ScorePolicyAudit 1.0.0, additional wheel build `1replay1`

- Accept the two reviewed 1.0.0 writer fingerprints by default. Report a source difference separately from recalculation success. Strict mode still requires identical source bytes.
- Supply a separate offline handoff tool for older installations. It replays the original and asks each historical writer to generate a new native record.
- Add regression fixtures produced by all three earlier wheels. The package version, calculation rules and record format are unchanged.

## ScorePolicyAudit 1.0.0

Based on the reviewed ScoreRuleDiff 1.2.0 calculation build (8-8R4).

- Add `check_eligibility` for a paired check without writing row files.
- Add `audit_report` and `format_report` to separate error turnover, expected residual contributions, optional replay and rule-only probabilities.
- Introduce `demo`, `check` and `report` through `python -m scorepolicyaudit`.
- Write `record-3` and `contrast-3` with product identity. Preserve reviewed predecessor formats for replay. Retain the `binary-policy-1` calculation rules.
- Add synthetic tests of blocked comparisons, input replay, output scope and label separation.

## Predecessor history · ScoreRuleDiff


### 1.2.0 · Local development, unreleased

- Extend explicit exact through one million rows under bounded work and cumulative states. Keep the live-state guard, Auto policy, schema and 34-digit serialization.
- Charge wide sweeps for initial combinations, warm-up, normalization and streaming merges. Track peak live states separately from cumulative states with separate guards.
- Narrow the probability windows with tail bounds. Verify row alignment and CSV outputs while reducing repeated work on large inputs.
- Offer explicit record-digest checks for recalculation across two reviewed internal builds. Preserve strict and default fingerprint checks.
- Use a single equality diagonal for dense integer sums and a reflected recurrence for balanced populations. Check the outer weight separately.
- Resolve adjacent outcomes from the rational mean. Integrate sparse count polynomials, stream short mixtures and compensate long log sums in extreme tails.
- Reduce the cost of large central binomial coefficients using a local prime sieve. Refine preflight estimates while retaining the automatic threshold.
- Reduce peak memory for repeated and continuous scores. Reuse validated numeric literals only within one file, and buffer verified CSV writes. No additional runtime dependency.
- Add regression coverage for decimal context, rare events, CSV quoting and alternate prefix reservations.
- Add explicit model comparison for aligned, compatible runs.
- Support shared and independent rank orders in `contrast_bounds`. Choose `auto`, `exact` or `float64` with the new keyword-only `probability_method`.
- Record selection, estimates and numerical status in `contrast-2`. Retain the original 1.1.0 `contrast-1` schema for archived results.
- Accept a run directory, `.` or a bare `record.json` with consistent identity checks in all three readers.
- Write `record-2` with the `binary-policy-1` calculation contract and an installed source fingerprint. Check reviewed 1.0.0 and 1.1.0 runs by recomputation. Set `strict_version=True` to require the same version.
- Verify staged JSON and table bytes before finalizing run and check directories. Validate saved calculations when comparing runs.

- Include a four-row model comparison in the installation. Check source and wheel contents against a reviewed file list.

### 1.1.0

- Add [`contrast_bounds`](docs/Contrast.md) for two evaluated runs with a common tie order. Report attainable differences, separate marginal limits and strict reversal probabilities.
- Add a separate `contrast-1` schema, a [five-row demonstration](examples/contrast_demo.py), independent permutation checks and malformed-input tests. Existing run files and API signatures are unchanged.
- Include the historical reproduction guide, synthetic examples and aggregate checks. Strict replay needs the version that produced the original record.

### 1.0.0

First public version of ScoreRuleDiff. The decision rules and file schemas are unchanged from the internal 0.1.0 implementation.

- Freeze a cutoff from a validation sensitivity target or record a manual threshold.
- Apply four fixed-budget rules to binary scores. Report unmet budgets and bound residual errors when a tie crosses the selection boundary.
- Save and replay runs with versioned manifests and compare aligned observations.
- Include a worked four-row example, a hand-calculated reference and an exhaustive synthetic check.

Schema version 1 applies to this version. Strict replay requires matching package versions and original files. Keep the original installation for earlier records. To compare versions, generate fresh runs on the same inputs.
