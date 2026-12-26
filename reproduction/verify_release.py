# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Reproduce the 1.0.0 study from an archive set, without reading a research workspace.

Run with the locked dependencies in a new virtual environment. Only aggregate
progress goes to stdout. The public data are read in an isolated work folder.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, quote
from urllib.request import Request, urlopen
import zipfile

HERE = Path(__file__).resolve().parent
EXPECTED = json.loads((HERE / "reference.json").read_bytes())
PROJECT = "gwssix/ScorePolicyAudit"
BASE = "https://github.com/" + PROJECT + "/releases/download/v1.0.0/"
API = "https://api.github.com/repos/" + PROJECT + "/releases/"
STUDY = "ScorePolicyAudit_1.0.0_Study"
SOURCE = "ScorePolicyAudit-1.0.0-source"
COMPANION = "ScorePolicyAudit_1.0.0_Article_Analysis_v21-r1"
REFERENCE = "ScorePolicyAudit_1.0.0_Reference_v21-r1"
WHEEL = "scorepolicyaudit-1.0.0-py3-none-any.whl"
SDIST = "scorepolicyaudit-1.0.0.tar.gz"
PY = sys.executable
START = time.monotonic()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def entries(path):
    return {p.relative_to(path).as_posix(): file_hash(p)
            for p in sorted(path.rglob("*")) if p.is_file()}


def match(actual, expected, description):
    changed = [n for n in sorted(actual.keys() | expected.keys())
               if actual.get(n) != expected.get(n)]
    require(not changed, description + " differs: " + ", ".join(changed[:6]))


def text_table(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def read_json(path):
    return json.loads(path.read_bytes())


def read_https(url, limit, accept="application/octet-stream"):
    initial = urlsplit(url)
    require(initial.scheme == "https" and initial.hostname in {
        "zenodo.org", "github.com", "api.github.com", "raw.githubusercontent.com"
    }, "Unexpected source")
    req = Request(url, headers={"User-Agent": "ScorePolicyAudit/1.0 open reproduction",
                                "Accept": accept, "Accept-Encoding": "identity"})
    # No credentials, cookies, checkout token or private data travel with this request.
    with urlopen(req, timeout=150) as response:
        target = urlsplit(response.geturl())
        require(response.status == 200 and target.scheme == "https"
                and (initial.hostname == target.hostname or
                     (initial.hostname in {"github.com", "api.github.com"}
                      and target.hostname.endswith(".githubusercontent.com"))),
                "Unexpected download origin")
        data = response.read(limit + 1)
    require(len(data) <= limit, "Download exceeded size boundary")
    return data


def obtain(urls, name, expected, destination, size=None):
    for attempt in range(4):
        route = attempt % len(urls)
        try:
            url = urls[route]
            if callable(url):
                url = url()
            data = read_https(url, size or 12_000_000)
            require((not size or len(data) == size) and digest(data) == expected,
                    "Size or SHA-256 mismatch for " + name)
            with (destination / name).open("xb") as stream:
                stream.write(data)
            return route + 1
        except (HTTPError, URLError, TimeoutError, ConnectionError, OSError) as exc:
            code = getattr(exc, "code", type(exc).__name__)
            print(f"Download {name}: route {route+1}, {code}", flush=True)
            if attempt == 3:
                raise RuntimeError("Could not retrieve " + name) from None
            time.sleep(4 * (attempt + 1))
    raise RuntimeError("Unreachable transfer state")


def asset_address(name):
    meta = json.loads(read_https(API + "tags/v1.0.0", 750_000, "application/vnd.github+json"))
    require(meta["tag_name"] == "v1.0.0" and not meta["draft"] and not meta["prerelease"],
            "Not the public 1.0.0 release")
    found = [a for a in meta["assets"] if a["name"] == name and a["state"] == "uploaded"]
    require(len(found) == 1 and found[0]["url"] == API + "assets/" + str(found[0]["id"]),
            "Release asset unavailable")
    return found[0]["url"]


def collect(source, destination):
    destination.mkdir()
    routes = {}
    for name, expected in EXPECTED["archives"].items():
        if source == "release":
            routes[name] = obtain([BASE + quote(name), lambda: asset_address(name)],
                                  name, expected, destination)
        else:
            obj = HERE.parent / "archives" / name
            require(not obj.is_symlink() and obj.is_file(), "Missing " + name)
            shutil.copyfile(obj, destination / name)
            routes[name] = 0
    match(entries(destination), EXPECTED["archives"], "Distribution")
    listed = {}
    for entry in (destination / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        checksum, name = entry.split("  ", 1)
        require(name not in listed, "Duplicate item")
        listed[name] = checksum
    match(listed, {n: h for n, h in EXPECTED["archives"].items() if n != "SHA256SUMS.txt"},
          "SHA-256 inventory")
    return routes


def unpack(path, where, expected, prefix=""):
    # Normalize the extraction root just like each destination. A temporary
    # directory may have a different absolute spelling through a filesystem link.
    where = where.resolve(strict=True)
    wanted = {prefix + n: h for n, h in expected.items()}
    with zipfile.ZipFile(path) as z:
        require(len(z.namelist()) == len(wanted) and set(z.namelist()) == set(wanted),
                "Wrong contents of " + path.name)
        for info in z.infolist():
            name = info.filename
            safe = PurePosixPath(name)
            require(not safe.is_absolute() and ".." not in safe.parts and "\\" not in name
                    and safe.as_posix() == name and info.file_size < 20_000_000,
                    "Bad member of " + path.name)
            target = (where / name).resolve()
            require(target.is_relative_to(where), "Bad archive path")
            data = z.read(info)
            require(digest(data) == wanted[name], name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(data)


def public_files(work, supplied):
    target = work / "raw"
    target.mkdir()
    sources = text_table(work / STUDY / "public_inputs.csv")
    routes = {}
    for row in sources:
        name = row["file"]
        require(EXPECTED["inputs"][name] == row["sha256"], "Wrong input identity")
        if supplied is not None:
            shutil.copyfile(supplied / name, target / name)
            routes[name] = 0
        else:
            addresses = [row["url"]]
            if name == "Zenodo_Deposit.zip":
                addresses.append("https://zenodo.org/api/records/21411487/files/Zenodo_Deposit.zip/content")
            routes[name] = obtain(addresses, name, row["sha256"], target, int(row["bytes"]))
    match(entries(target), EXPECTED["inputs"], "Input")
    return routes


def step(label, argv, folder, *, sensitive=False, isolate=True):
    started = time.monotonic()
    command = [PY] + (["-I"] if isolate else []) + ["-B", "-X", "utf8", *map(str, argv)]
    env = dict(os.environ, PYTHONPATH="", PYTHONHOME="", PYTHONDONTWRITEBYTECODE="1",
               PYTHONNOUSERSITE="1", PIP_NO_INDEX="1", PIP_NO_CACHE_DIR="1")
    child = subprocess.run(command, capture_output=True, cwd=folder, env=env, timeout=1200)
    std = child.stdout.decode("utf-8", "replace")
    err = child.stderr.decode("utf-8", "replace")
    if child.returncode:
        if sensitive:
            # File names and line numbers in the verifier are enough for triage.
            sites = re.findall(r'File "[^"]*[/\\]([A-Za-z0-9_]+\.py)", line (\d+)', err)
            print("Failing frames", sites[-8:])
            for line in err.splitlines():
                if re.fullmatch(r"ValueError: aggregate differs in [A-Za-z0-9_./-]+", line):
                    print(line)
        else:
            print((std + err)[-1300:])
        raise RuntimeError(label + " exited " + str(child.returncode))
    elapsed = time.monotonic() - started
    print(f"PASS {label} ({elapsed:.2f} s)", flush=True)
    return std, err


def install_and_test(work):
    study = work / STUDY
    source = work / SOURCE
    archives = work / "artifacts"
    require(file_hash(study / "kit/wheel" / WHEEL) == file_hash(archives / WHEEL),
            "Study and release wheel differ")
    step("study inventory", ["reproduce.py", "check"], study)
    pip = ["-m", "pip", "--isolated", "install", "--no-index", "--no-cache-dir", "--no-deps",
           "--disable-pip-version-check", "--no-compile"]
    step("frozen wheel", [*pip, "--force-reinstall", archives / WHEEL], work)
    step("installed example", ["tools/check_install.py"], source)
    step("study smoke", ["reproduce.py", "smoke"], study)
    step("negative boundary controls", ["benchmarks/test_boundary_contract.py"], study)
    # Build the source distribution in a separate target. Compare every installed
    # module, schema and synthetic sample to the release source.
    alt = work / "sdist-target"
    step("source distribution", [*pip, "--no-build-isolation", "--target", alt, archives / SDIST], work)
    compare = ('import sys, pathlib, json; sys.path.insert(0,sys.argv[1]); '
               'import scorepolicyaudit as spa; from scorepolicyaudit.__main__ import demo; '
               'assert pathlib.Path(spa.__file__).resolve().is_relative_to(pathlib.Path(sys.argv[1])); '
               'assert spa.__version__=="1.0.0" and demo()["movement"]["decision_changes"]==2')
    step("source distribution demo", ["-c", compare, alt], work)
    match(entries(alt / "scorepolicyaudit"), entries(source / "src/scorepolicyaudit"), "Installed source")
    step("installed synthetic cases", ["examples/verify_install.py"], source)
    _, report = step("regression suite", ["-m", "unittest", "discover", "-s", "tests", "-t", "."], source)
    require("Ran 197 tests" in report and report.strip().endswith("OK"), "Unexpected unit test count")
    out, _ = step("200000 combinations", ["-m", "benchmarks.exhaustive"], source, isolate=False)
    first = out.find("{")
    counts = json.loads(out[first:])
    require([counts[key] for key in ["total", "feasible", "unavailable", "mismatches"]] ==
            [200000, 176000, 24000, 0] and counts["max_abs_error"] <= 1e-12, "Exhaustive result")
    probes = json.loads(step("34 interface checks", ["../analysis/probe.py"], study)[0])
    require(probes["test_count"] == 34, "Interface test count")
    return {"wheel": "passed", "sdist": "passed", "unit_tests": 197, "probes": 34,
            "exhaustive": 200000, "mismatches": 0, "max_error": counts["max_abs_error"]}


def reproduce(work):
    study = work / STUDY
    reference = work / REFERENCE

    def execute(label, *args):
        return step(label, args, study, sensitive=True)[0]

    execute("original public panels", "reproduce.py", "public", "--data", "../raw", "--out", "../results")
    tables = work / "results/tables"
    match(entries(tables), entries(reference / "original"), "Original results")
    panel = read_json(tables / "panels.json")
    require([panel[n] for n in ["conditions", "strict_replays", "available", "insufficient", "build"]]
            == [185, 185, 179, 6, EXPECTED["product_fingerprint"]], "Public panel counts")
    example = execute("worked substitution", "../analysis/example.py")
    require(example.strip().splitlines() == ["undeclared_or_protected", "passed", "90 21"], "Example")
    independent = json.loads(execute("independent original calculations", "../analysis/independent.py"))
    require(independent == EXPECTED["prior"], "Independent totals differ")
    execute("derive", "../analysis/derive.py")
    match(entries(work / "derived"), EXPECTED["intermediate"], "Intermediate data")
    execute("six experiments and independent checks", "../extensions/extend.py")
    before = entries(reference / "expanded")
    after = entries(work / "expanded")
    for key in ["exp05/times.csv", "exp05/timing_environment.json"]:
        before.pop(key)
        after.pop(key)
    match(after, before, "New analyses")
    match(entries(work / "summary"), entries(reference / "summary"), "Summaries")
    current = read_json(work / "expanded/exp05/timing_environment.json")
    require(current["python"] == platform.python_version() and current["pandas"] == "3.0.3",
            "Clock environment")
    execute("fresh machine timings", "../extensions/summarize.py", "--src", "../expanded",
            "--times", "../expanded/exp05/times.csv", "--out", "../local_summary")
    timing = text_table(work / "local_summary/time_summary.csv")
    medians = {x["method"]: round(float(x["median_ms"]), 5) for x in timing
               if x["group"] == "valid" and x["n"] == "all" and x["cases"] == "144"}
    require(set(medians) == {"inner", "checked", "audit"} and min(medians.values()) > 0, "Timing rows")
    oracle = read_json(work / "extensions/expected.json")["crosscheck"]
    require(oracle == read_json(reference / "validation/independent_check.json")
            and sum(oracle["checked"].values()) == 172581, "Independent check totals")
    require(oracle["cases"] == {"allocation_ok": 1258, "allocation_shortage": 2,
                                "contrast_ok": 7536, "contrast_shortage": 24}, "Eligibility totals")
    execute("tables and vector figures", "../extensions/display.py")
    return {"original_conditions": 185, "feasible": 179, "shortages": 6,
            "original_files": 17, "intermediates": 11, "studies": 6,
            "deterministic_expanded_files": len(after), "summaries": 7,
            "independent_fields": sum(oracle["checked"].values()),
            "checks": oracle["cases"], "trial_rows": oracle["synthetic"]["trials"],
            "fresh_valid_median_ms": medians,
            "same_clock_metadata": current == read_json(reference / "expanded/exp05/timing_environment.json")}


def check_displays(work):
    from pypdf import PdfReader
    folder = work / "revised"
    actual = entries(folder)
    ref = EXPECTED["display"]
    require(actual.keys() == ref.keys(), "Display file set")
    match({k: h for k, h in actual.items() if not k.endswith(".pdf")},
          {k: h for k, h in ref.items() if not k.endswith(".pdf")}, "Plot data and tables")
    byte_equal = 0
    for n, expected_stream in EXPECTED["figure_stream"].items():
        pdf = PdfReader(folder / n)
        require(len(pdf.pages) == 1 and digest(pdf.pages[0].get_contents().get_data()) == expected_stream,
                "Different drawing operations: " + n)
        byte_equal += actual[n] == ref[n]
    return {"tables_and_plot_inputs": 12, "figures_checked": 8,
            "matched_pdf_streams": 8, "byte_identical_figures": byte_equal}


def run_audit(args, work):
    import importlib.metadata as metadata
    require(sys.prefix != sys.base_prefix and sys.flags.isolated and sys.dont_write_bytecode
            and not sys.flags.optimize, "Use python -I -B from a fresh virtual environment")
    require(sys.version_info[:3] == (3, 11, 9), "Use CPython 3.11.9 for the archived study pipeline")
    requirements = (HERE / "requirements.txt").read_text(encoding="ascii").splitlines()
    for line in requirements:
        if line and not line.startswith("#"):
            key, value = line.split()[0].split("==")
            require(metadata.version(key) == value, "Version mismatch for " + key)
    require(EXPECTED["software"] == PROJECT and EXPECTED["version"] == "1.0.0", "Wrong release")
    archives = work / "artifacts"
    routes = collect(args.source, archives)
    sys.path.insert(0, str(HERE))
    from verify_licenses import verify
    verify(archives, EXPECTED)
    print("PASS six archives, licenses, build identities and checksum inventory", flush=True)
    unpack(archives / (STUDY + ".zip"), work, EXPECTED["study"], STUDY + "/")
    unpack(archives / (SOURCE + ".zip"), work, EXPECTED["source"], SOURCE + "/")
    unpack(archives / (REFERENCE + ".zip"), work, EXPECTED["reference"], REFERENCE + "/")
    unpack(archives / (COMPANION + ".zip"), work, EXPECTED["code"])
    receipt = {"source": args.source, "software": "ScorePolicyAudit", "version": "1.0.0",
               "system": platform.system(), "machine": platform.machine(),
               "python": platform.python_version(), "asset_routes": routes,
               "inventory_sha256": EXPECTED["archives"]["SHA256SUMS.txt"]}
    if args.source == "release":
        require(all(i > 0 for i in routes.values()), "Unverified release")
    receipt["input_routes"] = public_files(work, args.inputs)
    print("PASS three public input digests", flush=True)
    receipt.update(install_and_test(work))
    receipt.update(reproduce(work))
    receipt.update(check_displays(work))
    match(entries(work / STUDY), EXPECTED["study"], "Protected kit")
    match(entries(work / SOURCE), EXPECTED["source"], "Protected source")
    match(entries(archives), EXPECTED["archives"], "Protected archives")
    match(entries(work / "raw"), EXPECTED["inputs"], "Protected public inputs")
    receipt.update(status="passed", elapsed_s=round(time.monotonic() - START, 3))
    line = json.dumps(receipt, sort_keys=True, allow_nan=False)
    (work / "receipt.json").write_text(line + "\n", encoding="utf-8")
    print("SPA_VERIFIED " + line, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=["checkout", "release"], required=True,
                        help="Use the local snapshot or fetch the public release without authentication")
    parser.add_argument("--inputs", type=Path, help="Previously obtained public input folder, local use only")
    parser.add_argument("--out", type=Path, help="New, local output outside the repository. Contains source data.")
    args = parser.parse_args()
    require(not os.environ.get("GITHUB_ACTIONS") or (args.inputs is None and args.out is None),
            "Hosted verification must fetch its own inputs and discard its workspace")
    if args.out is not None:
        work = args.out.resolve()
        require(not work.is_relative_to(HERE.parent), "Keep the outputs outside the source tree")
        work.mkdir(parents=True, exist_ok=False)
        run_audit(args, work)
    else:
        with tempfile.TemporaryDirectory(prefix="policy-audit-") as tmp:
            run_audit(args, Path(tmp).resolve())


if __name__ == "__main__":
    main()

