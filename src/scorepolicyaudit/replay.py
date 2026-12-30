# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Strict byte checks precede reconstruction. Never trust paths from a record."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from ._record import check_contract, check_policy
from .core import VERSION, AuditError
from .metrics import evaluate
from .storage import artifacts, run_directory, stage, table_digest, write_json
from .threshold import apply, freeze
from .validation import decode, load_scores, load_labels, check_manifest, sha

ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, RecursionError)


def _check(ok, reason):
    if not ok:
        raise AuditError(reason)


def _bytes(path, digest, field):
    _check(not path.is_symlink(), field + " link")
    raw = path.read_bytes()
    _check(sha(raw) == digest, field + " SHA-256")
    return raw


def read_record(directory, *, strict_version=True, report=None, reviewed_record_sha256=None):
    path = directory / "record.json"
    _check(not path.is_symlink(), "linked record")
    raw = path.read_bytes()
    digest = sha(raw)
    pinned = reviewed_record_sha256 is not None
    if report is not None:
        report["record_sha256"] = digest
        if pinned:
            report["reviewed_record_match"] = False
    if pinned:
        _check(type(reviewed_record_sha256) is str and digest == reviewed_record_sha256,
               "reviewed record SHA-256")
        if report is not None:
            report["reviewed_record_match"] = True
    rec = decode(raw)
    check_contract(rec, strict_version=strict_version,
                   report={} if report is None else report, pinned=pinned)
    ref = rec["reference_run"]
    _check(ref is None or (isinstance(ref, str) and ref.strip()), "reference_run")
    a = rec["allocation"]
    counts = {"k", "strict", "m", "d", "candidates"}
    _check(isinstance(a, dict) and a.keys() == counts | {"available"}
           and type(a["available"]) is bool
           and all(type(a[k]) is int and a[k] >= 0 for k in counts), "allocation fields")
    _check(rec["run_id"] == directory.name == rec["output"] and
           re.fullmatch(r"run-[0-9a-f]{32}", directory.name), "run_id")
    check_manifest(rec["manifest"])
    expected = {"rows.csv"} if rec["labels_sha256"] is None else {"rows.csv", "metrics.csv"}
    results = rec["results"]
    _check(isinstance(results, dict) and results.keys() == expected, "result inventory")
    digests = [rec["manifest_sha256"], rec["policy_sha256"], *results.values()]
    if rec["labels_sha256"] is not None:
        digests.append(rec["labels_sha256"])
        _check(rec["labels_sha256"] == rec["manifest"].get("labels_sha256", rec["labels_sha256"]),
               "label registration")
    if rec["source_manifest_sha256"] is not None or rec["source_labels_sha256"] is not None:
        digests.extend([rec["source_manifest_sha256"], rec["source_labels_sha256"]])
    _check(all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in digests),
           "record digests")
    return rec


def read_policy(directory, rec):
    p = decode(_bytes(directory / "policy.json", rec["policy_sha256"], "policy"))
    check_policy(p, rec["manifest"])
    _check(p["source_manifest_sha256"] == rec["source_manifest_sha256"] and
           p["source_labels_sha256"] == rec["source_labels_sha256"], "source registration")
    return p


def check_files(directory, rec):
    for name, digest in rec["results"].items():
        path = directory / name
        _check(not path.is_symlink() and table_digest(path) == digest, name + " SHA-256")
    metrics = directory / "metrics.csv"
    if "metrics.csv" not in rec["results"]:
        _check(not (metrics.exists() or metrics.is_symlink()), "unexpected metrics")


def _input(directory, expected, digest, labels, prefix):
    raw = (directory / "manifest.json").read_bytes()
    current = decode(raw)
    _check(current.keys() == expected.keys(), prefix + " manifest fields")
    diff = sorted(k for k in expected if current[k] != expected[k])
    _check(not diff, prefix + " manifest fields " + ",".join(diff))
    _check(sha(raw) == digest, prefix + " manifest SHA-256")
    _check(sha((directory / "scores.csv").read_bytes()) == expected["scores_sha256"],
           prefix + " scores SHA-256")
    if labels is not None:
        _check(sha((directory / "labels.csv").read_bytes()) == labels, prefix + " labels SHA-256")


def _identical(original, computed):
    """Compare the actual streams without buffering a second large results table."""
    _check(not original.is_symlink(), "linked result")
    with original.open("rb") as a, computed.open("rb") as b:
        while True:
            block = a.read(1024 * 1024)
            _check(block == b.read(1024 * 1024), "recomputed " + computed.name)
            if not block:
                return


def rebuild(temp, original, rec, policy, inputs, source):
    if policy["source_manifest"] is not None:
        p = freeze(source, target_sensitivity=policy["target_sensitivity"])
    else:
        p = freeze(cutoff=policy["cutoff"], reason=policy["reason"])
    wh = None if policy["rule"] == "None" else (policy["rule"], policy["rate"])
    rows = apply(load_scores(inputs), p, withholding=wh, allow_transfer=policy["allow_transfer"])
    _check(rows.scores.manifest_hash == rec["manifest_sha256"], "input changed during replay")
    labels = load_labels(inputs) if rec["labels_sha256"] is not None else None
    if labels is not None:
        _check(labels.digest == rec["labels_sha256"], "label change during replay")
    a = rows.allocation
    _check(rec["allocation"] == dict(k=a.k, strict=a.strict, m=a.m, d=a.d,
                                     candidates=a.candidates, available=a.weights is not None),
           "boundary summary")
    run = evaluate(rows, labels)
    with TemporaryDirectory(dir=temp) as tmp:
        root = Path(tmp)
        policy_hash, results = artifacts(run, root)
        _check(policy_hash == rec["policy_sha256"], "recomputed policy")
        _check(results == rec["results"], "recomputed results")
        for name in ("policy.json", *rec["results"]):
            _identical(original / name, root / name)


def replay(record, *, inputs, source=None, out=None, strict_version=False,
           reviewed_record_sha256=None) -> dict:
    """Recalculate a compatible record, optionally requiring the exact source.

    Default replay accepts known 1.0.0 source fingerprints under the same
    record and calculation contract. A different source is reported as
    compatible_build. Strict mode requires a source match. Historical product
    exceptions and their independent record digest requirements are separate.
    A failed check identifies the stage and never updates the original run.
    """
    _check(type(strict_version) is bool, "strict_version must be a bool")
    directory = run_directory(record)
    destination = directory.parent if out is None else Path(out).resolve()
    _check(not destination.is_relative_to(directory), "validation output inside run")
    steps = dict.fromkeys(("record", "target", "policy", "source", "saved_results",
                           "recalculation"), "NOT VERIFIED")
    result = dict(status="FAIL", steps=steps, reason=None, strict_version=strict_version,
                  current_package_version=VERSION, recorded_package_version=None,
                  version_differs=None, record_schema=None, calculation_version=None,
                  source_fingerprint=None, current_source_fingerprint=None,
                  source_fingerprint_status="not_checked", artifacts_match=None)
    with stage(destination, "check") as (temp, final):
        step = "record"
        try:
            rec = read_record(directory, strict_version=strict_version, report=result,
                              reviewed_record_sha256=reviewed_record_sha256)
            result["reference_run"] = rec["run_id"]
            steps[step] = "PASS"
            step = "target"
            inputs = Path(inputs).resolve()
            _input(inputs, rec["manifest"], rec["manifest_sha256"], rec["labels_sha256"], step)
            steps[step] = "PASS"
            step = "policy"
            p = read_policy(directory, rec)
            steps[step] = "PASS"
            step = "source"
            result["source_required"] = p["source_manifest"] is not None
            if result["source_required"]:
                _check(source is not None, "source required")
                source = Path(source).resolve()
                _input(source, p["source_manifest"], rec["source_manifest_sha256"],
                       rec["source_labels_sha256"], step)
                steps[step] = "PASS"
            else:
                _check(source is None, "unexpected source")
            step = "saved_results"
            check_files(directory, rec)
            steps[step] = "PASS"
            step = "recalculation"
            rebuild(temp, directory, rec, p, inputs, source)
            _bytes(directory / "record.json", result["record_sha256"], "record")
            steps[step] = "PASS"
            result.update(status="PASS", artifacts_match=True)
        except ERRORS as exc:
            steps[step] = "FAIL"
            result["reason"] = str(exc) if isinstance(exc, AuditError) else type(exc).__name__
        write_json(temp / "validation.json", result)
    return dict(result, path=str(final / "validation.json"))
