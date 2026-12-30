# SPDX-License-Identifier: MIT
"""Black-box checks for the two-folder example. Synthetic data only."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def require(condition, case):
    if not condition:
        raise AssertionError(case)


def contents(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def read_json(path):
    return json.loads(path.read_bytes())


def check_pairs(kit, parent):
    cases = []
    with tempfile.TemporaryDirectory(dir=parent) as workspace:
        wd = Path(workspace)
        left, right = wd / "left", wd / "right"
        out = wd / "private results"
        more = ["--allow", "model", "scores", "--cutoff", "0.50",
                "--reason", "Fixed synthetic comparison", "--output", str(out)]
        marker = "private_input_sentinel"
        for p in (left, right):
            shutil.copytree(kit / "templates" / p.name, p)

        def exercise(name, code, text, *, options=None, inputs=None):
            arguments = ["--pair", *(inputs or (left, right)), *(more if options is None else options)]
            if code:
                before = contents(out)
            unchanged = (contents(left), contents(right))
            p = subprocess.run([sys.executable, str(kit / "quickstart.py"), *arguments],
                               capture_output=True, cwd=wd, timeout=60, encoding="utf-8")
            log = p.stdout + p.stderr
            require(code == p.returncode and text in log,
                    f"{name} expected {code} with {text!r}. Got {p.returncode} {log[-380:]}")
            require("Traceback" not in log and marker not in log, name + " diagnostics")
            require(unchanged == (contents(left), contents(right)), name + " source changed")
            require(not list(out.glob(".*-*/")), name + " staging retained")
            if code:
                require(before == contents(out) and "[8/8] PASS" not in log, name + " partial output")
            cases.append(name)

        def edit(path, old, new):
            data = path.read_bytes()
            require(old.encode() in data, "fixture does not match")
            path.write_bytes(data.replace(old.encode(), new.encode()))

        def fault(name, filename, old, new, hint):
            path = right / filename
            original = path.read_bytes()
            edit(path, old, new)
            exercise(name, 2, hint)
            path.write_bytes(original)

        exercise("reordered example", 0, "[8/8] PASS")
        directory, = out.glob("audit-*")
        data = read_json(directory / "audit.json")
        require(data["mode"] == "pair" and len(data["records"]) == 2, "pair mode")
        require("policies" not in data and "rule_comparison" not in data, "scope")
        with (directory / "changes.csv").open(encoding="utf-8", newline="") as stream:
            by_key = {row["observation_id"]: row for row in csv.DictReader(stream)}
        require(len(by_key) == 6 and by_key["002"]["decision_a"] == "1", "inclusive threshold")
        observed = {key: row["error_event"] for key, row in by_key.items()
                    if row["decision_changed"] == "1"}
        require(observed == {"001": "resolved_fn", "002": "resolved_fp",
                             "003": "introduced_fn", "004": "introduced_fp"}, "ID alignment")
        require(data["model"]["movement"]["decision_changes"] == 4, "net and individual changes")
        p = subprocess.run([sys.executable, str(kit / "quickstart.py"), "--verify", directory],
                           capture_output=True, cwd=wd, timeout=60, encoding="utf-8")
        require(p.returncode == 0 and "2 runs" in p.stdout, "pair replay")
        cases.append("pair replay")
        exercise("missing reason", 2, "requires --cutoff", options=more[:5] + more[-2:])
        exercise("no output", 2, "explicit private", options=more[:-2])
        exercise("no declaration", 2, "Declare --allow", options=more[3:])
        exercise("undeclared model", 2, "undeclared_or_protected", options=[more[0], *more[2:]])
        exercise("invalid cutoff", 2, "score and cutoff", options=more[:4] + ["NaN"] + more[5:])
        exercise("cutoff scale", 2, "probabilities", options=more[:4] + ["1.1"] + more[5:])
        exercise("same input twice", 2, "distinct", inputs=(left, left))
        exercise("missing side", 2, "input directory", inputs=(left, wd / "absent"))
        exercise("writing into input", 2, "outside", options=more[:-1] + [str(right / "nested")])
        sc, la, me = "scores.csv", "labels.csv", "metadata.json"
        fault("extra column", sc, "group_id", "unknown", "template headers")
        fault("duplicate ID", sc, "005,", "006,", "duplicate ID")
        fault("duplicate label", la, "002,", "001,", "duplicate ID")
        fault("score outside scale", sc, "0.72", "1.2", "probabilities")
        fault("nonfinite score", sc, "0.72", "NaN", "score and cutoff")
        fault("factor label", la, "001,1", "001,2", "0 and 1")
        fault("missing key", la, "001,1", "081,1", "one label")
        fault("inconsistent labels", la, "001,1", "001,0", "label_mismatch")
        fault("changed group", sc, "g02", marker, "group_mismatch")
        fault("formula key", sc, "002,", "=002,", "formula")
        fault("protected task", me, "example-outcome", marker, "undeclared_or_protected")
        fault("wrong split", me, '"test"', '"validation"', "test or external")
        fault("wrong scale", me, '"probability"', '"other"', "probability, logit or real")
        fault("invalid metadata", me, '"task"', '"unexpected"', "exact keys")
        fault("duplicate JSON key", me, '"task"', '"task": "x", "task"', "unique keys")
        fault("invalid JSON", me, '"task"', 'task', "UTF-8 object")
        fault("missing precision", me, '"decimal"', '""', "nonblank")
        edit(right / sc, "001,", "009,")
        edit(right / la, "001,", "009,")
        exercise("different keys", 2, "id_mismatch")
        edit(right / sc, "009,", "001,")
        edit(right / la, "009,", "001,")
        (right / la).rename(wd / "absent-labels")
        exercise("missing label file", 2, "labels.csv")
        (wd / "absent-labels").rename(right / la)
        (right / "manifest.json").write_bytes(b"{}")
        exercise("already registered", 2, "Existing manifest")
        (right / "manifest.json").rename(wd / "held-manifest.json")
        edit(right / me, '"second"', '"first"')
        exercise("scores only", 0, "[8/8] PASS", options=[more[0], *more[2:]])
        require(len(list(out.glob("audit-*"))) == 2, "two successful folders")
    return cases
