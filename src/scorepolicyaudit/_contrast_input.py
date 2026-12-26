# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Validate evaluated runs for saved comparisons and rule contrasts.

Saved runs are reconstructed from their own full rows. The original input bytes and
validation observations are only available to replay, which remains a separate check.
"""
import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal
from itertools import islice, zip_longest
from operator import lt

from ._record import POLICY_FIELDS, check_policy
from .core import Allocation, AuditError, Labels, Policy, Rows, Run, Scores
from .metrics import evaluate
from .replay import read_policy, read_record
from .storage import details, run_directory
from .threshold import apply, freeze, policy_dict
from .validation import check_manifest, decimal, number, sha

_ROW_HEADER = ("observation_id group_id score decision weight partial_boundary "
               "y_true fn_contribution fp_contribution").split()
_METRIC_HEADER = "metric numerator denominator value unit status k coverage".split()


@dataclass(frozen=True, slots=True)
class Snapshot:
    run_id: str | None
    rows: Rows
    labels: Labels | None
    policy: dict


def _require(condition, message):
    if not condition:
        raise AuditError(message)


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _valid_key(value):
    return isinstance(value, str) and value and value.strip() == value and "\0" not in value


def _unique(ids):
    # A temporary set can exceed the size of the two run objects on long
    # inputs. Compare adjacent immutable keys in a sorted reference array.
    if len(ids) < 65536:
        return len(set(ids)) == len(ids)
    ordered = sorted(ids)
    return all(map(lt, ordered, islice(ordered, 1, None)))


def _scores(scores):
    _require(isinstance(scores, Scores) and
             all(isinstance(seq, tuple) for seq in (scores.ids, scores.values, scores.groups)),
             "invalid score structure")
    check_manifest(dict(scores.meta))
    n = len(scores.ids)
    _require(n and len(scores.values) == n and len(scores.groups) in (0, n),
             "invalid score dimensions")
    _require(_digest(scores.manifest_hash), "invalid manifest digest")
    _require(all(map(_valid_key, scores.ids)) and _unique(scores.ids),
             "invalid observation keys")
    _require(all(map(_valid_key, scores.groups)), "invalid group keys")
    numeric = Decimal if scores.meta["precision"] == "decimal" else float
    values = scores.values
    if (type(values) is tuple and n >= 4096
            and len(set(map(id, values[:4096]))) <= 2048):
        # Only skip identical immutable objects already validated in this
        # snapshot. Numeric equality alone can hide a different type or scale.
        valid = set()
        for value in values:
            key = id(value)
            if key not in valid:
                _require(type(value) is numeric and number(value, scores.meta) == value,
                         "invalid score representation")
                if len(valid) < 4096:
                    valid.add(key)
    else:
        for value in values:
            _require(type(value) is numeric and number(value, scores.meta) == value,
                     "invalid score representation")


def _checked_evaluation(rows, labels):
    if labels is not None:
        _require(isinstance(labels, Labels) and _digest(labels.digest) and
                 all(type(y) is int and y in (0, 1) for y in labels.values.values()),
                 "invalid labels")
    return evaluate(rows, labels)


def _memory(run, checked=None):
    rows = run.rows
    _require(isinstance(rows, Rows) and isinstance(rows.policy, Policy)
             and isinstance(rows.allocation, Allocation), "invalid run structure")
    # Reuse only the exact immutable table already checked in this call.
    scores = rows.scores
    if (checked is scores and type(scores) is Scores
            and all(type(t) is tuple for t in (scores.ids, scores.values, scores.groups))):
        check_manifest(dict(scores.meta))
    else:
        _scores(scores)
    source = rows.policy.source
    if source is not None:
        _scores(source)
    p = policy_dict(rows)
    check_policy(p, rows.scores.meta)
    # A sensitivity-derived cutoff must be an observed validation score.
    # Only replay can establish optimality using the original validation labels.
    if source is not None:
        _require(type(rows.policy.cutoff) is type(source.values[0])
                 and rows.policy.cutoff in source.values, "unobserved validation cutoff")
        if decimal(p["target_sensitivity"]) == 0:
            _require(rows.policy.cutoff == max(source.values), "invalid zero-target cutoff")
    a = rows.allocation
    _require(all(type(x) is int for x in (a.k, a.strict, a.m, a.d, a.candidates)),
             "invalid allocation counts")
    _require(all(type(y) is int for y in rows.decisions), "invalid decisions")
    _require(a.weights is None or all(type(w) is float for w in a.weights),
             "invalid weights")
    wh = None if a.rule == "None" else (a.rule, a.rate)
    expected = apply(rows.scores, rows.policy, withholding=wh, allow_transfer=rows.transfer_changes)
    _require(expected == rows, "inconsistent decisions or allocation")
    # Already validated tuple data can be retained instead of keeping a
    # duplicate allocation for the duration of a two-run contrast.
    if (type(rows) is Rows and type(a) is Allocation and type(rows.decisions) is tuple
            and (a.weights is None or type(a.weights) is tuple)):
        expected = rows
    evaluated = _checked_evaluation(expected, run.labels)
    _require(evaluated.metrics == run.metrics, "inconsistent metrics")
    for name, metric in evaluated.metrics.items():
        actual = run.metrics[name]
        for field in ("numerator", "denominator", "value"):
            _require(type(getattr(actual, field)) is type(getattr(metric, field)),
                     "invalid metric type")
    return Snapshot(None, expected, run.labels, p)


def _read_csv(directory, record, name):
    path = directory / name
    _require(not path.is_symlink(), "linked result")
    data = path.read_bytes()
    _require(sha(data) == record["results"][name], "result digest mismatch")
    return data


def _table(data, header):
    with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", newline="") as f:
        reader = csv.reader(f, strict=True)
        _require(next(reader, None) == header, "invalid result header")
        for fields in reader:
            _require(len(fields) == len(header), "invalid result width")
            yield fields


def _check_table(data, header, expected):
    for row, original in zip_longest(_table(data, header), expected):
        _require(original is not None and row is not None and
                 row == ["" if x is None else str(x) for x in original],
                 "inconsistent saved result")


def _saved(directory):
    rec = read_record(directory, strict_version=False)
    p = read_policy(directory, rec)
    meta = rec["manifest"]
    data = _read_csv(directory, rec, "rows.csv")
    ids, values, groups, outcomes = [], [], [], {}
    labeled = rec["labels_sha256"] is not None
    for row in _table(data, _ROW_HEADER):
        key, group, score = row[:3]
        ids.append(key)
        values.append(number(score, meta))
        if group:
            groups.append(group)
        if labeled:
            _require(row[6] in ("0", "1"), "invalid saved label")
            outcomes[key] = int(row[6])
    scores = Scores(tuple(ids), tuple(values), tuple(groups), meta, rec["manifest_sha256"])
    del ids, values, groups
    _scores(scores)
    labels = Labels(outcomes, rec["labels_sha256"]) if labeled else None

    # Only reconstruct the target calculation. Keep the original policy for
    # provenance comparisons. Never infer validation labels from target rows.
    fixed = freeze(cutoff=p["cutoff"], reason=p["reason"])
    wh = None if p["rule"] == "None" else (p["rule"], p["rate"])
    rows = apply(scores, fixed, withholding=wh)
    a = rows.allocation
    _require(rec["allocation"] == dict(k=a.k, strict=a.strict, m=a.m, d=a.d,
                                        candidates=a.candidates, available=a.weights is not None),
             "allocation summary mismatch")
    rebuilt = _checked_evaluation(rows, labels)
    _check_table(data, _ROW_HEADER, details(rebuilt))
    if labeled:
        metrics = _read_csv(directory, rec, "metrics.csv")
        coverage = rebuilt.metrics["coverage"].value
        expected = ((k, v.numerator, v.denominator, v.value, v.unit, v.status, a.k, coverage)
                    for k, v in rebuilt.metrics.items())
        _check_table(metrics, _METRIC_HEADER, expected)
    else:
        metrics = directory / "metrics.csv"
        _require(not (metrics.exists() or metrics.is_symlink()), "unexpected metrics")
    return Snapshot(rec["run_id"], rows, labels, p)


def snapshot(value, *, checked=None):
    """Treat a Run with a path as a reference to disk, including mixed calls."""
    try:
        if isinstance(value, Run):
            if value.path is None:
                return _memory(value, checked)
            value = value.path
        return _saved(run_directory(value))
    except AuditError:
        raise
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, csv.Error,
            RecursionError):
        raise AuditError("malformed run input") from None


def align(left, right):
    """Validate the rule-only contract and return right positions in left order."""
    l, r = left.rows, right.rows
    a, b = l.scores, r.scores
    _require(len(a.ids) == len(b.ids), "observation set mismatch")
    _require((left.labels is None) == (right.labels is None), "label availability mismatch")
    if left.labels is not None and left.labels is not right.labels:
        _require(left.labels.values == right.labels.values, "label mismatch")
    # File bytes may differ solely through reordering. All protected fields stay fixed.
    raw = {"scores_sha256", "labels_sha256"}
    _require({k: v for k, v in a.meta.items() if k not in raw} ==
             {k: v for k, v in b.meta.items() if k not in raw}, "target metadata mismatch")
    for key in POLICY_FIELDS - {"rule"}:
        x, y = left.policy[key], right.policy[key]
        if key in ("cutoff", "rate"):
            x, y = decimal(x), decimal(y)
        _require(x == y, "protected policy fields differ")
    _require(l.allocation.k == r.allocation.k, "quota mismatch")
    _require(bool(a.groups) == bool(b.groups), "group availability mismatch")
    if a.ids == b.ids:
        _require(a.values == b.values and l.decisions == r.decisions,
                 "scores or decisions differ")
        _require(a.groups == b.groups, "group mismatch")
        return range(len(a.ids))
    else:
        positions = {key: j for j, key in enumerate(b.ids)}
        try:
            order = tuple(positions[key] for key in a.ids)
        except KeyError:
            raise AuditError("observation set mismatch") from None
    for i, j in enumerate(order):
        _require(a.values[i] == b.values[j] and l.decisions[i] == r.decisions[j],
                 "scores or decisions differ")
        _require(not a.groups or a.groups[i] == b.groups[j], "group mismatch")
    return order
