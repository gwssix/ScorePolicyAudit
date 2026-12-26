# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Rule-only contrasts on complete, compatible runs. See docs/Contrast.md."""
from dataclasses import asdict
from decimal import Context, Decimal, MAX_EMAX, MIN_EMIN, ROUND_HALF_EVEN, localcontext
from uuid import uuid4

from ._contrast_bounds import from_runs
from ._contrast_float import float_mass
from ._contrast_input import align, snapshot
from ._contrast_plan import estimate
from ._contrast_probability import ProbabilityLimit, sign_mass
from .core import VERSION, AuditError
from .storage import stage
from .validation import decimal, decode, encode


def _decimal34(value):
    """Round an exact rational once, independently of the caller's decimal context."""
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN, Emin=MIN_EMIN, Emax=MAX_EMAX)):
        d = Decimal(value.numerator) / Decimal(value.denominator)
    if not d.is_finite() or (value and not d):
        raise ArithmeticError("invalid contrast precision")
    if d == 1:
        return "1"
    return str(d) if d else "0"


def _float17(value):
    # A scaled Decimal may be far below the smallest binary64 subnormal.
    d = Decimal(str(value))
    if not d.is_finite() or not 0 <= d <= 1 or len(d.as_tuple().digits) > 17:
        raise ProbabilityLimit("numerical_limit")
    return "1" if d == 1 else str(d) if d else "0"


def _signs(mass, mean, used="exact"):
    lt, eq, gt = map(_decimal34 if used == "exact" else _float17, mass)
    # Compute direction from the exact expectation, never from its printed value.
    reversal = lt if mean > 0 else gt if mean < 0 else None
    error = abs(Decimal(lt) + Decimal(eq) + Decimal(gt) - 1)
    if used == "float64" and error > Decimal("1e-12"):
        raise ProbabilityLimit("numerical_limit")
    if used == "exact" and error > Decimal("2e-33"):
        raise ArithmeticError("rounded sign probabilities do not sum to one")
    return dict(lt=lt, eq=eq, gt=gt, reversal=reversal)


def _calculate(result, pair, limits):
    method = result["method"]
    cost = estimate(pair, method, limits=limits, n=result["n"])
    request = result["requested_method"]
    budget_type = cost.budget_for(request, result["n"])
    used, reason = cost.select(request, budget_type=budget_type)
    result.update(estimated_work=cost.work, estimated_states=cost.states,
                  estimated_frontier=cost.frontier, used_method=used, selection_reason=reason)
    if used is None:
        return dict(result, status="probability_limit", reason=cost.limit(budget_type),
                    limit_stage="preflight")
    try:
        if used == "float64":
            try:
                mass, bound = float_mass(pair, limits, method)
                signs = _signs(mass, limits.mean, used)
            except ProbabilityLimit as limit:
                if request != "auto" or str(limit) != "numerical_limit" or cost.limit():
                    raise
                used = "exact"
                result.update(used_method=used, selection_reason="exact_recovery")
        if used == "exact":
            mass = sign_mass(pair, limits, method, cost=cost, budget_type=budget_type)
            signs = _signs(mass, limits.mean)
            bound = "0"
    except ProbabilityLimit as limit:
        return dict(result, status="probability_limit", reason=str(limit), limit_stage="runtime")
    return dict(result, status="ok", reason="complete" if limits.mean else "expected_tie",
                probability=signs, truncation_bound=bound)


def _side(run):
    a = run.rows.allocation
    return dict(rule=a.rule, run_id=run.run_id, candidates=a.candidates,
                available=a.weights is not None, boundary=None)


def _result(left, right, metric, coupling, requested):
    order = align(left, right)
    p = left.policy
    cutoff, rate = decimal(p["cutoff"]), decimal(p["rate"])
    result = dict(schema="contrast-3", package_name="scorepolicyaudit",
                  package_version=VERSION, metric=metric,
                  direction="right_minus_left", coupling=coupling, unit="count",
                  assumptions=("fixed_rows_uniform_shared_rank_per_metric"
                               if coupling == "shared_rank"
                               else "fixed_rows_uniform_independent_ranks_per_metric"),
                  requested_method=requested, used_method=None, selection_reason="not_applicable",
                  estimated_work=None, estimated_states=None, estimated_frontier=None,
                  abs_error_target="1e-12", truncation_bound=None, limit_stage=None,
                  n=len(order), k=left.rows.allocation.k,
                  rate=format(rate.normalize(), "f") if rate else "0",
                  cutoff=str(cutoff.normalize()) if cutoff else "0",
                  precision=p["precision"], left=_side(left), right=_side(right),
                  method="none", intersection=None, bounds=None, probability=None)
    if not (result["left"]["available"] and result["right"]["available"]):
        return dict(result, status="insufficient_candidates", reason="insufficient_candidates")
    if left.labels is None:
        return dict(result, status="labels_absent", reason="labels_absent")

    pair = from_runs(left, right, order, metric)
    result["left"]["boundary"] = asdict(pair.left)
    result["right"]["boundary"] = asdict(pair.right)
    result["intersection"] = dict(m=pair.common, t=pair.errors)
    limits = pair.limits(coupling)
    result["bounds"] = dict(
        outer_min=limits.outer_min, outer_max=limits.outer_max,
        min=limits.minimum, max=limits.maximum, mean=_decimal34(limits.mean),
        outer_min_attained=limits.minimum == limits.outer_min,
        outer_max_attained=limits.maximum == limits.outer_max,
        both_signs=limits.minimum < 0 < limits.maximum,
    )
    result["method"] = pair.method(limits, coupling)
    return _calculate(result, pair, limits)


def _options(metric, coupling, probability_method):
    if metric not in ("remaining_fp", "remaining_fn"):
        raise AuditError("unsupported contrast metric")
    if coupling not in ("shared_rank", "independent"):
        raise AuditError("unsupported rank coupling")
    if probability_method not in ("auto", "exact", "float64"):
        raise AuditError("unsupported probability method")


def contrast_bounds(left, right, *, metric="remaining_fp", coupling="shared_rank",
                    probability_method="auto", out=None) -> dict:
    """Bound the change in one residual error count, right minus left.

    Each argument is a Run, a saved run directory, or a path to record.json.
    Only the rule can differ. Select remaining_fp or remaining_fn. Uniform
    row ranks may be shared (shared_rank) or drawn separately (independent).
    Use auto for preflight selection or request exact or float64 explicitly.
    Explicit exact can use a larger work and cumulative state budget through
    one million rows. Large integer calculations may take considerable time.
    Inspect status and reason before reading bounds or probability.
    With out, read <out>/<contrast_id>/contrast.json for the same result.
    """
    _options(metric, coupling, probability_method)
    # Isolate ranking, normalization and rounding from ambient decimal settings.
    with localcontext(Context(prec=4096, rounding=ROUND_HALF_EVEN, Emin=MIN_EMIN, Emax=MAX_EMAX)):
        try:
            first = snapshot(left)
            second = snapshot(right, checked=first.rows.scores)
            result = _result(first, second, metric, coupling, probability_method)
        except OSError:
            raise OSError("contrast input could not be read") from None
    if out is None:
        return dict(result, contrast_id="contrast-" + uuid4().hex)
    try:
        with stage(out, "contrast") as (temp, final):
            result["contrast_id"] = final.name
            file = temp / "contrast.json"
            payload = encode(result)
            file.write_bytes(payload)
            saved = file.read_bytes()
            if saved != payload or decode(saved) != result:
                raise OSError("contrast write verification failed")
    except OSError:
        raise OSError("contrast output could not be saved") from None
    except (ValueError, TypeError):
        raise AuditError("invalid contrast output") from None
    return result
