# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Selection sees validation labels only. Transfer has no target label argument."""
from decimal import Decimal
from fractions import Fraction
from math import ceil
from .core import SCHEMA, Allocation, AuditError, Policy, Rows, Scores
from .validation import aligned, decimal, field_set, load_scores, load_labels, number

MATCH = ("task", "unit", "window", "model", "checkpoint", "fold", "seed",
         "scale", "transform", "precision")
EXPERIMENT = {"checkpoint", "fold", "seed"}


def freeze(source=None, *, target_sensitivity=None, cutoff=None, reason="") -> Policy:
    """Choose the largest feasible validation cutoff or record a justified manual cutoff."""
    if cutoff is not None:
        if source is not None or target_sensitivity is not None or not isinstance(reason, str) or not reason.strip():
            raise AuditError("manual cutoff needs a reason and no source")
        return Policy(decimal(cutoff), reason.strip())
    if source is None or target_sensitivity is None:
        raise AuditError("specify a validation set and sensitivity")
    scores = load_scores(source)
    if scores.meta["split"] != "validation":
        raise AuditError("validation split required")
    goal = decimal(target_sensitivity)
    if not 0 <= goal <= 1:
        raise AuditError("sensitivity outside [0,1]")
    labels = load_labels(source)
    y = aligned(scores, labels)
    positives = sorted((s for s, t in zip(scores.values, y) if t), reverse=True)
    if not positives:
        raise AuditError("no source positives")
    needed = ceil(Fraction(goal) * len(positives))
    # The needed-th positive is feasible even when the cutoff includes ties.
    c = positives[needed-1] if needed else max(scores.values)
    return Policy(c, "largest observed cutoff meeting sensitivity", str(goal), scores, labels.digest)


def check_transfer(target, policy, allowed):
    if target.meta["split"] not in ("test", "external"):
        raise AuditError("evaluation split required")
    allowed = field_set(allowed)
    if not allowed <= EXPERIMENT:
        raise AuditError("invalid transfer exception")
    src = policy.source
    if src is None:
        if allowed:
            raise AuditError("manual policy has no transfer exception")
        return ()
    if src.meta["cohort"] == target.meta["cohort"]:
        if not set(src.ids).isdisjoint(target.ids) or not set(src.groups).isdisjoint(target.groups):
            raise AuditError("source/target overlap")
        if src.meta["positive_definition"] != target.meta["positive_definition"]:
            raise AuditError("within-cohort target definition changed")
    diff = {k for k in MATCH if src.meta[k] != target.meta[k]}
    if diff != allowed:
        raise AuditError("transfer mismatch: " + ",".join(sorted(diff ^ allowed)))
    return tuple(sorted(diff))


def apply(target: Scores, policy: Policy, *, withholding=None, allow_transfer=()) -> Rows:
    """Classify scores at or above the cutoff and optionally allocate a fixed budget."""
    changes = check_transfer(target, policy, allow_transfer)
    c = number(policy.cutoff, target.meta)
    decisions = tuple(int(x >= c) for x in target.values)
    if withholding is None:
        n = len(decisions)
        allocation = Allocation("None", "0", 0, (0.0,) * n, 0, 0, 0, n)
    else:
        from .withholding import allocate
        allocation = allocate(target.values, c, withholding)
    return Rows(target, policy, decisions, allocation, changes)


def policy_dict(rows: Rows) -> dict:
    policy, a = rows.policy, rows.allocation
    src = policy.source
    return dict(schema_version=SCHEMA, cutoff=str(policy.cutoff), comparison=">=",
                reason=policy.reason, target_sensitivity=policy.sensitivity,
                source_manifest=dict(src.meta) if src else None,
                source_manifest_sha256=src.manifest_hash if src else None,
                source_labels_sha256=policy.source_labels_hash,
                allow_transfer=list(rows.transfer_changes), rule=a.rule, rate=a.rate,
                rounding="floor(r*N+0.5)", ties="equal expectation within exact boundary",
                precision=rows.scores.meta["precision"])
