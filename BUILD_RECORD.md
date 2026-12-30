# ScorePolicyAudit 1.0.0 build record

## Additional replay reader

The additional wheel with build tag `1replay1` reads records from the three historical wheels documented below. See the [compatibility table](docs/RELIABILITY.md) for the default and strict modes. This reader is separate from the archived study, its checksums and the published tag. All references to the current wheel below describe that original archived release.

## Identify the files used

Three historical builds and the additional reader share version 1.0.0. The reader wheel has SHA-256 `08be1b84e0db82a59169f5e24763f858d53bf71120655dc08fb317732f690f1b`. Its embedded description records the local build stage. The [handoff guide](compatibility/README.md) covers distribution and compatibility. To identify the one you used, record the repository commit or the SHA-256 digest of the installed file. The [checksum inventory](archives/SHA256SUMS.txt) lists the six archives used by the [study verifier](reproduction/README.md).

The repository [README](README.md) and [citation file](CITATION.cff) describe this collection. The source ZIP and source distribution preserve their build-time documentation. For a byte-for-byte rebuild of the bundled installation files, start from the [source ZIP](archives/ScorePolicyAudit-1.0.0-source.zip) and follow its `CONTRIBUTING.md` instructions. The build with file-level notices used CPython 3.11.9 and setuptools 84.2.1 on Windows. Building from a later checkout can change package metadata even if the calculation code is unchanged.

## Origin and study design

ScorePolicyAudit builds on ScoreRuleDiff 1.2.0 (build 8-8R4). It retains the earlier threshold, withholding, comparison and probability calculations. It adds checks for whether two runs can be compared, audit reports, a command interface and product identity in saved records. The [MIT license](LICENSE.txt) covers this software. Third-party inputs retain their original terms.

The six additional analyses were specified after the initial results were known. They were not externally preregistered. The [analysis plan](reproduction/extensions/PROTOCOL.md) describes how the examples were selected.

## Installation evidence

| Files tested | Scope | Interpretation |
| --- | --- | --- |
| Original wheel and source distribution | 24 installations across Windows, Ubuntu and macOS | The [archived installation table](reproduction/analysis/evidence/installs.csv) records the original files and their digests. |
| Previous public wheel and source distribution | 16 local installation checks across Windows and Ubuntu, each with CPython 3.11 through 3.14 | Each combination passed 197 unit tests and 40 functional checks. These checks did not cover macOS. |

These historical checks apply to different files. The original installation table and performance measurements remain unchanged. The study verifier checks these historical records without repeating the full installation matrix or the million-row benchmarks.

## Distribution checksums

| Distribution | Original SHA-256 | Previous public SHA-256 |
|---|---|---|
| wheel | b4a4bb27becd04207783cb3444db0b10bde4993a6dd36938c541396f754a1c77 | 14b4f38e86fc73b9ccf2e8d4f32dcfb64183880b387330b90e62002fb5265116 |
| source distribution | d32bea0981e214a96621f133656682c4416c35ceb0d90e8086e33fbfedd65211 | cdda9771ab5a9fdd4914eabe8bc75135f2d01bfe21b40488ff95af35745b4b01 |

The original installation table has SHA-256 `6a193a255e584a5a19bb8c9b40a8a305c616024359228ce3a2b1111e96468677`. Those two wheels share the calculation fingerprint `176ff062335a319d5d36bca1d46e1dbe4020dad95c204e2730e736875553ab10`. Their modules, schemas and synthetic samples are byte-identical. The wheel metadata and its file index differ.

## Verification build with file-level MIT notices

The current wheel has SHA-256 `d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d` and the source distribution has SHA-256 `023233ba9b51c0f82e8a063f42f901e76e351d879c8bd31f2fb70cae9b782633`. The current source fingerprint is `93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081`. The previous public files remain accessible at [the earlier checkout](https://github.com/gwssix/ScorePolicyAudit/tree/312369b85b29f95481043a524023a28fb8290016). Use its wheel with its own saved runs. A matching version string alone is insufficient for replay. Do not edit record fingerprints.

The [license check](reproduction/verify_licenses.py) reads the six archives and matches the embedded wheel. Removing only the two notice lines in memory from the 20 implementation modules and including the ten unchanged schemas recovers the earlier source fingerprint. This audit does not change the installed files or the strict identity checks. The [study analysis](reproduction/analysis/derive.py) checks the old installation table against its original digests, and the current wheel and replay results against the new ones. Installation counts and measurement times in the archived tables describe the builds tested at the time.

The benchmark now checks the method actually used, including the one selected by Auto. The earlier check applied an absolute threshold of 1e-32 to two explicit Float64 cases with one million rows. It rejected valid rounded values. The revised Float64 check requires an absolute error of at most 1e-12 and a relative error of at most 1e-10 for every positive probability. It preserves zero support. Exact retains its original absolute threshold for analytical comparisons. See the [verification instructions](reproduction/README.md) to rerun the checks.
