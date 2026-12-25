# Contributing to ScorePolicyAudit

## Report a problem

Use a project issue form where available, or contact the maintainer through the distribution channel. Give the smallest synthetic example, the package and Python versions, the operating system and the expected result. For replay, specify the failing stage and mode.

Keep real scores, labels, identifiers, manifests, runs, unpublished work, local paths and credentials out of reports, including titles and screenshots. See [data handling](docs/SECURITY.md).

## Develop and test

Create a fresh environment with Python 3.11 or later at the root of a clean checkout. Use these commands in Windows CMD.

```bat
python -m venv .venv
.venv\Scripts\activate.bat
```

On macOS or Linux use the following commands in a shell.

```sh
python3 -m venv .venv
. .venv/bin/activate
```

Run these checks with the environment active.

```text
python -m pip install .
python -I -B tools/check_install.py
python -I -B -m unittest discover -s tests -t . -v
python -I -B examples/verify_install.py
python -B -m benchmarks.exhaustive
```

Expect 176,000 feasible cases, 24,000 refusals and zero mismatches. Keep the [reference](benchmarks/oracle.py) independent. Check both model comparison directions and both rank couplings.

## Build and inspect

Use a fresh checkout and environment with an empty output directory. The pin selects the build tool used for local checks.

```text
python -m pip install setuptools==84.2.1
python -I -B tools/check_dist.py --build
```

The verification build uses fixed archive timestamps and normalizes source archive headers after checking the original distribution. This allows byte comparisons within the same build environment. The dates inside the archives do not date the research or release.

The [archive checker](tools/check_dist.py) builds and inspects a wheel and source distribution under `dist`. To inspect an existing pair from the same checkout, omit `--build`. Install each archive in its own clean environment and repeat the [README example](README.md) and tests. Source installs require the build backend. Prepare build tools in advance for offline installation.

## Propose a change

1. Explain the problem and affected public functions. Keep the runtime on the Python standard library.
2. Supply a failing synthetic case and independent answer. Preserve historical fixtures and the original bytes of successful runs.
3. Check schema compatibility, the installed source fingerprint and probability limits. Update the [API](docs/API.md), [verification matrix](docs/DESIGN.md#verification-matrix) and [changelog](CHANGELOG.md).
4. List approved files individually in `MANIFEST.in` and installed data in `pyproject.toml`. Inspect the contents of permitted files as well as filenames.

The installation matrix targets Ubuntu, macOS and Windows on CPython 3.11 through 3.14. A local result covers the tested environment only.