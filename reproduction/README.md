# Reproduce the ScorePolicyAudit 1.0.0 analyses

The [software documentation](../docs/Usage.md) starts with four synthetic observations. This guide checks the larger study. The release contains the analysis code, the study kit, aggregate reference tables and two installation formats. It does not contain a manuscript, participant identifiers, individual study scores, trained models or private data.

## Choose a path

- **Check the public release.** Get a copy of the [versioned repository](https://github.com/gwssix/ScorePolicyAudit/tree/v1.0.0) and follow the commands below with `--source release`. The verifier downloads each release file through an unauthenticated HTTPS request, checks its SHA-256 digest, and only then extracts the files.
- **Check a saved snapshot.** Replace `--source release` with `--source checkout`. This reads the six files and checksum inventory under [archives](../archives/). This path is useful if GitHub release downloads are unavailable. It still obtains the three study inputs from their publishers unless `--inputs` is specified.
- **Inspect the individual steps.** The [frozen command guide](analysis/docs/reproduce.md) reproduces individual outputs. Its references to local study preparation describe the original snapshot. Use the files in [archives](../archives/) and the release links in this guide for this version. An earlier figure number in the original kit may differ from the current display. Use the mapping below.

## One complete check

Start in the repository root. Review the [input sources and terms](#input-sources-and-terms) before running the analysis. The following commands require CPython 3.11.9 to match the recorded study environment. The library itself supports Python 3.11 and later. The pinned analysis wheels cover 64-bit Windows and Linux on x86-64 and macOS on Apple silicon.

Create a dedicated virtual environment. It will receive both the study dependencies and the frozen software wheel.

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

```text
python -I -m pip --isolated install --only-binary=:all: --require-hashes -r reproduction/requirements.txt
python -I -m pip --isolated check
python -I -B -X utf8 reproduction/verify_release.py --source release
```

A complete run ends with `SPA_VERIFIED` and a JSON receipt. It takes several minutes, depending on the host and the three data providers. By default, the inputs and working files exist only in a temporary directory. To examine the outputs locally, use a new folder outside the checkout.

```text
python -I -B -X utf8 reproduction/verify_release.py --source checkout --out ../spa-study
```

The output folder includes the original public data in `raw`. Protect this directory and do not upload it. To avoid fetching the inputs again, supply `--inputs ../spa-study/raw` on another run with a different destination. This option checks the input digests and is intended for local use. The hosted jobs always obtain fresh inputs. A network failure never counts as a successful replay.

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

