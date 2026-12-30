# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Offline handoff between reviewed ScorePolicyAudit 1.0.0 installations."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
ORIGINAL = "scorepolicyaudit-1.0.0-py3-none-any.whl"
BUILDS = {
    "reader": ("scorepolicyaudit-1.0.0-1replay1-py3-none-any.whl",
               "08be1b84e0db82a59169f5e24763f858d53bf71120655dc08fb317732f690f1b",
               "81bdda41711ed4ca3e358f3a444a503724405df8735907b0926fdd76a003266c"),
    "release": (ORIGINAL,
                "d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d",
                "93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081"),
    "previous": (ORIGINAL,
                 "14b4f38e86fc73b9ccf2e8d4f32dcfb64183880b387330b90e62002fb5265116",
                 "176ff062335a319d5d36bca1d46e1dbe4020dad95c204e2730e736875553ab10"),
}
OLD = ("release", "previous")
FORMAT = "scorepolicyaudit-handoff-1"
RUN = re.compile(r"run-[0-9a-f]{32}")
HEX = re.compile(r"[0-9a-f]{64}")


class Failure(Exception):
    """Messages contain only stages and public parameters."""


def need(condition, message):
    if not condition:
        raise Failure(message)


def digest(path):
    need(path.is_file() and not path.is_symlink(), "missing or linked file")
    with path.open("rb") as f:
        return __import__("hashlib").file_digest(f, "sha256").hexdigest()


def directory(path):
    name = Path(path)
    need(name.is_dir() and not name.is_symlink(), "expected a regular directory")
    return name.resolve(strict=True)


def run_dir(path):
    p = Path(path)
    run = directory(p.parent if p.name == "record.json" else p)
    need(RUN.fullmatch(run.name), "invalid run folder")
    return run


def run_under(root, key):
    need(isinstance(key, str) and RUN.fullmatch(key), "invalid run identifier")
    out = run_dir(root / key)
    need(out.parent == root.resolve() and out.name == key, "unexpected output path")
    return out


def encode(value):
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode("ascii") + b"\n"


def document(path):
    def unique(pairs):
        values = dict(pairs)
        need(len(values) == len(pairs), "duplicate JSON field")
        return values
    need(path.is_file() and not path.is_symlink(), "missing or linked JSON")
    obj = json.loads(path.read_bytes(), object_pairs_hook=unique)
    need(isinstance(obj, dict), "invalid JSON document")
    return obj


@contextmanager
def fresh(out, protected):
    """Publish a complete bundle only after all checks have succeeded."""
    path = Path(out)
    need(not path.is_symlink() and not path.exists(), "output already exists")
    dest = path.resolve()
    need(not any(dest.is_relative_to(p) for p in protected), "output inside protected data")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".handoff-") as staging:
        work = Path(staging).resolve() / "pending"
        work.mkdir()
        yield work
        need(not path.is_symlink() and not dest.exists(), "output already exists")
        work.rename(dest)


def load_wheel(build, folder):
    # The verified bytes are also the exact bytes unpacked, even if a file is replaced.
    name, expected, fingerprint = BUILDS[build]
    wheel = ROOT / "wheels" / build / name
    need(not wheel.is_symlink() and wheel.is_file(), "missing or linked wheel")
    raw = wheel.read_bytes()
    need(sha256(raw).hexdigest() == expected, "wheel SHA-256 mismatch")
    with ZipFile(io.BytesIO(raw)) as z:
        members = [n for n in z.namelist() if n.startswith("scorepolicyaudit/")]
        need(len(members) == 36 and z.testzip() is None, "wheel content")
        z.extractall(folder, members=members)
    sys.path.insert(0, str(folder))
    import scorepolicyaudit as spa
    from scorepolicyaudit._record import source_fingerprint
    need(Path(spa.__file__).resolve().is_relative_to(folder) and
         spa.__version__ == "1.0.0" and source_fingerprint() == fingerprint, "reader identity")
    return spa


def checked(spa, run, target, source, tmp, strict, pin):
    r = spa.replay(run, inputs=target, source=source, strict_version=strict,
                   reviewed_record_sha256=pin, out=tmp)
    bad = next((k for k, value in r["steps"].items() if value == "FAIL"), "content")
    need(r["status"] == "PASS" and r["artifacts_match"] is True and
         r["steps"]["recalculation"] == "PASS", "replay failed at " + bad)
    need(r["record_schema"] == "record-3" and not r["product_differs"]
         and r["calculation_version"] == "binary-policy-1", "unsupported contract")
    return r["source_fingerprint"]


def create(spa, job, target, source):
    """Create a new native run by calling the writer's public API."""
    parent = run_dir(job["parent"])
    meta = document(parent / "record.json")
    policy = document(parent / "policy.json")
    need(digest(parent / "record.json") == job["parent_digest"], "parent changed")
    if policy["source_manifest"] is None:
        need(source is None, "unexpected validation data")
        frozen = spa.freeze(cutoff=policy["cutoff"], reason=policy["reason"])
    else:
        need(source is not None, "validation data required")
        frozen = spa.freeze(source, target_sensitivity=policy["target_sensitivity"])
    rule = policy["rule"]
    wh = None if rule == "None" else (rule, policy["rate"])
    rows = spa.apply(spa.load_scores(target), frozen, withholding=wh,
                     allow_transfer=policy["allow_transfer"])
    labels = spa.load_labels(target) if meta["labels_sha256"] is not None else None
    return spa.evaluate(rows, labels, out=job["output"], reference=meta["run_id"]).path


def worker(build, requests):
    # One Python process per wheel. No pip, network, global package or shared import state.
    with TemporaryDirectory() as folder:
        tmp = Path(folder).resolve()
        spa = load_wheel(build, tmp)
        result = []
        for task in requests:
            if task["kind"] == "demo":
                target = Path(task["input"])
                shutil.copytree(tmp / "scorepolicyaudit/samples/alpha", target)
                rule = spa.freeze(cutoff="0.50", reason="four-row synthetic example")
                rows = spa.apply(spa.load_scores(target), rule, withholding=("Closest", "0.25"))
                run = spa.evaluate(rows, spa.load_labels(target), out=task["output"]).path
                result.append(run.name)
                continue
            target = directory(task["input"])
            source = directory(task["source"]) if task["source"] else None
            if task["kind"] == "create":
                run = create(spa, task, target, source)
                check = dict(strict=True, pin=digest(run / "record.json"))
            else:
                need(task["kind"] == "verify", "unknown operation")
                run = run_dir(task["run"])
                check = dict(strict=task["strict"], pin=task["pin"])
            fp = checked(spa, run, target, source, tmp, **check)
            result.append(dict(run=run.name, source=fp))
        return result


def call(build, tasks):
    need(build in BUILDS and tasks, "unknown build or empty request")
    child = subprocess.run([sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve()),
                            "_worker", build], input=encode(tasks), capture_output=True)
    if child.returncode:
        msg = child.stderr.decode("ascii", errors="replace").strip()
        raise Failure(build + " | " + (msg if msg.startswith("STOP ") else "isolated worker failed"))
    results = json.loads(child.stdout)
    need(len(results) == len(tasks), "worker response")
    return results


def job(run, target, source=None, pin=None, strict=False):
    return dict(kind="verify", run=str(run), input=str(target), source=str(source) if source else None,
                pin=pin or digest(run / "record.json"), strict=strict)


def artifact_map(run):
    doc = document(run / "record.json")
    return {name: digest(run / name) for name in
            (["policy.json", "rows.csv"] + (["metrics.csv"] if doc["labels_sha256"] else []))}


def compare_native(parent, native, build):
    a, b = (document(path / "record.json") for path in (parent, native))
    need(parent.name != native.name and b["reference_run"] == parent.name and
         b["source_fingerprint"] == BUILDS[build][2], "native provenance")
    varying = {"run_id", "output", "reference_run", "source_fingerprint"}
    need({k: v for k, v in a.items() if k not in varying} ==
         {k: v for k, v in b.items() if k not in varying}, "record contract differs")
    for name in artifact_map(parent):
        with (parent / name).open("rb") as x, (native / name).open("rb") as y:
            while True:
                chunk = x.read(1024 * 1024)
                need(chunk == y.read(1024 * 1024), "native artifact differs")
                if not chunk:
                    break


def emit_many(entries, builds=OLD):
    """Each entry uses a separate, private staging folder. Callers publish only on success."""
    originals = [job(src, target, val, pin) for src, target, val, pin, _ in entries]
    parents = call("reader", originals)
    receipts = []
    for (src, _, _, _, _), item, task in zip(entries, parents, originals, strict=True):
        receipts.append(dict(format=FORMAT, package_version="1.0.0", parent=src.name,
                             parent_sha256=task["pin"], parent_source=item["source"],
                             files=artifact_map(src), copies={}))
    for build in builds:
        tasks = [dict(kind="create", parent=task["run"], parent_digest=task["pin"],
                      input=task["input"], source=task["source"], output=str(dest / build))
                 for task, (*_, dest) in zip(originals, entries, strict=True)]
        made = call(build, tasks)
        for (src, _, _, _, dest), result, record in zip(entries, made, receipts, strict=True):
            native = run_under(dest / build, result["run"])
            compare_native(src, native, build)
            record["copies"][build] = dict(run=native.name, record_sha256=digest(native / "record.json"),
                                           source=result["source"], wheel_sha256=BUILDS[build][1])
    call("reader", originals)
    for (src, _, _, _, dest), record in zip(entries, receipts, strict=True):
        need(record["files"] == artifact_map(src) and
             record["parent_sha256"] == digest(src / "record.json"), "parent changed")
        with (dest / "receipt.json").open("xb") as f:
            f.write(encode(record))
    verify_many([(dest, target, val) for _, target, val, _, dest in entries])


def verify_many(entries):
    checks = {key: [] for key in BUILDS}
    for folder, target, source in entries:
        rec = document(folder / "receipt.json")
        need(rec.get("format") == FORMAT and rec["package_version"] == "1.0.0" and
             RUN.fullmatch(rec["parent"]) and HEX.fullmatch(rec["parent_sha256"]) and
             rec["parent_source"] in {b[2] for b in BUILDS.values()} and
             isinstance(rec["copies"], dict) and rec["copies"] and
             set(rec["copies"]).issubset(OLD), "receipt fields")
        for name, info in rec["copies"].items():
            sub = directory(folder / name)
            need(sub.parent == folder.resolve(), "unexpected reader path")
            native = run_under(sub, info["run"])
            need(info["wheel_sha256"] == BUILDS[name][1] and info["source"] == BUILDS[name][2]
                 and info["record_sha256"] == digest(native / "record.json"), "copy identity")
            observed = document(native / "record.json")
            need(observed["reference_run"] == rec["parent"] and native.name != rec["parent"]
                 and observed["source_fingerprint"] == info["source"]
                 and rec["files"] == artifact_map(native), "receipt mismatch")
            checks[name].append(job(native, target, source, info["record_sha256"], True))
            checks["reader"].append(job(native, target, source, info["record_sha256"]))
    for build, tasks in checks.items():
        if tasks:
            call(build, tasks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="mode", required=True)
    demo = subs.add_parser("demo", help="make three native records for an invented example")
    demo.add_argument("--out", type=Path, required=True)
    vd = subs.add_parser("verify-demo", help="replay a demo folder offline")
    vd.add_argument("bundle", type=Path)
    make = subs.add_parser("export", help="generate native copies for older readers")
    make.add_argument("record", type=Path)
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--target", choices=(*OLD, "both"), default="both")
    make.add_argument("--record-sha256", help="independently stored digest of the original record")
    test = subs.add_parser("verify", help="verify a handoff with its original inputs")
    test.add_argument("bundle", type=Path)
    test.add_argument("--receipt-sha256", help="independently stored receipt digest")
    for sub in (make, test):
        sub.add_argument("--inputs", type=Path, required=True)
        sub.add_argument("--source", type=Path, help="original validation set for a fitted threshold")
    args = parser.parse_args()
    if args.mode == "demo":
        with fresh(args.out, [ROOT / "wheels"]) as dest:
            inputs = dest / "inputs"
            name, = call("reader", [dict(kind="demo", input=str(inputs), output=str(dest / "reader"))])
            primary = run_under(dest / "reader", name)
            emit_many([(primary, inputs, None, None, dest)])
    elif args.mode == "export":
        primary, inputs = run_dir(args.record), directory(args.inputs)
        source = directory(args.source) if args.source else None
        if args.record_sha256 is not None:
            need(HEX.fullmatch(args.record_sha256), "invalid trusted digest")
        with fresh(args.out, [primary, inputs, ROOT / "wheels"] + ([source] if source else [])) as dest:
            emit_many([(primary, inputs, source, args.record_sha256, dest)],
                      OLD if args.target == "both" else (args.target,))
    else:
        place = directory(args.bundle)
        if args.mode == "verify-demo":
            inputs = directory(place / "inputs")
            meta = document(place / "receipt.json")
            need(set(meta["copies"]) == set(OLD) and meta["parent_source"] == BUILDS["reader"][2],
                 "demo requires both old builds and the current reader")
            primary = run_under(directory(place / "reader"), meta["parent"])
            call("reader", [job(primary, inputs, pin=meta["parent_sha256"], strict=True)])
            need(meta["files"] == artifact_map(primary), "demo artifacts")
            verify_many([(place, inputs, None)])
        else:
            if args.receipt_sha256 is not None:
                need(digest(place / "receipt.json") == args.receipt_sha256, "receipt digest")
            verify_many([(place, directory(args.inputs), directory(args.source) if args.source else None)])
    root = args.out if hasattr(args, "out") else args.bundle
    print("PASS", args.mode, "| receipt SHA-256", digest(root / "receipt.json"))


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "_worker":
            need(sys.flags.isolated and sys.flags.no_site and sys.argv[2] in BUILDS, "isolation")
            sys.stdout.buffer.write(encode(worker(sys.argv[2], json.load(sys.stdin.buffer))))
        else:
            main()
    except Failure as exc:
        sys.exit("STOP " + str(exc))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, ArithmeticError):
        sys.exit("STOP invalid or inaccessible files or arguments")
