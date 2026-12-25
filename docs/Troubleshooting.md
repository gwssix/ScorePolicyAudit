# Troubleshooting an audit

Start with a fresh, writable directory. Keep the original run and input files unchanged. Run the [four-row example](Usage.md) with the same interpreter before investigating your own data.

| Symptom | Check | Recovery |
|---|---|---|
| Import fails or the reported version differs | Inspect sys.executable and scorepolicyaudit.__file__ in the same shell. | Create a fresh virtual environment. Follow the [source setup](../README.md) with that interpreter, then run the example checks. |
| FileExistsError on registration | A manifest already records a different input or specification. | Put the revised tables in a new directory, verify their origin and register that directory. |
| Invalid keys or label mismatch | Look for duplicate or missing observations, numeric conversions of padded keys or unmatched labels. | Read keys as strings and establish a one-to-one match. Never trim the evaluation set to silence a mismatch. |
| Transfer mismatch or overlap | Check split, cohort, group IDs, model state and score scale. | Correct the source mapping. Declare only intentional checkpoint, fold or seed changes. Preserve cohort identity. |
| No source positives | No sensitivity-based threshold can be selected. | Check label coding and split provenance. Use a manual cutoff only when independently justified. |
| Insufficient candidates | Highest-below can withhold only scores strictly below the cutoff. | Report the condition as unavailable. Keep the original quota and do not substitute a different rule. |
| Zero denominator | A fraction such as MPR needs at least one positive observation. | Report the metric status and denominator. Do not impute a zero. |
| Replay fails at record | Check the [version table](RELIABILITY.md), `strict_version`, source fingerprint, folder name and saved fields. | Restore the matching package and trusted snapshot. Never change the version string inside a record. |
| Replay fails at target or source | Sorting, spreadsheet export or a line-ending change alters the byte digest. | Restore the exact inputs. For a deliberate edit register a new run and compare by key. |
| Replay fails at policy, saved_results or recalculation | A stored file or its reconstructed content differs. | Preserve the failing check directory. Compare trusted hashes and regenerate in a separate location. |
| No metrics file | The call to evaluate omitted labels. | Supply matching labels in a new evaluation. The previous decisions remain available. |

A file-level check cannot establish the identity of an author. Protect the original reference independently. Report issues with synthetic data, the command, package version and failed stage. Do not include real identifiers or individual predictions.

## Windows source installation

When a long temporary directory causes a missing-file error in the pip
wheel cache, keep the project and virtual environment in place. Install the
verified wheel directly, or choose a short, writable temporary directory
for the source build in a fresh CMD window. Use your own trusted archive
and a private directory you control. For example, from the distribution folder
with the target environment activated, run the following commands.

```cmd
mkdir "%USERPROFILE%\spa-temp"
set "TEMP=%USERPROFILE%\spa-temp"
set "TMP=%TEMP%"
python -m pip install --no-deps .\scorepolicyaudit-1.0.0.tar.gz
python -m pip check
```

Close the window to discard the temporary settings. For an offline build,
add `--no-index --find-links` with the path to previously verified build
dependencies. A short temporary path cannot fix every long installation
path or a missing dependency.
