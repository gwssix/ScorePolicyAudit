# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Run from the repository root with the 1replay1 wheel installed (Python 3.11+).

python -IB validation/replay/public_panels.py [--data DIRECTORY]
All inputs, row-level outputs and receipts stay in a temporary directory.
Only the two published panel inputs are needed. --data disables downloads.
"""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile

import scorepolicyaudit as spa

ROOT = Path.cwd().resolve()
sys.path.insert(0, str(ROOT / "reproduction"))
import verify_release as vr
sys.path.insert(0, str(ROOT / "compatibility"))
import compat

STUDY = "dc7c923e08083071358c8615732dd02c9bea0b9684adc66a4c04289c8040f1b8"
READER = "81bdda41711ed4ca3e358f3a444a503724405df8735907b0926fdd76a003266c"
INPUTS = ("Zenodo_Deposit.zip", "two_class_example.rda")


def original(work, supplied):
    archive = ROOT / "archives" / (vr.STUDY + ".zip")
    vr.require(vr.file_hash(archive) == STUDY, "study archive")
    vr.unpack(archive, work, vr.EXPECTED["study"], vr.STUDY + "/")
    kit = work / vr.STUDY / "kit"
    wheel = kit / "wheel" / vr.WHEEL
    vr.require(vr.file_hash(wheel) == vr.EXPECTED["archives"][vr.WHEEL], "reference wheel")
    with zipfile.ZipFile(wheel) as bundle:
        bundle.extractall(work / "official")
    raw, runs, tables = work / "raw", work / "runs", work / "tables"
    for directory in (raw, runs, tables):
        directory.mkdir()
    sources = {r["file"]: r for r in vr.text_table(kit.parent / "public_inputs.csv")}
    for name in INPUTS:
        row = sources[name]
        expected, size = vr.EXPECTED["inputs"][name], int(row["bytes"])
        vr.require(row["sha256"] == expected, "input digest")
        if supplied is None:
            urls = [row["url"]]
            if name == "Zenodo_Deposit.zip":
                urls.append("https://zenodo.org/api/records/21411487/files/Zenodo_Deposit.zip/content")
            with redirect_stdout(sys.stderr):
                vr.obtain(urls, name, expected, raw, size)
        else:
            source = supplied / name
            vr.require(source.is_file() and not source.is_symlink(), "local file")
            shutil.copyfile(source, raw / name)
        vr.require((raw / name).stat().st_size == size and vr.file_hash(raw / name) == expected,
                   "panel input")

    # Use the archived release for the unmodified independent oracle and strict
    # baseline. Keep its imports separate from the installed compatibility build.
    code = """
import sys
from pathlib import Path
sys.path[:0] = [str(Path("official").resolve()), sys.argv[1]]
import scorepolicyaudit as package
if not Path(package.__file__).resolve().is_relative_to(Path("official").resolve()):
    raise RuntimeError("wrong baseline")
from panels import do_panels
do_panels(Path("raw").resolve(), Path("runs").resolve(), Path("tables").resolve())
"""
    subprocess.run([sys.executable, "-IB", "-c", code, str(kit)], cwd=work,
                   check=True, capture_output=True, timeout=600)
    names = ("panels.csv", "panels.json", "pooled.csv", "shortages.csv")
    vr.match(vr.entries(tables), {n: vr.EXPECTED["reference"]["original/" + n] for n in names},
             "reference tables")
    return vr.read_json(tables / "panels.json")


def check(run, inputs, checks, strict):
    receipt = spa.replay(run, inputs=inputs, out=checks, strict_version=strict)
    vr.require(receipt["status"] == "PASS" and receipt["artifacts_match"] is True
               and receipt["strict_version"] is strict and receipt["reason"] is None
               and receipt["source_fingerprint_status"] == ("match" if strict else "compatible_build")
               and receipt["source_fingerprint"] == (READER if strict else vr.EXPECTED["product_fingerprint"])
               and receipt["current_source_fingerprint"] == READER
               and receipt["record_sha256"] == vr.file_hash(run / "record.json")
               and all(receipt["steps"][k] == "PASS" for k in
                       ("record", "target", "policy", "saved_results", "recalculation")),
               "replay validation")
    vr.require(vr.read_json(Path(receipt["path"])) == {k: v for k, v in receipt.items() if k != "path"},
               "saved receipt")


def verify(work, supplied):
    vr.require(spa.__version__ == "1.0.0", "reader version")
    stats = original(work, supplied)
    runs, checks = work / "runs", work / "checks"
    before = vr.entries(runs)
    keys, abide, exports = set(), {}, []
    for run in sorted(runs.glob("p-*/run-*")):
        inputs = run.parent / "input"
        policy = vr.read_json(run / "policy.json")
        panel, rule = run.parent.name, policy["rule"]
        vr.require((panel, rule) not in keys, "duplicate condition")
        keys.add((panel, rule))
        check(run, inputs, checks, False)
        rejected = spa.replay(run, inputs=inputs, out=checks, strict_version=True)
        vr.require(rejected["status"] == "FAIL" and rejected["reason"] == "source_fingerprint"
                   and rejected["source_fingerprint_status"] == "mismatch", "strict guard")
        frozen = spa.freeze(cutoff=policy["cutoff"], reason=policy["reason"])
        option = None if rule == "None" else (rule, policy["rate"])
        rows = spa.apply(spa.load_scores(inputs), frozen, withholding=option)
        new = spa.evaluate(rows, spa.load_labels(inputs), out=work / "new" / panel).path
        for name in ("policy.json", "rows.csv", "metrics.csv"):
            vr.require((run / name).read_bytes() == (new / name).read_bytes(), "file comparison")
        check(new, inputs, checks, True)
        exports.append((new, inputs, None, compat.digest(new / "record.json"), work / "exports" / str(len(keys))))
        if rule == "None" and panel in ("p-svm0", "p-gnn0"):
            abide[panel] = new, inputs
    vr.require(len(keys) == stats["strict_replays"] == stats["conditions"] == 185
               and (stats["panels"], stats["available"], stats["insufficient"]) == (37, 179, 6),
               "coverage")
    (left, a), (right, b) = abide["p-svm0"], abide["p-gnn0"]
    report = spa.audit_report(left, right, allow_changes=("model", "scores"), replay_inputs=(a, b))
    errors = report["movement"]["threshold_errors"]
    values = [errors[k][change] for k in ("fn", "total") for change in ("resolved", "introduced")]
    vr.require(report["status"] == "ok" and report["replay"]["status"] == "passed"
               and report["eligibility"]["n"] == 871 and values == [90, 21, 113, 157], "paired audit")
    compat.emit_many(exports)
    vr.match(vr.entries(runs), before, "original records")
    return dict(status="PASS", reader=READER, baseline=stats, matching_reference_files=4,
                input_sha256={n: vr.EXPECTED["inputs"][n] for n in INPUTS},
                native_strict_copies=2 * len(exports), native_equal_files=6 * len(exports),
                compatible_replays=len(keys), strict_cross_build_rejections=len(keys),
                strict_reader_replays=len(keys), identical_files=3 * len(keys),
                abide=dict(n=871, fn_resolved=values[0], fn_introduced=values[1],
                           resolved=values[2], introduced=values[3], replay=report["replay"]["status"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="public-panels-") as directory:
            result = verify(Path(directory).resolve(), args.data)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except Exception as exc:
        frames = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)]
        sys.exit(f"Panel verification failed ({type(exc).__name__}) at {frames[-6:]}")
