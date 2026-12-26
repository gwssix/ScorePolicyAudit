# Reproduce the ScorePolicyAudit 1.0.0 analyses

To try the software on four synthetic observations, follow the [quick start](../README.md#try-it-in-a-fresh-environment). To reproduce the study, use the full repository, including `archives/` and `reproduction/`. The wheel alone does not contain the analysis scripts or reference tables.

## Check the build and the numerical tests offline

Run these commands at the repository root with Python 3.11 or later in a new virtual environment. The licensed source files, the executable wheel and the matching study archive must come from the same checkout. The numerical checks use only synthetic inputs and the Python standard library. The full study commands below require a separate environment.

```text
python -I -B reproduction/verify_licenses.py
python -I -m pip install --no-index --no-deps ./archives/scorepolicyaudit-1.0.0-py3-none-any.whl
python -I -B reproduction/verify_numerics.py oracle
python -I -B reproduction/verify_numerics.py edges
python -I -B reproduction/verify_numerics.py matrix
```

The oracle checks 1,536 small cases, including 252 candidate shortages, and 640 seeded checks. The edge suite covers 15 million-row boundary calls and six smaller ones. The matrix tests ten sizes, three grids and three requests per grid, including all nine million-row cells. Allow several minutes or more for Exact. Each cell runs once in a fresh process. These are correctness checks. Their run times do not replace recorded medians.

The analysis and reference filenames retain the v21-r1 label for the original six experiments. The analysis plan records the wheel used at that time. The [build record](../BUILD_RECORD.md) identifies the current wheel. Reproduce earlier saved runs using their original software.

## Choose the input files

Use **`--source checkout`** with this repository. The verifier reads the [six archives](../archives/) and [checksum inventory](../archives/SHA256SUMS.txt) from disk. It checks their SHA-256 digests before extraction. This route works from a downloaded repository snapshot without a GitHub release or tag.

The verifier also needs [three external inputs](public_inputs.csv). By default it downloads them from their providers. Review the [input sources and terms](#input-sources-and-terms) first. If you already have the files, use the [saved-input command](#reuse-saved-inputs) below.

## Prepare the study environment

Run the commands from the repository root. The library supports Python 3.11 and later. The study verifier requires **CPython 3.11.9** to match the recorded environment. The dependency file pins wheels for 64-bit Windows and Linux on x86-64 and for macOS on Apple silicon.

Create a new virtual environment outside the repository. Use a different directory if `spa-env` already exists.

**macOS and Linux**

```sh
python3.11 -m venv ../spa-env
. ../spa-env/bin/activate
```

**Windows Command Prompt**

```bat
py -3.11 -m venv ..\spa-env
..\spa-env\Scripts\activate.bat
```

**All three systems**

Check that `python --version` reports `Python 3.11.9`. If it reports another patch version, create the environment with the full path to the CPython 3.11.9 interpreter. Then install the pinned dependencies.

```text
python -I -m pip --isolated install --only-binary=:all: --require-hashes -r reproduction/requirements.txt
python -I -m pip --isolated check
```

## Run the complete check

```text
python -I -B -X utf8 reproduction/verify_release.py --source checkout
```

A successful run prints `SPA_VERIFIED` followed by a JSON receipt. The verifier installs the bundled wheel into the active environment. By default it discards the temporary work directory after the run.

To keep the tables, figures and `receipt.json`, use this command instead.

```text
python -I -B -X utf8 reproduction/verify_release.py --source checkout --out ../spa-study
```

Choose a new directory outside the repository. It will also contain the input files under `raw/`. Keep this directory private and do not upload it.

## Reuse saved inputs

Place the three unmodified files listed in [public_inputs.csv](public_inputs.csv) in a single folder. The example uses the files saved by a previous run with `--out ../spa-study`. If the files are elsewhere, replace `../spa-study/raw` with their directory.

```text
python -I -B -X utf8 reproduction/verify_release.py --source checkout --inputs ../spa-study/raw --out ../spa-repeat
```

With the dependencies already installed, this command requires no downloads. The verifier checks each input digest. A missing or changed file stops the run.

## Optional release check

Use `--source release` in place of `--source checkout` only when a public GitHub Release tagged `v1.0.0` provides all six archives and `SHA256SUMS.txt`. That mode downloads the seven files without authentication and checks them against [reference.json](reference.json). A tag alone is insufficient. The [hosted workflow](../.github/workflows/reproduce.yml) always fetches the study inputs and discards its workspace.

For individual analysis commands, see the [archived guide](analysis/docs/reproduce.md). It describes the original study workspace. Use the output mapping below for the current figure numbers.

## What the verifier checks

| Stage | Evidence |
| --- | --- |
| Software | Wheel installation and example, independent source-distribution installation and comparison of installed modules, 197 tests, 34 interface probes and 200,000 enumerated cases |
| Original study | 185 registered settings including six expected candidate shortages, 17 aggregate files and independent recounts |
| Six analyses | 17 sites, 21 pairs, 357 cutoff comparisons, 1,260 allocations, 504 synthetic cases tested in three workflows, and explicit denominators |
| Conditional contrasts | 7,536 computed distributions and 24 unavailable cases linked to two insufficient allocations |
| Displays | 11 intermediate files, seven summary files and 12 table and plotting inputs. The verifier checks the drawing instructions of all eight PDFs and reports byte equality separately. |

All numerical comparisons concern fixed inputs. Elapsed times depend on the machine. Original timings remain in `extensions/measurements`. A fresh run stores new timings in `expanded/exp05` and produces `local_summary` separately. The original large synthetic benchmark and installation records are checked as reference observations. This procedure does not repeat the million-row experiments or the complete historical installation matrix.

The [analysis plan](extensions/PROTOCOL.md) specifies how the comparisons were selected. See the [table definitions](extensions/SCHEMA.md) for signs, missing values and denominators. The small-net criterion describes the example selection. Repeated subjects across pairs, sites and thresholds do not form independent studies.

| Question | Main output relative to the work directory | Display |
| --- | --- | --- |
| Which sites acquired new misses? | `expanded/exp01/sites.csv` | 3A |
| Can similar totals hide different decisions? | `expanded/exp02/pairs.csv` | 3B |
| Does the direction change at other cutoffs? | `expanded/exp03/thresholds.csv` | S1 |
| Can rounding change which errors remain? | `expanded/exp04/allocations.csv` and `summary/precision.csv` | S2 |
| Which input defects are detectable? | `expanded/exp05/trials.csv` and `summary/detection.csv` | 5 |
| What are the denominators for new and resolved errors? | `expanded/exp06/rates.csv` | 2A |

## Input sources and terms

No data-provider scripts are executed. The [input checksums and URLs](public_inputs.csv) refer to externally hosted files. The MIT license covers this project's software. Each input remains subject to its source terms.

1. Abu Ubaida, Khurram Zeeshan Haider, Salabat Khan, Celal Alagoz and Farhan Aadil (2026). [Data and code for A Reproducible Benchmark for Leakage-Resistant Machine Learning on Multi-Site Brain Connectivity Graphs](https://doi.org/10.5281/zenodo.21411487). Zenodo, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The study selects the strict out-of-fold predictions, compares paired decisions and aggregates the changes. This DOI identifies input data.
2. Max Kuhn, Davis Vaughan and Emil Hvitfeldt. [Two Class Predictions](https://yardstick.tidymodels.org/reference/two_class_example.html), yardstick 1.5.0. The Class1 score supplies a separate reference example.
3. [pROC](https://doi.org/10.1186/1471-2105-12-77) aSAH example, from [Turck et al.](https://doi.org/10.1007/s00134-009-1641-y). The transformed WFNS grade supplies a separate ordinal example.

