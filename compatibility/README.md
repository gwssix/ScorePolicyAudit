# Replay between ScorePolicyAudit 1.0.0 builds

Use Python 3.11 to 3.14. Keep this folder intact. The handoff tool uses the standard library, checks each bundled wheel against its SHA-256 digest, and runs each build in its own isolated process. It requires no installation or network connection.

## Choose a path

| What you have | What to use |
| --- | --- |
| A run from an older 1.0.0 build and the original inputs | Install the `1replay1` reader in a clean environment. Run ordinary `replay`. A recognized difference appears as `compatible_build`. Require `status="PASS"` and `artifacts_match=True`. |
| A recipient who must retain an earlier 1.0.0 installation | Regenerate a native copy for that installation using `export` below. The recipient can verify the copy locally. |
| A requirement for identical sources | Use the matching writer and `strict_version=True`. A different source fingerprint must fail this check. |
| Only the result tables, without the original inputs | A full replay and an export both require the inputs. Retain the recorded results separately. |
| A QuickStart report directory | Use the QuickStart bundle that produced it to verify the entire directory. The Replay edition uses the reader wheel. Individual runs can be handed off separately. |

## Try a synthetic round trip

From the folder containing `compat.py`, use a new output directory.

```text
python -IB compat.py demo --out example
python -IB compat.py verify-demo example
```

Both commands should print PASS and the same receipt digest. The demo contains synthetic inputs, the original reader run and two native copies. On macOS or Linux use `python3` if needed.

## Hand off your own run

Keep the original unchanged. Replace the example paths with your run directory and the exact input directory used to produce it. For a threshold selected on a validation set, also supply `--source VALIDATION_FOLDER` to **both** commands. The output path must be new and outside the protected folders.

```text
python -IB compat.py export RUN_FOLDER --inputs INPUT_FOLDER --out handoff
python -IB compat.py verify handoff --inputs INPUT_FOLDER
```

The exporter first replays the original. Each historical wheel then repeats threshold selection, application and evaluation from the inputs. The new run has its own identifier and its own writer fingerprint. Its reference points to the original run. Policy, rows and any metrics must match byte for byte. Each native copy must pass strict replay by its writer and replay by the additional reader. The exporter rechecks the original before completing the handoff.

The output contains `receipt.json` and one run directory under each selected build. Use `--target release` or `--target previous` to request only one. The default creates both. For a direct check with the old program, open its matching run subdirectory with its own `replay` API and the original inputs. An old program still rejects a raw run written by the new reader. No saved fingerprint is replaced.

| Directory | SHA-256 prefix of wheel | Source fingerprint prefix |
| --- | --- | --- |
| reader | `08be1b84e0db` | `81bdda41711e` |
| release | `d8f31e03e1c2` | `93dae0d6f7fd` |
| previous | `14b4f38e86fc` | `176ff062335a` |

The earliest archived wheel shares the source fingerprint of `previous`. The full digests are pinned in `compat.py`. A version string by itself cannot identify a build.

## Integrity and privacy

When available, pass an independently trusted SHA-256 digest of the original `record.json` to `export --record-sha256`. Pass the independently retained receipt digest to `verify --receipt-sha256`. Checking a receipt alone cannot establish authorship or authenticate the original. Keep the parent run and inputs under your own controls. Obtain the tool itself from a trusted source.

Export leaves the input directories in place. Generated files can contain observation identifiers, labels, decisions and scores. Use an approved private location and restrict access to both records and inputs. Only the synthetic demo is suitable for public exchange.
