# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Reconstruct the two-model comparison from an existing public deposit.

Run with the local development package installed. Only aggregate counts leave
the temporary directory. No training, score transformations, or downloads.
"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import scorepolicyaudit as sr

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel_reader import (ARCHIVE, csvdata, metadata, public_bytes, read_abide,
                          require, strict_export)


def make_input(folder, model, observations):
    folder.mkdir()
    (folder / "scores.csv").write_bytes(csvdata(
        ["observation_id", "score"], ((x.key, x.score) for x in observations)))
    (folder / "labels.csv").write_bytes(csvdata(
        ["observation_id", "y_true"], ((x.key, x.truth) for x in observations)))
    sr.register(folder, metadata(model, None))
    return sr.load_scores(folder), sr.load_labels(folder)


def load_pair(raw, root):
    panels = read_abide(strict_export(public_bytes(raw, ARCHIVE)))
    policy = sr.freeze(cutoff="0.50", reason="fixed public example")
    pair = []
    for model in ("svm", "gnn"):
        scores, labels = make_input(root / model, model, panels[model])
        pair.append(sr.evaluate(sr.apply(scores, policy), labels))
    return pair


def aggregate(left, right):
    change = sr.compare(left, right, allow_changes=("scores", "model"))
    require(change["evaluated"] and change["changed_fields"] == ["model", "scores"],
            "unexpected comparison")
    result = {"n": change["n"], "changed": len(change["changed_ids"])}
    for kind in ("fn", "fp"):
        resolved = len(change["resolved_" + kind])
        introduced = len(change["introduced_" + kind])
        shared = left.metrics[kind].value - resolved
        require(shared >= 0 and shared == right.metrics[kind].value - introduced,
                "inconsistent error counts")
        result[kind] = dict(resolved=resolved, introduced=introduced, common=shared,
                            net=introduced - resolved)
    for k in ("resolved", "introduced", "common", "net"):
        result[k] = result["fn"][k] + result["fp"][k]
    require(result["changed"] == result["resolved"] + result["introduced"],
            "inconsistent transition count")
    return result


def main(raw):
    with TemporaryDirectory() as tmp:
        result = aggregate(*load_pair(raw, Path(tmp)))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply the directory containing Zenodo_Deposit.zip.")
    main(Path(sys.argv[1]))
