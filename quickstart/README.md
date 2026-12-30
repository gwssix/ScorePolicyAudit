# ScorePolicyAudit 1.0.0 · Offline QuickStart

**[한국어 안내 / Start here](START_HERE.html)** · [Original software](https://github.com/gwssix/ScorePolicyAudit/tree/47e790c0546c2797d30c3f0bb3fe5898eff53134) · [v1.0.0 release](https://github.com/gwssix/ScorePolicyAudit/releases/tag/v1.0.0)

QuickStart is an optional download for ScorePolicyAudit 1.0.0. It runs the original release wheel on synthetic data, saves a bilingual local report and replays the saved records. The wheel, tagged source code and research archives are unchanged. The validation checkout uses the same wheel in the repository's `archives/` directory. See LICENSE.txt in the ZIP or at the repository root.

## Choose the correct download

Under **Assets** on the [release page](https://github.com/gwssix/ScorePolicyAudit/releases/tag/v1.0.0), choose **ScorePolicyAudit_1.0.0_QuickStart.zip**. The automatically generated source archives use the original tag and omit this later companion. Download the adjacent **ScorePolicyAudit_1.0.0_QuickStart.zip.sha256** to check the ZIP. The original SHA256SUMS.txt still covers the six original artifacts.

Run one of the following in your download directory before extracting. On Windows compare the displayed hexadecimal digest with the first field in the companion checksum file. On macOS and Linux look for `OK`. If the values differ, stop and get a clean copy from the release page.

| System | Check the ZIP |
|---|---|
| Windows PowerShell | `Get-FileHash .\ScorePolicyAudit_1.0.0_QuickStart.zip -Algorithm SHA256` |
| macOS | `shasum -a 256 -c ScorePolicyAudit_1.0.0_QuickStart.zip.sha256` |
| Linux | `sha256sum -c ScorePolicyAudit_1.0.0_QuickStart.zip.sha256` |

## 1. Run the four-row example

Extract the **whole** QuickStart ZIP to a short writable path. Open the folder containing `quickstart.py`, then open a terminal there. In a validation checkout enter the `quickstart` directory first. You need Python 3.11 or newer with its standard library. No package installation, activation, login or connection is required.

| System | Run one command |
|---|---|
| Windows PowerShell | `python quickstart.py` or `py -3.11 quickstart.py` |
| macOS or Linux | `python3 quickstart.py` |

Windows users may also double-click `START_WINDOWS.cmd`. It tries the Python launcher at 3.11, then its default Python 3, then `python`. The local code validates the wheel's length and SHA-256, extracts the checked bytes into a temporary folder, runs Python in isolated mode without site packages and cleans up staging files on ordinary exits. No model training takes place.

**Look for `[8/8] PASS`** and the absolute path to `summary.html`. Each run gets its own subfolder in `results/`. Open that file in a browser. The page works offline. The language button and print button use local JavaScript. With scripts disabled the English report remains visible.

- The right model corrects a missed positive on A and newly misses C. Both models have one false negative. There are two changed decisions in four rows.
- The separate policy example holds the left model fixed, withholding one of four decisions. For Closest, two observations tie at the boundary. The expected remaining false negative and false positive counts are each 0.5. Under the same random ordering, Closest leaves fewer false positives than Random with probability 25%. These are allocation calculations on fixed synthetic inputs.
- The model comparison reports `not_applicable` for a probability that requires a rule-only change. The rule-only comparison appears separately. Input replay requires both original inputs. The helper supplies them and checks each saved run.

## 2. Check the environment or a saved result

Run commands in this folder. Replace `python` with your Python command where necessary.

```text
python quickstart.py --check
python quickstart.py --output "local demo results"
```

The first command checks the environment and write access. It can create an empty output parent. The second creates a fresh demo. To verify it, copy the command after the terminal label at the end of the run. Alternatively, run `python quickstart.py --verify` followed by the **quoted path to the completed audit folder** containing `checksums.json`. Do not point it to the parent of several audits.

Verification matches file digests, replays every saved run against its input snapshot, regenerates the comparison, checks the report and rechecks the policy example when present. It ignores common desktop metadata (.DS_Store, desktop.ini, Thumbs.db). Keep the whole result directory and the exact companion version together. Matching local hashes alone cannot authenticate a result or establish whether the supplied labels and metadata are true. Keep trusted copies separately.

## 3. Try the paired-input template

Run this single line from the same folder. It only uses the included synthetic files.

```text
python quickstart.py --pair templates/left templates/right --cutoff 0.50 --reason "Fixed synthetic comparison" --allow model scores --output "template results"
```

On macOS and Linux substitute `python3`. Six rows match by identifier, including leading zeros. Four decisions change. The right score table is in reverse order. The threshold is inclusive. This paired mode compares labeled manual-threshold runs without withholding. Use the original package for other policies, existing registered manifests or threshold selection from validation data.

For your own input, copy both template folders to a private location outside any repository. Keep data and results off shared or synced drives. Use the new paths with `--pair` and a fresh private parent with `--output`. Supply the actual cutoff, a non-identifying reason and only the intended differences. Use `--allow scores` for new scores from the same model, or `--allow model scores` for a model change. Task, study cohort, split, scale, checkpoint field and other protected metadata must match. Never relabel mismatched experiments just to pass the check.

Each side uses three files.

| File | Requirements |
|---|---|
| `scores.csv` | UTF-8 CSV with `observation_id,score` and optional `group_id`. Use unique string IDs, consistent group assignments and finite scores. Scores on the probability scale must be in [0, 1]. Use simple text keys without control characters or initial =, +, - or @. |
| `labels.csv` | UTF-8 CSV with `observation_id,y_true`. Use one 0 or 1 for every score. Each ID must have the same label in both runs. |
| `metadata.json` | Preserve all template keys. Use non-empty strings and unique keys, including `split` (test or external), `precision` (decimal or binary64) and `scale` (probability, logit or real). Describe the actual task, observation, positive definition, window, model and other settings. |

The helper copies input files and creates a manifest in the snapshot only. It does not edit the input directories. The comparison uses a right-minus-left direction. The CSV contains rows with changed scores even if decisions did not change. Filter `decision_changed` to 1 for changed decisions. Read the IDs as strings, for example using the Python standard library's `csv.DictReader`. Avoid opening untrusted row data directly as a spreadsheet.

## 4. Inspect or troubleshoot

| Output | Use |
|---|---|
| `summary.html` | Local aggregate report, Korean or English, with a printable view |
| `changes.csv` | Row differences copied from the package comparison |
| `audit.json` | Engine identification, relative record paths, aggregate numbers, checks and comparison status |
| `inputs/`, `records/`, `comparison-*/` | Input snapshots, decisions, policies, labels, metrics and row-level evidence |
| `checksums.json` | Digest inventory of the result, excluding the inventory itself |

Keep all results private for non-synthetic data. An interrupted task may leave a hidden staging directory. A complete result has its own `audit-` directory and inventory. Do not treat a staging directory as a successful result.

- **Python missing or too old.** Check `python --version`, `py -3.11 --version` or `python3 --version`. Use a supported interpreter.
- **Missing or changed wheel.** Extract a fresh, intact companion. Never bypass the digest check or copy in an arbitrary package with the same version.
- **Permission or long path.** Use a shorter writable directory, quote paths containing spaces and set `--output`.
- **Comparison blocked.** Check both ID sets, labels, groups, metadata and declared changes. Correct the source only when a real error is established.
- **Recheck failed.** Restore the original folder from a trusted copy or create a new result. Preserve the old one for diagnosis.

Exit codes are 0 for success, 2 for usage, input or environment issues, 3 for integrity or replay failure, 1 for an unexpected exception and 130 for an interrupted run. Share only a synthetic example, version, failing stage and sanitized message if reporting an issue. No user productivity or study performance is measured by this example.
