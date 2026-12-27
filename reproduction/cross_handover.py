# SPDX-License-Identifier: MIT
"""Transfer only the 36 deterministic synthetic fixtures and their saved runs."""
import argparse
import csv
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

WHEEL = "d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d"
CASES = ("original", "no_inputs", "reordered", "same_counts", "left_only")
PAIRS = list(itertools.product((32, 128, 512), range(101, 113)))
ALLOW = ("model", "scores")
NAMES = ("introduced_fn", "resolved_fn", "introduced_fp", "resolved_fp")


def require(ok, explanation):
    if not ok:
        raise ValueError(explanation)


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def confirm(wh):
    require(fingerprint(wh) == WHEEL, "wheel")
    import scorepolicyaudit as spa
    root = Path(spa.__file__).parents[1]
    with ZipFile(wh) as archive:
        files = [n for n in archive.namelist()
                 if n.startswith("scorepolicyaudit/") and not n.endswith("/")]
        require(len(files) == 36, "file count")
        for name in files:
            require((root / name).read_bytes() == archive.read(name), name)
    require(spa.__version__ == "1.0.0", "package version")
    return spa


def fixture(size, seed):
    return [(f"{j:05}", (37*j + 11*seed + 7) % 101, (53*j + 19*seed + 3) % 101,
             int((23*j + 17*seed) % 47 < 22)) for j in range(size)]


def as_csv(p, header, data):
    with p.open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(data)


def generate(spa, tmp):
    for n, seed in PAIRS:
        data = fixture(n, seed)
        for j, name in enumerate(("base", "alternative")):
            folder = tmp / f"n{n}_{seed}" / str(j)
            folder.mkdir(parents=True)
            as_csv(folder/"scores.csv", ["observation_id", "score"],
                   [(r[0], f"{r[1+j]/100:.2f}") for r in data])
            as_csv(folder/"labels.csv", ["observation_id", "y_true"],
                   [(r[0], r[3]) for r in data])
            spa.register(folder, dict(task="synthetic-binary", cohort="synthetic",
                positive_definition="label=1", unit="widget", window="fixed", split="test",
                model=name, checkpoint="fixed", fold="one", seed=str(seed),
                precision="binary64", scale="probability", transform="identity"))
            policy = spa.freeze(cutoff="0.50", reason="fixed synthetic transfer")
            rows = spa.apply(spa.load_scores(folder), policy)
            spa.evaluate(rows, spa.load_labels(folder), out=folder/"saved")


def truth(data):
    left = {key for key, x, _, t in data if (x >= 50) != t}
    right = {key for key, _, y, t in data if (y >= 50) != t}
    yes = {key for key, _, _, t in data if t}
    a, b = right-left, left-right
    return [len(left), len(right), len(a), len(b)], [a & yes, b & yes, a-yes, b-yes]


def perturb(data):
    for i, j in itertools.combinations(range(len(data)), 2):
        a, x, y, t = data[i]
        b, u, v, w = data[j]
        if w == t and (x >= 50) == (u >= 50) and (y >= 50) != (v >= 50):
            alt = data.copy()
            alt[i] = (a, x, v, t)
            alt[j] = (b, u, y, w)
            old, before = truth(data)
            new, after = truth(alt)
            require(old == new and sum(len(a ^ b) for a, b in zip(before, after)) == 2, "swap")
            return alt
    raise ValueError("no eligible pair")


def audit(spa, root, n, seed, case, work):
    data = fixture(n, seed)
    expected, expected_ids = truth(data)
    src = root / f"n{n}_{seed}"
    runs, paths = [], []
    for j in (0, 1):
        folder = src / str(j)
        dest = work / str(j)
        dest.mkdir()
        shutil.copytree(folder/"saved", dest/"saved")
        runs.append(next((dest/"saved").glob("*/record.json")).parent)
        if case == "no_inputs" or (case == "left_only" and j == 1):
            paths.append(None)
            continue
        for fname in ("manifest.json", "scores.csv", "labels.csv"):
            shutil.copyfile(folder/fname, dest/fname)
        if j == 1 and case in ("reordered", "same_counts"):
            alt = data[::-1] if case == "reordered" else perturb(data)
            as_csv(dest/"scores.csv", ["observation_id", "score"],
                   [(r[0], f"{r[2]/100:.2f}") for r in alt])
            require(fingerprint(dest/"scores.csv") != fingerprint(folder/"scores.csv"), "edit")
        paths.append(dest)
    if case == "left_only":
        try:
            spa.audit_report(*runs, allow_changes=ALLOW, replay_inputs=paths)
        except spa.AuditError as e:
            require("both original input" in str(e), "missing input guard")
        else:
            raise ValueError("partial pair accepted")
    r = spa.audit_report(*runs, allow_changes=ALLOW, replay_inputs=paths if all(paths) else None)
    require(r["eligibility"]["eligible"], "eligible")
    d = spa.compare(*runs, allow_changes=ALLOW)
    got = [d[k] for k in NAMES]
    require(all(sorted(v) == sorted(w) for v, w in zip(got, expected_ids, strict=True)), "IDs")
    flow = r["movement"]["threshold_errors"]["total"]
    totals = [int(sum(r[t]["metrics"][k]["value"] for k in ("fp", "fn")))
              for t in ("left", "right")] + [flow["introduced"], flow["resolved"]]
    require(totals == expected, "counts")
    replay = r["replay"]
    want = {"original":"passed", "no_inputs":"not_checked", "reordered":"failed",
            "same_counts":"failed", "left_only":"not_checked"}[case]
    require(replay["status"] == want, "unexpected replay")
    if all(paths):
        require(replay["sides"]["left"]["status"] == "passed", "left")
        require(replay["sides"]["right"]["status"] == want, "right")
    if case == "left_only":
        single = spa.replay(runs[0], inputs=paths[0], out=work/"only")
        require(single["status"] == "PASS", "left replay")
        want = "partial"
    return [n, seed, case, want, "right" if want == "failed" else "none", *totals, 1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["send", "receive"])
    parser.add_argument("wheel", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--sender", choices=["Windows","Linux","Darwin"])
    parser.add_argument("--sha256")
    a = parser.parse_args()
    spa = confirm(a.wheel)
    system = platform.system()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        if a.operation == "send":
            generate(spa, root)
            with ZipFile(a.bundle, "x", compression=ZIP_DEFLATED) as archive:
                for f in sorted(root.rglob("*")):
                    if f.is_file():
                        archive.write(f, f.relative_to(root).as_posix())
            print("SYNTHETIC_SENT", system, len(PAIRS), fingerprint(a.bundle))
            return
        require(a.sender and a.output and fingerprint(a.bundle) == a.sha256, "sender identity")
        with ZipFile(a.bundle) as archive:
            require(len(archive.namelist()) == len(set(archive.namelist())) == 504, "files")
            for name in archive.namelist():
                target = (root/name).resolve()
                require(target.is_relative_to(root) and "\\" not in name and ":" not in name, "path")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
        results = []
        for n, seed in PAIRS:
            for case in CASES:
                with tempfile.TemporaryDirectory() as scratch:
                    results.append(audit(spa, root, n, seed, case, Path(scratch).resolve()))
        require(len(results) == 180, "coverage")
        a.output.mkdir(parents=True, exist_ok=False)
        f = a.output / "transfers.csv"
        as_csv(f, ["n","seed","case","status","failed_side","left_errors","right_errors",
                   "introduced","resolved","sets_match"], results)
        entry = dict(sender=a.sender, receiver=system, python=platform.python_version(),
                     machine=platform.machine(), wheel=WHEEL, bundle_sha256=a.sha256,
                     result_sha256=fingerprint(f), cases=len(results), sets_verified=4*len(results))
        s = json.dumps(entry, sort_keys=True)
        (a.output/"summary.json").write_text(s+"\n", encoding="utf8", newline="\n")
        print("SYNTHETIC_VERIFIED", s)


if __name__ == "__main__":
    main()
