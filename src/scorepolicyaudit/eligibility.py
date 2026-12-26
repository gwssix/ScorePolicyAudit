# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Preflight a paired experiment without generating row-level output."""
from dataclasses import dataclass
from decimal import Context, MAX_EMAX, MIN_EMIN, ROUND_HALF_EVEN, localcontext

from ._contrast_input import Snapshot, snapshot
from .comparison import _allowed_changes, _comparison_fields, _Conflict
from .core import AuditError, Run, VERSION
from .storage import run_directory
from .validation import sha


@dataclass(frozen=True, slots=True)
class _Pair:
    left: Snapshot
    right: Snapshot
    order: range | tuple
    digests: tuple


def _context():
    return localcontext(Context(prec=4096, rounding=ROUND_HALF_EVEN,
                                Emin=MIN_EMIN, Emax=MAX_EMAX))


def _directory(value):
    if isinstance(value, Run):
        if value.path is None:
            return None
        value = value.path
    return run_directory(value)


def _digest(directory):
    if directory is None:
        return None
    record = directory / "record.json"
    if record.is_symlink():
        raise AuditError("linked record")
    return sha(record.read_bytes())


def _attempt(left, right, allow_changes):
    result = dict(schema="eligibility-1", package_name="scorepolicyaudit",
                  package_version=VERSION, eligible=False, evaluated=None,
                  n=None, allowed=[], changed_fields=[], inputs={}, issues=[])

    def flag(code, *, side=None, fields=()):
        result["issues"].append(dict(code=code, side=side, fields=sorted(fields)))

    try:
        allowed = _allowed_changes(allow_changes)
    except AuditError:
        flag("invalid_experiment")
        return result, None
    result["allowed"] = sorted(allowed)

    sides, digests = [], []
    for name, value in (("left", left), ("right", right)):
        try:
            folder = _directory(value)
            digest = _digest(folder)
            item = snapshot(value, checked=sides[0].rows.scores if sides else None)
            if _digest(folder) != digest:
                raise AuditError("record changed")
        except OSError:
            flag("unreadable_run", side=name)
        except (ValueError, TypeError, ArithmeticError, KeyError, AttributeError,
                RecursionError, IndexError):
            flag("invalid_run", side=name)
        else:
            sides.append(item)
            digests.append(digest)
            rows = item.rows
            a = rows.allocation
            result["inputs"][name] = dict(n=len(rows.scores.ids), k=a.k,
                                          candidates=a.candidates,
                                          labeled=item.labels is not None,
                                          saved=folder is not None)
            if a.weights is None:
                flag("insufficient_candidates", side=name)
    if len(sides) != 2:
        return result, None

    first, second = sides
    a, b = first.rows.scores, second.rows.scores
    if len(a.ids) == len(b.ids):
        result["n"] = len(a.ids)
    if a.ids == b.ids:
        order = range(len(a.ids))
    else:
        pos = {key: j for j, key in enumerate(b.ids)}
        if len(pos) != len(a.ids) or not all(k in pos for k in a.ids):
            flag("id_mismatch")
            return result, None
        order = tuple(pos[k] for k in a.ids)
    if bool(a.groups) != bool(b.groups) or (
            a.groups and any(a.groups[i] != b.groups[j] for i, j in enumerate(order))):
        flag("group_mismatch")
    if (first.labels is None) != (second.labels is None):
        flag("label_availability_mismatch")
    elif first.labels is not None and first.labels.values != second.labels.values:
        flag("label_mismatch")
    else:
        result["evaluated"] = first.labels is not None

    changed = any(a.values[i] != b.values[j] for i, j in enumerate(order))
    try:
        fields = _comparison_fields(a.meta, b.meta, first.policy, second.policy,
                                    first.rows.allocation.k, second.rows.allocation.k,
                                    changed, allowed)
    except _Conflict as exc:
        result["changed_fields"] = exc.changes
        flag(exc.code, fields=exc.fields)
    else:
        result["changed_fields"] = sorted(fields)
    if result["issues"]:
        return result, None
    result["eligible"] = True
    return result, _Pair(first, second, order, tuple(digests))


def check_eligibility(left, right, *, allow_changes=()):
    """Check two evaluated runs or saved runs and return a JSON-safe decision.

    Pass the same explicit fields as for compare. Two unlabeled runs can be
    compared for decisions only. A successful check validates the supplied
    runs, without claiming that the original inputs have been replayed.
    No output files or observation-level results are created.
    """
    with _context():
        return _attempt(left, right, allow_changes)[0]
