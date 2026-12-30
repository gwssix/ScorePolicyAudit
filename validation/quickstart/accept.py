# SPDX-License-Identifier: MIT
"""Black-box checks on the exact ZIP. Run from the root of the validation checkout."""
import argparse
import concurrent.futures
import csv
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle import BUNDLED, TOP, WHEEL, WHEEL_HASH, sha
from pair_checks import check_pairs, contents, require, read_json


def demo_checks(kit, parent):
    checks = []
    script = kit / "quickstart.py"
    tests = parent / "separate working directory"
    tests.mkdir()
    preserve = contents(kit)
    alternate = tests / "an output with spaces"
    env = os.environ.copy()
    fake = tests / "scorepolicyaudit.py"
    fake.write_text("raise ImportError('wrong package')\n", encoding="utf-8")
    env["PYTHONPATH"] = str(tests)

    def invoke(args=(), inside=False, isolated=False, path=script):
        cli = [sys.executable]
        if isolated:
            cli.extend(["-I", "-S", "-B", "-X", "utf8"])
        return subprocess.run([*cli, path.name if inside else path, *args],
                              capture_output=True, encoding="utf-8", timeout=90,
                              cwd=kit if inside else tests, env=env)

    def check(name, status, phrase, *args, **kwargs):
        proc = invoke(args, **kwargs)
        text = proc.stdout + proc.stderr
        require(proc.returncode == status and phrase in text and "Traceback" not in text,
                f"{name}, expected {status} {phrase!r}. Got {proc.returncode} {text[-450:]!r}")
        if status:
            require("[8/8] PASS" not in text, name + " incorrect success")
        checks.append(name)
        return text

    check("usage", 0, "--pair", "--help")
    check("check only", 0, "CHECK PASSED", "--check", "--output", alternate, isolated=True)
    require(not list(alternate.iterdir()), "preflight output")
    text = check("default from kit", 0, "[8/8] PASS", inside=True)
    require(all(f"[{i}/8]" in text for i in range(1, 9)), "missing progress indicator")
    directory, = (kit / "results").glob("audit-*")
    original = contents(directory)
    require("summary.html" in text and "--verify" in text, "missing directions")
    data = read_json(directory / "audit.json")
    require(data["mode"] == "demo" and data["wheel_sha256"] == WHEEL_HASH and
            data["version"] == "1.0.0", "unexpected software")
    expect_demo(data, directory)
    checks.append("hand-derived results")
    check("default replay", 0, "6 runs", "--verify", directory)
    check("unrelated working directory", 0, "[8/8] PASS", "--output", alternate)
    other, = alternate.glob("audit-*")
    second = read_json(other / "audit.json")
    for item in ("model", "policies", "rule_comparison"):
        require(data[item] == second[item], "unstable " + item)
    for name in ("changes.csv", "summary.html"):
        require(sha(directory / name) == sha(other / name), "unstable " + name)
    checks.append("repeatable results")
    copied = shutil.copytree(other, tests / "moved result")
    check("moved replay", 0, "6 runs", "--verify", copied)
    (copied / ".DS_Store").write_bytes(b"desktop")
    check("finder metadata", 0, "6 runs", "--verify", copied)
    check("invalid option", 2, "unrecognized arguments", "--not-an-option")
    check("conflicting modes", 2, "not allowed with", "--check", "--verify", directory)
    check("wrong verification target", 2, "checksums.json", "--verify", tests)
    check("output is file", 2, "points to a file", "--output", fake)
    check("read-only operation", 2, "Omit --output", "--verify", directory, "--output", tests)
    (copied / "changes.csv").write_bytes(b"changed\n")
    check("changed CSV", 3, "differ", "--verify", copied)
    inventory = read_json(copied / "checksums.json")
    inventory["changes.csv"] = sha(copied / "changes.csv")
    (copied / "checksums.json").write_text(json.dumps(inventory), encoding="utf-8")
    check("comparison despite new digest", 3, "disagrees", "--verify", copied)
    (copied / "checksums.json").write_bytes(b"{")
    check("invalid inventory", 3, "unreadable", "--verify", copied)
    edited = shutil.copytree(other, tests / "revised input")
    field = edited / "inputs/left/scores.csv"
    field.write_bytes(field.read_bytes() + b"\n")
    inv = read_json(edited / "checksums.json")
    inv["inputs/left/scores.csv"] = sha(field)
    (edited / "checksums.json").write_text(json.dumps(inv), encoding="utf-8")
    check("replay with changed input", 3, "Replay failed", "--verify", edited)
    # Confirm simultaneous requests cannot replace a previous successful result.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        runs = list(pool.map(lambda _: invoke(["--output", alternate]), range(2)))
    require(all(r.returncode == 0 for r in runs) and len(list(alternate.glob("audit-*"))) == 3,
            "concurrent runs")
    checks.append("concurrent runs")
    for q in sorted(alternate.glob("audit-*")):
        check("replay concurrent group " + str(len(checks)), 0, "6 runs", "--verify", q)
    expected = set(preserve)
    require(all(sha(kit / name) == preserve[name] for name in expected), "kit changed")
    require({k for k in contents(kit) if not k.startswith("results/")} == expected, "kit residue")
    require(contents(directory) == original, "previous result changed")
    checks.append("original result preserved")
    limited = tests / "incomplete copy"
    limited.mkdir()
    for name in ("quickstart.py", "audit_flow.py", "errors.py", "report_view.py"):
        shutil.copyfile(kit / name, limited / name)
    entry = limited / "quickstart.py"
    check("missing wheel", 2, "Missing wheel", path=entry)
    archives = limited / "archives"
    archives.mkdir()
    wheel = archives / WHEEL
    raw = (kit / "archives" / WHEEL).read_bytes()
    wheel.write_bytes(raw[:16])
    check("truncated wheel", 2, "length mismatch", path=entry)
    wheel.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    check("wrong wheel hash", 2, "SHA-256 mismatch", path=entry)
    require(not list((limited / "results").iterdir()), "failed launch residue")
    require(not list(alternate.glob(".*-*/")), "successful launch residue")
    checks.append("no staging residue")
    if os.name == "nt":
        win = subprocess.run(["cmd.exe", "/d", "/c", "START_WINDOWS.cmd"], cwd=kit,
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
        require(win.returncode == 0 and b"[8/8] PASS" in win.stdout, "Windows launcher")
        checks.append("Windows launcher")
    else:
        # A resolved record path must remain relative to the same canonical root.
        alias = tests / "temporary alias"
        target = tests / "physical directory"
        target.mkdir()
        alias.symlink_to(target, target_is_directory=True)
        for var in ("TMPDIR", "TMP", "TEMP"):
            env[var] = str(alias)
        check("temporary directory alias", 0, "6 runs", "--verify", directory)
        require(not list(target.iterdir()), "temporary files retained")
    return checks, {x: sha(directory / x) for x in ("changes.csv", "summary.html")}


def expect_demo(data, folder):
    model = data["model"]
    fn = model["movement"]["threshold_errors"]["fn"]
    fp = model["movement"]["threshold_errors"]["fp"]
    require((model["left"]["n"], model["movement"]["decision_changes"], fn["introduced"],
             fn["resolved"], fn["net"], fp["introduced"], fp["resolved"]) ==
            (4, 2, 1, 1, 0, 0, 0), "paired arithmetic")
    require(model["replay"]["status"] == "passed" and
            model["contrast"]["status"] == "not_applicable", "audit status")
    with (folder / "changes.csv").open(encoding="utf-8", newline="") as stream:
        changes = {x["observation_id"]: x["error_event"] for x in csv.DictReader(stream)}
    require(changes == {"A": "resolved_fn", "C": "introduced_fn"}, "changed keys")
    actual = [(r["rule"], r["k"], r["coverage"], r["fn"], r["fp"]) for r in data["policies"]]
    require(actual == [("Random", 1, .75, .75, .75), ("Closest", 1, .75, .5, .5),
                       ("Highest", 1, .75, 1., 1.), ("Highest-below", 1, .75, .0, 1.)],
            "policy results")
    contrast = data["rule_comparison"]["contrast"]
    require(contrast["coupling"] == "shared_rank" and contrast["used_method"] == "exact"
            and contrast["bounds"]["mean"] == "-0.25" and
            [contrast["probability"][q] for q in ("lt", "eq", "gt")] == ["0.25", "0.75", "0"],
            "rule-only contrast")
    html = (folder / "summary.html").read_text(encoding="utf-8")
    require("http://" not in html and "https://" not in html and
            'href="changes.csv"' in html and 'href="audit.json"' in html and
            "위음성" in html and "false negatives" in html, "offline bilingual report")


def verify(archive, expected, mode, parent):
    require(sha(archive) == expected, "companion SHA-256")
    fresh = parent / "첫 실행 fresh"
    with zipfile.ZipFile(archive) as z:
        require(z.namelist() == [TOP + "/" + f for f in BUNDLED] and z.testzip() is None,
                "zip structure")
        z.extractall(fresh)
    kit = fresh / TOP
    require(sha(kit / "archives" / WHEEL) == WHEEL_HASH, "wheel")
    if mode == "demo":
        cases, outputs = demo_checks(kit, parent)
    else:
        cases, outputs = check_pairs(kit, parent), {}
    count = 32 if mode == "pair" else 28
    require(len(cases) == count and len(set(cases)) == count, "unexpected suite count")
    return dict(platform=platform.system(), python=platform.python_version(),
                machine=platform.machine(), kind=mode, bundle=expected, hashes=outputs,
                passed=len(cases), failed=0, checks=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("digest")
    parser.add_argument("mode", choices=["demo", "pair"])
    parser.add_argument("--files", nargs=2, metavar=("CSV", "HTML"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="spa-verify-") as scratch:
        stats = verify(args.archive, args.digest, args.mode, Path(scratch))
        if args.files:
            require(args.mode == "demo" and
                    stats["hashes"] == dict(zip(("changes.csv", "summary.html"), args.files)),
                    "cross-platform output digest")
        print(json.dumps(stats, sort_keys=True))
