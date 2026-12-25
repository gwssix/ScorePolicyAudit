# ScorePolicyAudit 1.0.0 | Local rebuild record

This directory contains an unpublished rebuild for local review. Use the [archive inventory](archives/SHA256SUMS.txt) to distinguish these files from earlier builds with the same product version. The archive digests identify the files. Neither the name nor the version identifies a specific build by itself.

## Origin and contributions

ScorePolicyAudit is derived from ScoreRuleDiff 1.2.0, local calculation build 8-8R4. The earlier code supplied threshold and withholding calculations, comparisons and the probability methods. ScorePolicyAudit added comparison checks, audit reports, a command interface and product identity in saved records. See the [MIT license](LICENSE.txt). Third-party inputs retain their original terms.

The following summary describes preceding project records. It is separate from the edited source files and does not certify author approval. The six additional analyses were specified after the initial results were known. They were not externally preregistered.

## Installation evidence and numerical checks

[The original 24 installation records](reproduction/analysis/evidence/installs.csv) are historical observations for Windows, Ubuntu and macOS. The recorded release digests are preserved. They do not certify this rebuild on any of those platforms. The fixed performance samples and host details also remain historical.

| Distribution | Original SHA-256 | Rebuilt SHA-256 |
|---|---|---|
| wheel | b4a4bb27becd04207783cb3444db0b10bde4993a6dd36938c541396f754a1c77 | 14b4f38e86fc73b9ccf2e8d4f32dcfb64183880b387330b90e62002fb5265116 |
| source distribution | d32bea0981e214a96621f133656682c4416c35ceb0d90e8086e33fbfedd65211 | cdda9771ab5a9fdd4914eabe8bc75135f2d01bfe21b40488ff95af35745b4b01 |

The archived installation table has SHA-256 6a193a255e584a5a19bb8c9b40a8a305c616024359228ce3a2b1111e96468677. The two wheels share the calculation source fingerprint 176ff062335a319d5d36bca1d46e1dbe4020dad95c204e2730e736875553ab10. Module, schema and sample bytes in the installed wheel match the earlier build. The wheel metadata and its index changed.

The new analysis code checks the rebuilt wheel against its own digest and checks the earlier installation table against the original archive digests. The numerical references, earlier measurement records, source inputs and expected figure content were kept unchanged. The two updated input file digests in the derived manifests identify the rebuilt wheel and the edited synthetic fixture description. No new participant-level data are included.
