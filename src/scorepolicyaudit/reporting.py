# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Aggregate reports. The default output excludes row IDs, paths and descriptions."""
from collections import Counter
from fractions import Fraction
from tempfile import TemporaryDirectory

from .contrast import _options, _result
from .core import AuditError, VERSION
from .eligibility import _attempt, _context, _directory
from .metrics import evaluate
from .replay import replay


def _flow(added, removed):
    return dict(introduced=added, resolved=removed, net=added - removed,
                gross=added + removed, offset_pairs=min(added, removed))


def _summary(run):
    rows = run.rows
    alloc = rows.allocation
    policy = run.policy
    out = dict(cutoff=policy["cutoff"], rule=policy["rule"], rate=policy["rate"],
               n=len(rows.decisions), k=alloc.k, strict=alloc.strict,
               boundary_size=alloc.m, boundary_slots=alloc.d,
               coverage=1 - alloc.k / len(rows.decisions), metrics=None)
    if run.labels is not None:
        metrics = evaluate(rows, run.labels).metrics
        out["metrics"] = {k: dict(value=v.value, status=v.status, unit=v.unit)
                          for k, v in metrics.items()}
    return out


def _remaining(allocation, weight):
    if weight == 1:
        return 0
    if weight == 0:
        return 1
    return Fraction(allocation.m - allocation.d, allocation.m)


def _movement(pair):
    """Coalesce equal weights before exact subtraction, using bounded memory."""
    x, y = pair.left.rows, pair.right.rows
    a, b = x.allocation, y.allocation
    labels = pair.left.labels
    decisions = weights = 0
    added, resolved, states = Counter(), Counter(), Counter()
    for i, j in enumerate(pair.order):
        p, q = x.decisions[i], y.decisions[j]
        u, v = a.weights[i], b.weights[j]
        decisions += p != q
        weights += u != v
        if labels is None:
            continue
        truth = labels.values[x.scores.ids[i]]
        kind = "fn" if truth else "fp"
        if p != q:
            if p == truth:
                added[kind] += 1
            else:
                resolved[kind] += 1
        if p != truth or q != truth:
            states[kind, u if p != truth else 1, v if q != truth else 1] += 1

    result = dict(decision_changes=decisions, weight_changes=weights,
                  threshold_errors=None, expected_residual=None)
    if labels is None:
        return result
    result["threshold_errors"] = {k: _flow(added[k], resolved[k]) for k in ("fn", "fp")}
    result["threshold_errors"]["total"] = _flow(sum(added.values()), sum(resolved.values()))
    up, down = Counter(), Counter()
    for (kind, u, v), count in states.items():
        change = count * (_remaining(b, v) - _remaining(a, u))
        if change > 0:
            up[kind] += change
        else:
            down[kind] -= change
    movement = {}
    for k in ("fn", "fp"):
        movement[k] = dict(increase=float(up[k]), decrease=float(down[k]),
                           net=float(up[k] - down[k]), gross=float(up[k] + down[k]),
                           offset_mass=float(min(up[k], down[k])))
    result["expected_residual"] = movement
    return result


def _contrast(check, pair, metric, coupling, method):
    base = dict(metric=metric, coupling=coupling, requested_method=method,
                used_method=None, bounds=None, probability=None)
    if pair is None:
        return dict(base, status="not_applicable", reason="ineligible")
    if not check["evaluated"]:
        return dict(base, status="labels_absent", reason="labels_absent")
    if check["changed_fields"] != ["rule"]:
        return dict(base, status="not_applicable", reason="requires_rule_change_only")
    try:
        value = _result(pair.left, pair.right, metric, coupling, method)
    except AuditError as exc:
        if str(exc) != "protected policy fields differ":
            raise
        return dict(base, status="not_applicable", reason="different_policy_provenance")
    return {key: value[key] for key in (
        "status", "reason", "metric", "coupling", "requested_method", "used_method",
        "selection_reason", "method", "bounds", "probability", "limit_stage",
        "truncation_bound", "abs_error_target", "estimated_work", "estimated_states",
        "estimated_frontier")}


def _recheck(values, pair, inputs, sources):
    if inputs is None:
        if sources is not None:
            raise AuditError("replay_sources requires replay_inputs")
        return {"status": "not_checked", "sides": {}}
    if not isinstance(inputs, (tuple, list)) or len(inputs) != 2 or any(
            value is None for value in inputs):
        raise AuditError("provide both original input directories")
    if sources is None:
        sources = (None, None)
    if not isinstance(sources, (tuple, list)) or len(sources) != 2:
        raise AuditError("provide a pair of sources or None")
    if pair is None:
        return {"status": "not_checked", "sides": {}}
    sides = {}
    for index, name in enumerate(("left", "right")):
        folder = _directory(values[index])
        if folder is None:
            sides[name] = dict(status="not_saved", stage=None)
            continue
        try:
            with TemporaryDirectory() as tmp:
                r = replay(folder, inputs=inputs[index], source=sources[index], out=tmp)
                stage = next((k for k, s in r["steps"].items() if s == "FAIL"), None)
                if r.get("record_sha256") != pair.digests[index]:
                    sides[name] = dict(status="failed", stage="record")
                else:
                    sides[name] = dict(status="passed" if r["status"] == "PASS" else "failed",
                                       stage=stage)
        except (OSError, AuditError, TypeError):
            sides[name] = dict(status="failed", stage="input_or_output")
    states = {s["status"] for s in sides.values()}
    status = ("passed" if states == {"passed"} else
              "failed" if "failed" in states else "incomplete")
    return {"status": status, "sides": sides}


def audit_report(left, right, *, allow_changes=(), metric="remaining_fp",
                 coupling="shared_rank", probability_method="auto",
                 replay_inputs=None, replay_sources=None):
    """Summarize an explicit experiment in a JSON-serializable dictionary.

    Inputs are runs, saved run directories or record.json paths. Supply the
    two original input directories in replay_inputs for actual recalculation.
    For fitted thresholds, pass corresponding source directories (or None)
    in replay_sources. A passed preflight is not a passed replay.
    """
    _options(metric, coupling, probability_method)
    with _context():
        check, pair = _attempt(left, right, allow_changes)
        contrast = _contrast(check, pair, metric, coupling, probability_method)
        validation = _recheck((left, right), pair, replay_inputs, replay_sources)
        status = "blocked" if pair is None else "ok"
        if validation["status"] in ("incomplete", "failed") or contrast["status"] == "probability_limit":
            status = "review"
        return dict(schema="audit-1", package_name="scorepolicyaudit", package_version=VERSION,
                    direction="right_minus_left", status=status, eligibility=check,
                    left=_summary(pair.left) if pair else None,
                    right=_summary(pair.right) if pair else None,
                    movement=_movement(pair) if pair else None,
                    contrast=contrast, replay=validation)


def format_report(report):
    """Render the aggregate audit as plain text, without adding row identifiers."""
    e = report["eligibility"]
    lines = [f"ScorePolicyAudit {report['package_version']} | {report['status'].upper()}",
             "Direction: right minus left"]
    for reason in e["issues"]:
        fields = ", ".join(reason["fields"])
        lines.append(" | ".join(v for v in (reason["side"], reason["code"], fields) if v))
    if e["eligible"]:
        lines.append(f"Matched observations: {e['n']} | Changed fields: "
                     + (", ".join(e["changed_fields"]) or "none"))
        for name in ("left", "right"):
            s = report[name]
            rule = s["rule"] if s["rule"] != "None" else "no withholding"
            lines.append(f"{name.title()}: cutoff {s['cutoff']}, {rule}, "
                         f"withheld {s['k']} of {s['n']}, coverage {s['coverage']:.2%}")
            if s["metrics"]:
                fn = s["metrics"]["remaining_fn"]["value"]
                fp = s["metrics"]["remaining_fp"]["value"]
                lines.append(f"  Expected residual FN {fn:g} / FP {fp:g}")
        m = report["movement"]
        lines.append(f"Changed decisions: {m['decision_changes']} | "
                     f"Changed weights: {m['weight_changes']}")
        if m["threshold_errors"] is None:
            lines.append("No reference labels. Errors were not evaluated.")
        else:
            for name, f in m["threshold_errors"].items():
                lines.append(f"{name.upper()}: {f['introduced']} introduced, "
                             f"{f['resolved']} resolved, net {f['net']:+d}, "
                             f"offset pairs {f['offset_pairs']}")
            for name, f in m["expected_residual"].items():
                lines.append(f"Expected residual {name.upper()}: +{f['increase']:g}, "
                             f"-{f['decrease']:g}, net {f['net']:+g}")
    c = report["contrast"]
    lines.append("Contrast: " + " | ".join(v for v in
                 (c["metric"], c["coupling"], c["status"], c["used_method"], c["reason"]) if v))
    if c["bounds"]:
        b = c["bounds"]
        lines.append(f"Attainable range [{b['min']}, {b['max']}], expected {b['mean']}")
    if c["probability"]:
        p = c["probability"]
        lines.append(f"P(lower) {p['lt']} | P(equal) {p['eq']} | P(higher) {p['gt']}")
    lines.append("Input replay: " + report["replay"]["status"])
    for name, side in report["replay"]["sides"].items():
        lines.append(f"  {name}: {side['status']}" + (f" at {side['stage']}" if side["stage"] else ""))
    return "\n".join(lines)
