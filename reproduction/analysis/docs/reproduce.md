# Reproduce the SoftwareX v21-r1 results

ScorePolicyAudit 1.0.0 retains calculation code from ScoreRuleDiff 1.2.0. Neither a source deposit nor an article is published by running these instructions. The DOI in the list of input files identifies the public prediction data.

## 1. Prepare an empty directory

Place `analysis`, `extensions` and `ScorePolicyAudit_1.0.0_Study.zip` side by side. Use the supplied SHA-256 manifest to verify the copies before extraction. Extract the ZIP here, keeping its one top-level directory. Work in a short, writable path. The original raw files belong only on the local machine.

```text
parent/
  analysis/
    docs/reproduce.md
    evidence/
    derive.py
    figures.py
  extensions/
    plan.json
    measurements/
    extend.py
    display.py
  ScorePolicyAudit_1.0.0_Study/
    reproduce.py
    public_inputs.csv
    kit/
    benchmarks/
```

All commands below start in `ScorePolicyAudit_1.0.0_Study` unless noted otherwise. Use a new parent for each run. Existing results and a successful reference run should stay intact. The product supports Python 3.11 and later. The new studies were tested on 64-bit Windows with CPython 3.11.9. The companion is outside the distribution.

```text
python -I -B reproduce.py check
python -m venv ../audit-env
```

Activate with `..\audit-env\Scripts\activate.bat` in Windows CMD or `. ../audit-env/bin/activate` on macOS or Linux. Install from the bundled wheel and run the smoke test.

```text
python -m pip install --no-index --no-deps -f kit/wheel scorepolicyaudit==1.0.0
python -I -B reproduce.py smoke
```

## 2. Recount the original examples

Read `public_inputs.csv` and the applicable source terms first. The fetch command retrieves three public files and checks bytes. For an offline rerun omit it and supply exact, already downloaded files in `../raw`. A mismatching input requires investigation. Neither the downloaded archive's training code nor a general object loader is needed.

```text
python -I -B reproduce.py fetch --out ../raw
python -I -B reproduce.py public --data ../raw --out ../results
python -I -B ../analysis/example.py
python -I -B ../analysis/independent.py
```

There are 17 aggregate files under `../results/tables`. Among 185 settings, 179 were feasible and six had insufficient candidates. The panels overlap. A site also contributes to a pooled panel. The worked example prints `undeclared_or_protected`, `passed` and `90 21` on successive lines. The independent check uses neither the product nor its kit. The original checks and their historical names in the fixed study ZIP predate the current figure sequence. The SVGs in `results/views` provide previews.

## 3. Run the six additions

For offline execution provision the named analytics dependencies from a local library first. The install commands use a package index by default. The package itself requires neither pandas nor ReportLab.

```text
python -m pip install pandas==3.0.3 numpy==2.4.6
python -I -B ../analysis/derive.py
python -I -B ../extensions/extend.py
```

`derive.py` checks the original evidence and builds the intermediate `../derived` directory. `extend.py` checks all 504 synthetic fixtures, executes the six experiments sequentially and checks the aggregate files. `../extensions/PROTOCOL.md` records the local plan. This plan was set after the initial SVM and GNN examples, before computing the extended grid. `../extensions/SCHEMA.md` defines the data fields, directions and denominators.

`../expanded` contains all six result folders. `../summary` contains seven paper summaries. Do not replace the measured times in `../extensions/measurements` when replicating the paper. Measured times on the new system remain in `../expanded/exp05/times.csv`. To compute time summaries for this computer as an optional separate output, run the following command.

```text
python -I -B ../extensions/summarize.py --src ../expanded --times ../expanded/exp05/times.csv --out ../local_summary
```

`verify.py` checks integer outcomes, placements and probabilities using rational arithmetic and the standard library. It uses an independent reader for the two reference files. It checks 7,536 probability laws, 24 explicit unavailable cases and the trial verdicts against the specified contract. `fixtures.py` checks that each synthetic perturbation matches its intended scenario. A separate check in `worked_case.py` explains how two different rounded scores can tie by distance to the cutoff. This check reproduces the change from 218 to 218.5 expected residual false positives without importing the product or exporting any individual records. Byte checks in `expected.json` apply to the reference outputs, including first-run timing summaries. A last-digit or serialization difference can fail a byte comparison despite numerical agreement. Inspect the outputs and numerical check separately in that event.

## 4. Produce the current figures and tables

The rendering interpreter can be separate. Keep the working directory unchanged.

```text
python -m pip install reportlab==4.4.10
python -I -B ../extensions/display.py
```

Use `../revised/numbers.tex`, `../revised/tables` and `../revised/figures` in a copy of the article source folder. `numbers.json` records source hashes and macros. `plots.json` contains the aggregate drawing inputs and the four-row synthetic example. Use the supplied LaTeX class and bibliography style. Run XeLaTeX on main, BibTeX on main, then XeLaTeX twice on main and twice on supplementary. Check for unresolved references, overfull lines and missing symbols.

| Display | Source relative to the parent directory |
| --- | --- |
| Fig. 1 | Software control flow and the four-row synthetic example |
| Fig. 2 | `results/tables/figure2.csv`, `svm_contributions.csv` in that folder and `expanded/exp06/rates.csv` |
| Fig. 3 | `expanded/exp01/sites.csv` and `expanded/exp02/pairs.csv` |
| Fig. 4 | `results/tables/ordinal_both.csv` |
| Fig. 5 | `expanded/exp05/trials.csv` and `summary/time_summary.csv` |
| Fig. S1 | `expanded/exp03/thresholds.csv` |
| Fig. S2 | `summary/quota.csv` from the profile, allocation and gap files of experiment 04 |
| Fig. S3 | `benchmarks/measured/cells.csv` inside the study folder |

## 5. Additional checks

```text
python -I -B ../analysis/probe.py
```

The probe uses 34 synthetic checks. For the software tests extract `ScorePolicyAudit-1.0.0-source.zip` at the parent level. From the extracted source root with the same environment active, use the following commands.

```text
python -I -B tools/check_install.py
python -I -B -m unittest discover -s tests -t . -v
python -I -B examples/verify_install.py
python -B -m benchmarks.exhaustive
```

The suite has 197 tests. The enumeration covers 176,000 feasible cases and 24,000 shortages. For the optional large synthetic checks use the study folder's `benchmarks` subdirectory and new output names.

```text
python -I -B accuracy.py check-new
python -I -B replay_cell.py 21521 0.1 auto
python -I -B replay_cell.py 1000000 0.1 exact
```

The last command can take several minutes. Input structure and hardware affect the cost. Rebuilding the plots reuses recorded benchmarks and installation observations. The original grid cannot establish feasibility for every possible tie structure.
