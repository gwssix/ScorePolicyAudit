# ScorePolicyAudit 1.0.0 build record

## Identify the files used

Two builds share version 1.0.0. To identify the one you used, record the repository commit or the SHA-256 digest of the installed file. The [checksum inventory](archives/SHA256SUMS.txt) lists the six archives used by the [study verifier](reproduction/README.md).

The repository [README](README.md) and [citation file](CITATION.cff) describe this collection. The source ZIP and source distribution preserve their build-time documentation. For a byte-for-byte rebuild of the bundled installation files, start from the [source ZIP](archives/ScorePolicyAudit-1.0.0-source.zip) and follow its `CONTRIBUTING.md` instructions. The reference build used CPython 3.11.9 and setuptools 84.2.1 on Windows. Building from a later checkout can change package metadata even if the calculation code is unchanged.

## Origin and study design

ScorePolicyAudit builds on ScoreRuleDiff 1.2.0 (build 8-8R4). It retains the earlier threshold, withholding, comparison and probability calculations. It adds checks for whether two runs can be compared, audit reports, a command interface and product identity in saved records. The [MIT license](LICENSE.txt) covers this software. Third-party inputs retain their original terms.

The six additional analyses were specified after the initial results were known. They were not externally preregistered. The [analysis plan](reproduction/extensions/PROTOCOL.md) describes how the examples were selected.

## Installation evidence

| Files tested | Scope | Interpretation |
| --- | --- | --- |
| Original wheel and source distribution | 24 installations across Windows, Ubuntu and macOS | The [archived installation table](reproduction/analysis/evidence/installs.csv) records the original files and their digests. |
| Bundled wheel and source distribution | 16 local installation checks across Windows and Ubuntu, each with CPython 3.11 through 3.14 | Each combination passed 197 unit tests and 40 functional checks. These checks did not cover macOS. |

The two sets of checks apply to different files. The original installation table and performance measurements remain unchanged. The study verifier checks these historical records without repeating the full installation matrix or the million-row benchmarks.

## Distribution checksums

| Distribution | Original SHA-256 | Bundled SHA-256 |
|---|---|---|
| wheel | b4a4bb27becd04207783cb3444db0b10bde4993a6dd36938c541396f754a1c77 | 14b4f38e86fc73b9ccf2e8d4f32dcfb64183880b387330b90e62002fb5265116 |
| source distribution | d32bea0981e214a96621f133656682c4416c35ceb0d90e8086e33fbfedd65211 | cdda9771ab5a9fdd4914eabe8bc75135f2d01bfe21b40488ff95af35745b4b01 |

The original installation table has SHA-256 `6a193a255e584a5a19bb8c9b40a8a305c616024359228ce3a2b1111e96468677`. Both wheels share the calculation fingerprint `176ff062335a319d5d36bca1d46e1dbe4020dad95c204e2730e736875553ab10`. Their modules, schemas and synthetic samples are byte-identical. The wheel metadata and its file index differ.

The [analysis code](reproduction/analysis/derive.py) checks the bundled wheel against its own digest and the original installation records against the original digests. The two updated entries in the derived checksum lists identify the bundled wheel and the edited synthetic fixture description. The numerical references, original measurements, input data and expected figures are unchanged.
