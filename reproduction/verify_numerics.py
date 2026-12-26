# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Offline numerical checks of the installed build against the six bundled archives."""
import argparse
import csv
from decimal import Decimal, localcontext
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reproduction"))
from verify_licenses import require, verify
from verify_release import EXPECTED, STUDY, WHEEL, unpack
from scorepolicyaudit._record import source_fingerprint


def command(bench, *args):
    job = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", *args],
                         cwd=bench, check=True, stdout=subprocess.PIPE, timeout=2700)
    return job.stdout.decode("utf-8")


def report(kind, **result):
    print(kind, json.dumps(result, sort_keys=True, allow_nan=False), flush=True)


def oracle(bench, temp):
    target = temp / "checks"
    command(bench, "accuracy.py", str(target))
    output = json.loads((target / "checks.result.json").read_bytes())
    for k, wanted in {"counts": {"random": 640, "toy": 1284, "insufficient": 252},
                      "round_trips": 6528, "reversals": 5772, "failures": 0}.items():
        require(output[k] == wanted, k)
    report("ORACLE_OK", counts=output["counts"], max_error=output["max_vs_reference"],
           round_trips=output["round_trips"], reversals=output["reversals"])


def edges(bench, temp):
    command(bench, "test_boundary_contract.py")
    for name in ["sparse", "dense", "W50000", "W50001", "X20", "X50", "X67"]:
        inputs = None
        for method in ("exact", "float64", "auto"):
            dest = temp / (name + "-" + method)
            command(bench, "boundaries.py", name, method, str(dest))
            data = json.loads((dest / "measurement.result.json").read_bytes())
            if inputs is None:
                inputs = data["inputs"]
            require(data["inputs"] == inputs, "Boundary inputs differ")
            r = data["result"]
            require(data["case"] == name and data["request"] == method
                    and r["status"] == "ok", "Wrong case")
            report("EDGE_CELL", case=name, n=data["n"], requested=method, used=r["used_method"],
                   probability=r["probability"], inputs=inputs, observed_seconds=data["wall"])
    report("EDGE_OK", small=6, million=15)


def matrix(bench):
    with (bench / "measured/cells.csv").open(encoding="utf-8-sig", newline="") as stream:
        cells = list(csv.DictReader(stream))
    sizes = [512, 1000, 5000, 10000, 21521, 50000, 100000, 200000, 500000, 1000000]
    grids = ("0.1", "0.01", "continuous")
    methods = ("exact", "float64", "auto")
    require(len(cells) == 90 and {(int(c["n"]), c["grid"], c["method"]) for c in cells}
            == {(n, g, m) for n in sizes for g in grids for m in methods}, "Corrupt grid")
    for size in sizes:
        for grid in grids:
            for method in methods:
                cell = json.loads(command(bench, "replay_cell.py", str(size), grid, method))
                require(cell["status"] == "PASS" and (cell["n"], cell["grid"], cell["requested"])
                        == (size, grid, method), "Wrong cell")
                prob = cell["probability"]
                if method == "exact":
                    baseline = prob
                require(abs(sum(Decimal(prob[k]) for k in ("lt", "eq", "gt")) - 1)
                        <= Decimal("1e-12"), "Invalid probability mass")
                for k in ("lt", "eq", "gt", "reversal"):
                    a, b = prob[k], baseline[k]
                    require((a is None) == (b is None), "Unexpected null")
                    if b is not None:
                        gap = abs(Decimal(a) - Decimal(b))
                        require((Decimal(a) == 0) == (Decimal(b) == 0)
                                and gap <= Decimal("1e-12") and gap <= Decimal(b) * Decimal("1e-10"),
                                "Disagreement with Exact")
                report("MATRIX_CELL", **cell)
    report("MATRIX_OK", total=90, million=9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("matrix", "edges", "oracle", "all"))
    args = parser.parse_args()
    require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode,
            "Use python -I -B without -O")
    verify(ROOT / "archives", EXPECTED)
    require(source_fingerprint() == EXPECTED["product_fingerprint"], "Wrong installed build")
    with tempfile.TemporaryDirectory() as tmp, localcontext() as ctx:
        ctx.prec = 100
        temp = Path(tmp).resolve(strict=True)
        unpack(ROOT / "archives" / (STUDY + ".zip"), temp, EXPECTED["study"], STUDY + "/")
        bench = temp / STUDY / "benchmarks"
        if args.suite in ("oracle", "all"):
            oracle(bench, temp)
        if args.suite in ("edges", "all"):
            edges(bench, temp)
        if args.suite in ("matrix", "all"):
            matrix(bench)
    report("SUITE_OK", suite=args.suite, python=platform.python_version(), os=platform.system(),
           arch=platform.machine(), wheel=EXPECTED["archives"][WHEEL],
           study=EXPECTED["archives"][STUDY + ".zip"], fingerprint=source_fingerprint())


if __name__ == "__main__":
    main()
