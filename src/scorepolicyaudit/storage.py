# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""All run artifacts are committed together under a fresh, unguessable name."""
import csv
import hashlib
import shutil
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from itertools import islice
from uuid import uuid4
from ._record import build_fields
from .core import Run, SCHEMA, VERSION
from .threshold import policy_dict
from .validation import encode, sha


def run_directory(value):
    """Resolve the supplied folder, including the parent of a bare record.json.

    Never construct a path from keys inside a saved record. Leave file
    existence checks to the consumer so replay can report a failed stage.
    """
    path = Path(value)
    directory = path.parent if path.name == "record.json" else path
    try:
        return directory.resolve()
    except (RuntimeError, OSError):
        raise OSError("invalid run directory") from None


@contextmanager
def stage(out, prefix):
    root = Path(out).resolve()
    root.mkdir(parents=True,exist_ok=True)
    name = prefix + "-" + uuid4().hex
    temp, final = root/("."+name), root/name
    temp.mkdir()
    try:
        yield temp, final
        temp.rename(final)
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise


def write_json(path, value):
    """Check the emitted bytes before the staging directory becomes visible."""
    data = encode(value)
    if path.write_bytes(data) != len(data) or path.read_bytes() != data:
        raise OSError("JSON write verification failed")
    return sha(data)


class _TableWriter:
    """Hash the intended UTF-8 stream while csv.writer serializes one row at a time."""
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()
        self.pending = []

    def write(self, text):
        self.pending.append(text)
        if len(self.pending) == 512 or len(text) > 4096:
            self.flush()
        return len(text)

    def flush(self):
        if not self.pending:
            return
        data = "".join(self.pending).encode("utf-8")
        self.pending.clear()
        if self.stream.write(data) != len(data):
            raise OSError("incomplete table write")
        self.digest.update(data)


def table_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_table(path, header, data, *, lines=False):
    with path.open("wb") as stream:
        sink = _TableWriter(stream)
        writer = csv.writer(sink, lineterminator="\n")
        writer.writerow(header)
        if lines:
            sink.flush()
            stream_lines = iter(data)
            while batch := list(islice(stream_lines, 512)):
                sink.pending = batch
                sink.flush()
        else:
            writer.writerows(data)
        sink.flush()
    digest = table_digest(path)
    if digest != sink.digest.hexdigest():
        raise OSError("table write verification failed")
    return digest


def details(run):
    r = run.rows
    s = r.scores
    for i,key in enumerate(s.ids):
        pred = r.decisions[i]
        w = None if r.allocation.weights is None else r.allocation.weights[i]
        y = None if run.labels is None else run.labels.values[key]
        valid = y is not None and w is not None
        yield (key,s.groups[i] if s.groups else "",s.values[i],pred,w,
               int(0 < w < 1) if w is not None else None, y,
               (1-w)*int(y==1 and not pred) if valid else None,
               (1-w)*int(y==0 and pred) if valid else None)


def artifacts(run: Run, directory: Path):
    a = run.rows.allocation
    policy_digest = write_json(directory / "policy.json", policy_dict(run.rows))
    rows_header = ("observation_id group_id score decision weight partial_boundary "
                   "y_true fn_contribution fp_contribution").split()
    results = {"rows.csv": write_table(directory / "rows.csv", rows_header, details(run))}
    if run.labels is not None:
        coverage = run.metrics["coverage"].value
        metrics = ((k, m.numerator, m.denominator, m.value, m.unit, m.status, a.k, coverage)
                   for k, m in run.metrics.items())
        header = "metric numerator denominator value unit status k coverage".split()
        results["metrics.csv"] = write_table(directory / "metrics.csv", header, metrics)
    return policy_digest, results


def save(run, out, reference):
    with stage(out,"run") as (temp, final):
        policy_digest, results = artifacts(run, temp)
        r, a = run.rows, run.rows.allocation
        record = dict(schema_version=SCHEMA, package_version=VERSION, run_id=final.name,
                      **build_fields(),
                      reference_run=reference, output=final.name, manifest=dict(r.scores.meta),
                      manifest_sha256=r.scores.manifest_hash,
                      labels_sha256=run.labels.digest if run.labels is not None else None,
                      source_manifest_sha256=r.policy.source.manifest_hash if r.policy.source else None,
                      source_labels_sha256=r.policy.source_labels_hash,
                      policy_sha256=policy_digest, results=results,
                      allocation=dict(k=a.k,strict=a.strict,m=a.m,d=a.d,candidates=a.candidates,
                                      available=a.weights is not None))
        write_json(temp / "record.json", record)
    return replace(run,path=final)
