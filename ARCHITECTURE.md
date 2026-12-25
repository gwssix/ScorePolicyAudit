# Architecture

The package accepts registered, local score tables. Each directory describes a single model output on a single split. Stable observation keys connect decisions to optional outcomes and to later comparisons.

```mermaid
flowchart TD
    A["Validation scores and labels"] --> B["freeze"]
    M["Manual cutoff and reason"] --> B
    B --> C["apply"]
    D["Target scores"] --> C
    C --> E["evaluate"]
    F["Optional target labels"] --> E
    E --> G["Run record and result files"]
    G --> H["replay"]
    I["Original inputs"] --> H
    G --> P["check_eligibility"]
    K --> P
    P --> Q["audit_report"]
    H --> Q
    Q --> R["format_report or JSON"]
    G --> J["compare"]
    K["Second compatible run"] --> J
    G --> L["contrast_bounds"]
    K --> L
    L --> N["Aggregate contrast and optional contrast.json"]
```

## Module boundaries

| Module | Responsibility |
| --- | --- |
| [eligibility](src/scorepolicyaudit/eligibility.py) | Verify saved evidence or in-memory runs, align keys and diagnose incompatible changes |
| [reporting](src/scorepolicyaudit/reporting.py) | Aggregate error turnover and expected movement, with optional input replay and eligible rule contrasts |
| [command interface](src/scorepolicyaudit/__main__.py) | Demonstration and local checks on two saved runs |
| [core](src/scorepolicyaudit/core.py) | Immutable records, version constants and validation errors |
| [validation](src/scorepolicyaudit/validation.py) | Table parsing, registration, digests and key alignment |
| [threshold](src/scorepolicyaudit/threshold.py) | Threshold selection, transfer checks and target decisions |
| [withholding](src/scorepolicyaudit/withholding.py) | Slot counts, ranking and fractional tie allocation |
| [metrics](src/scorepolicyaudit/metrics.py) | Outcome join, denominators and marginal bounds |
| [storage](src/scorepolicyaudit/storage.py) | Path resolution, atomic staging and read-back checks |
| [record contract](src/scorepolicyaudit/_record.py) | Compatible formats, installed source fingerprint and policy validation |
| [replay](src/scorepolicyaudit/replay.py) | Verify a record against trusted inputs and recompute |
| [comparison](src/scorepolicyaudit/comparison.py) | Compare compatible runs by identifier and permitted change |
| [contrast](src/scorepolicyaudit/contrast.py) | Validate options, select the engine and write aggregate results atomically |
| [contrast input](src/scorepolicyaudit/_contrast_input.py) | Reconstruct saved inputs for both comparisons and contrasts. Require rule-only changes for contrasts. |
| [contrast bounds](src/scorepolicyaudit/_contrast_bounds.py) | Count overlapping boundaries and calculate attainable extrema |
| [contrast probability](src/scorepolicyaudit/_contrast_probability.py) | Dispatch exact count calculations and retain general joint-prefix enumeration |
| [contrast plan](src/scorepolicyaudit/_contrast_plan.py) | Reduce shared or independent counts and estimate resource use before expansion |
| [integer sums](src/scorepolicyaudit/_contrast_exact.py) | Integrate sparse polynomials or sweep one equality diagonal and verify the outer mass |
| [floating-point sums](src/scorepolicyaudit/_contrast_float.py) | Normalize weights around the mode and re-centre rare events |

The [public import surface](src/scorepolicyaudit/__init__.py) exposes score loading and registration alongside the audit operations. The [API reference](docs/API.md) defines the exact input contracts. Only the validation split supplies outcomes for threshold selection. Target outcomes first enter the calculation at evaluation.

The enhanced [rule contrast](docs/Contrast.md) consumes two evaluated runs. Selection is reconstructed from scores before outcome checks. Its mathematical modules operate on counts only. The [replay contract](docs/RELIABILITY.md) distinguishes the run format, the calculation rules and the package version. Saved comparisons can verify target calculations from the stored rows. Replay additionally verifies the input files and repeats threshold selection using the original source when applicable.

## Audit boundaries

The preflight validates saved calculations or in-memory runs and shares the comparison contract. It cannot establish the identity of unavailable source files. Supplying both original inputs to the report runs a separate replay on each side. The report checks that the replay refers to the record it inspected. Only a change of rule with all required policy fields held fixed reaches the probability calculation.

Aggregate outputs omit row identifiers and paths. A direct `compare` call can return IDs and write row files. Neither the eligibility check nor the report decides whether a scientific comparison is justified.
