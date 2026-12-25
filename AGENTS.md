# Repository guide

Start with [README](README.md) for the runnable example and [ARCHITECTURE](ARCHITECTURE.md) for the module map. The distribution uses the source layout under `src/scorepolicyaudit/`.

## Find the contract

| Change | Read | Check |
| --- | --- | --- |
| Input formats | [Schema index](docs/API.md#schema-index) | [Input tests](tests/test_input.py) |
| Threshold selection | [Worked example](docs/Usage.md) | [Threshold tests](tests/test_threshold.py) |
| Allocation and ties | [Design](docs/DESIGN.md) | [Allocation tests](tests/test_allocation.py) |
| Metrics and denominators | [API](docs/API.md) | [Metric tests](tests/test_metrics.py) |
| Storage and replay | [Reliability](docs/RELIABILITY.md) | [Replay tests](tests/test_replay.py) |
| Paired comparisons | [Design principles](docs/DESIGN.md#design-principles) | [Comparison tests](tests/test_compare.py) |
| Shared-rank contrasts | [Contrast guide](docs/Contrast.md) | [API](tests/test_contrast.py), [input validation](tests/test_contrast_validation.py) and [exact calculations](tests/test_contrast_math.py) |
| Distribution content | [Project metadata](pyproject.toml) | [Distribution tests](tests/test_distribution.py) |

## Working rules

- Keep the runtime on the Python standard library. Use the same implementation for every score source.
- Preserve IDs as strings. Declare the score representation. Keep labels separate from target selection.
- Keep hand calculations and the subset enumerator independent of the implementation being checked.
- Use temporary directories or a new run folder. Preserve previous successful records.
- For new files review [MANIFEST.in](MANIFEST.in), package data and the [data handling rules](docs/SECURITY.md).
- Recheck the [verification matrix](docs/DESIGN.md#verification-matrix) after changing a public contract. Use the commands in the README.

[Contribution guide](CONTRIBUTING.md) · [Distribution checks](tools/check_dist.py)
