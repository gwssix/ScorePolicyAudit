# Recovering and comparing runs

## Open an existing run

Keep the folder name `run-<32 lowercase hex digits>`. ScorePolicyAudit resolves user paths and checks that the actual directory name matches `run_id` and `output`. It never uses a location supplied inside the record to select another folder.

From inside a run directory, all three operations accept `"."`, `"record.json"`, `"../" + Path.cwd().name` or the absolute directory. Paths to the original inputs are relative to the working directory. Point `out` to a separate directory if the parent of the run is read-only.

```python
from pathlib import Path
from scorepolicyaudit import replay

# Start inside a run created with a manual threshold.
target = Path("../../target")
check = replay("record.json", inputs=target)
print(check["status"], check["version_differs"], check["source_fingerprint_status"])
print(check["path"])
```

For a validation-derived threshold, pass the original validation directory as `source`. Use `strict_version=True` to require the exact same product, version and source fingerprint. The two settings share all content checks.

## What can be checked

| Recorded package and shape | Default replay in this build | Strict replay in this build |
|---|---|---|
| ScorePolicyAudit 1.0.0, `record-3`, matching source fingerprint | Recompute and report `match` | Same checks |
| ScorePolicyAudit 1.0.0, `record-3`, different reviewed source below | Recompute and report `compatible_build` | Reject at the record stage |
| ScorePolicyAudit 1.0.0, any other nonmatching source | Reject | Reject |
| ScoreRuleDiff 1.0.0 or 1.1.0 with original fields | Recompute under the reviewed `binary-policy-1` contract | Reject, even with an equal numeric version |
| ScoreRuleDiff 1.2.0, `record-2` and the adopted 8-8R4 fingerprint | Verify the predecessor build and recalculate | Reject |
| Two earlier reviewed builds of ScoreRuleDiff 1.2.0 | Require an independently retained record digest as described below | Reject |
| Unknown product, version, fields or calculation contract | Reject | Reject |

Record formats without a product field have an inferred identity. Inspect `identity_inferred` and `product_differs`. The flag `version_differs` includes changes of product. `numeric_version_differs` compares version strings alone. Original ScoreRuleDiff 1.0.0 and 1.1.0 files lack a source fingerprint, reported as `legacy_unavailable`. A reviewed ScoreRuleDiff 1.2.0 build yields `reviewed_build`. These statuses describe provenance only. Inspect the entire replay result.

The current fingerprint hashes a sorted list of pairs containing the path from the package parent and the SHA-256 of the file bytes. The list uses UTF-8 JSON with compact separators and forward-slash paths. It covers Python sources under `scorepolicyaudit/` and JSON resources under `scorepolicyaudit/schemas/`. Bytecode caches and distribution metadata are excluded. Even a comment or line-ending change can change this value. Keep the exact installation with your records.

## Reading the three earlier 1.0.0 wheels

The additional replay build recognizes two earlier source fingerprints. The original and previous public wheels used identical implementation files. The release added only two SPDX lines to each of 20 Python files. The ten schema files were identical. The reader checks the full fingerprints in [the record contract](../src/scorepolicyaudit/_record.py), with the same product, package version, schema 1, `record-3` and `binary-policy-1`. It never edits the writer's fingerprint or strips comments.

| Writer wheel SHA-256 prefix | Source fingerprint prefix |
| --- | --- |
| `b4a4bb27becd`, `14b4f38e86fc` | `176ff062335a` |
| `d8f31e03e1c2` | `93dae0d6f7fd` |

Inspect `source_fingerprint` and `current_source_fingerprint` in the individual replay result and its `validation.json`. A compatibility status only permits the content checks to proceed. Require both `status="PASS"` and `artifacts_match=True`. A digest supplied in `reviewed_record_sha256` must match and cannot admit an unknown source.

The same reader also reconstructs saved rows before a comparison. Without both original inputs the paired report still says `not_checked`. For full build details run `replay` on each side. This is a reader update. Older wheels and the original QuickStart keep their original checks. To give an older reader a native copy, use the [offline handoff tool](../compatibility/README.md) with the original inputs.

## What a pass means

Replay verifies the record, input manifest and raw score bytes, evaluated labels, policy, original selection inputs when applicable, saved tables and allocation summary. It regenerates the policy, rows and any metrics in a temporary folder and compares bytes. A changed file order can invalidate replay even when the same IDs receive the same decisions. Runs created without evaluation labels omit metrics and replay without reading target labels.

`compare` and `contrast_bounds` verify saved rows against their recorded target calculation. Use `replay` for evidence about original files and threshold selection. A check records the digest of `record.json` outside the run. Matching digests establish consistency with the supplied references. Someone who can replace all references could substitute another consistent history. Preserve trusted digests separately.

## Follow up a failure

1. Read the first failed stage in `validation.json`. Later stages remain `NOT VERIFIED`.
2. Recover the trusted source, target, run and build. Never edit the original version or fingerprint to make a check pass.
3. For an intentional change, register a separate input and generate a new run. Compare by key and declare any permitted changes.
4. If a write fails, keep the previous successful directory. Retry with a writable output folder. New runs and checks use separate staging directories and read back their files before committing them to the local directory.

The [compatibility tests](../tests/test_replay_compatibility.py) extract [synthetic records](../tests/fixtures/replay.json) into temporary folders. The fixture preserves the original file bytes as UTF-8 strings. Each release entry also lists the independently checked archive digest, commit and installed source fingerprint. These values describe the reference installation used to create the fixtures. They cannot identify an arbitrary legacy build.

The calculation fingerprint can differ across local builds of the same package version. Keep the exact wheel and its checksum with the corresponding records. For strict replay, a mismatch requires the original build. Recomputing in a fresh folder with the same input files creates new evidence and leaves the original intact.

## Reviewed local builds

The narrow exception below supports two archived ScoreRuleDiff 1.2.0 development builds with schema 1, `record-2` and `binary-policy-1`. Their complete source fingerprints are listed in [the record contract](../src/scorepolicyaudit/_record.py). Use the original build for strict verification.

| Recorded build | Source fingerprint prefix | Non-strict replay with a trusted record digest |
| --- | --- | --- |
| 8-7 | `c4b81560d7a0` | Recalculate, compare all original artifacts and retain both fingerprints |
| 8-8R | `83d99ba1c1ce` | Same checks |

```python
# Supply the record.json digest from your protected inventory at creation.
check = replay(record, inputs=target, reviewed_record_sha256=trusted_digest)
```

A mismatched digest fails before accepting the record. A different, reviewed fingerprint is reported as `reviewed_build` with both build labels. Only `status="PASS"` together with `artifacts_match=True` establishes a successful recomputation. The opt-in does not extend to saved comparisons, rule contrasts or older formats. A new hash taken from the file being tested cannot establish its provenance. Independently verify the reader installation and the original release inventory. If either is unavailable, recover the original installation and preserve the uncertainty.

## Local input and output optimizations

The score reader reuses at most 4,096 validated numeric spellings per input. Grouping repeated priorities preserves threshold equality and partial ties. For large, diverse decimal samples the closest rule partitions a sorted list across the cutoff and compares the two sides at the boundary. Comparison outputs use the same CSV formatter for repeated numeric suffixes, and always hash and read back the written bytes. All caches are local to an individual operation.

[Recovery checklist](Troubleshooting.md) · [Output definitions](API.md) · [Record schemas](API.md#schema-index)
