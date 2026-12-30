# Verify the first run offline

Run these commands from the repository root on the validation branch. The code under [quickstart](../../quickstart/) uses the unchanged 1.0.0 wheel under [archives](../../archives/). The scripts here test only synthetic examples. They do not publish a release or download study data.

Use CPython 3.11.9 with venv and ensurepip. Select a new output directory for each build. Replace `python` with `python3` if needed.

```text
python -I -B -S -X utf8 validation/quickstart/original.py
python -I -B -S -X utf8 validation/quickstart/bundle.py local/first-run --expect 0f03622dc36f6fa4a1959c50e733562a03c073d746e8a9700e5c48f3a2401faa
python -I -B -S -X utf8 validation/quickstart/accept.py local/first-run/ScorePolicyAudit_1.0.0_QuickStart.zip 0f03622dc36f6fa4a1959c50e733562a03c073d746e8a9700e5c48f3a2401faa demo --files e0e425f077155eddf3f9cac810dac039a30a54c03d0fe4c3f74572fa07cdc827 9100645d6ed35025f7176ad1896d3c59af258a17f51893e46fe16a09aef2ddb4
python -I -B -S -X utf8 validation/quickstart/accept.py local/first-run/ScorePolicyAudit_1.0.0_QuickStart.zip 0f03622dc36f6fa4a1959c50e733562a03c073d746e8a9700e5c48f3a2401faa pair
```

1. The first command installs the pinned wheel in a new temporary virtual environment with no package index. It checks the original demo, the 40 installation checks and 197 unit tests.
2. The next command writes a deterministic 15-file ZIP from a fixed allowlist. The constant ZIP member timestamp is for reproducibility. It does not indicate a software release date.
3. The demo suite extracts that ZIP in a new folder. It checks 27 common cases plus the Windows launcher on Windows or an aliased temporary directory on macOS and Linux. The two final arguments independently pin the demo CSV and HTML. Per-run directory names and audit identifiers can differ.
4. The pair suite starts with a second clean extraction and checks 32 cases, including intentionally rejected input. Outputs stay inside temporary folders.

The [workflow](../../.github/workflows/quickstart-930r2.yml) runs only for a push to this public validation branch. The first job requires a native ARM64 macOS runner and ARM64 Python. After it passes, macOS Intel and Ubuntu x64 run the same checks. The workflow uses standard public runners, read-only repository permission and no artifact upload. The checkout and interpreter provisioning require network access. The helper itself uses local files.
