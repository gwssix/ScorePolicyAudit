# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Compare two outcomes by ID, never by the physical order of their rows."""
import csv
from dataclasses import replace
from itertools import islice
from operator import lt
from .core import AuditError, Run
from ._contrast_input import snapshot
from .storage import details, stage, write_json, write_table
from .threshold import policy_dict, EXPERIMENT
from .validation import field_set, number, decimal, ordered_keys


# Only comparisons may declare a change of model. Threshold transfer keeps EXPERIMENT.
SUBSTITUTION = EXPERIMENT | {"model"}


def _validate_memory(run, *, join_left=False):
    """Check the row and label domains before reading contributions by ID."""
    rows = run.rows
    ids = rows.scores.ids
    n = len(ids)
    if not n or not all(ids):
        raise AuditError("invalid comparison keys")
    # For the right side of an in-memory comparison, one-to-one alignment
    # and full mapping equality with the validated left domain prove both.
    if not join_left:
        if run.labels is None:
            if len(set(ids)) != n:
                raise AuditError("invalid comparison keys")
        else:
            labels = run.labels.values
            if not ordered_keys(ids, labels) and (len(labels) != n or set(ids) != labels.keys()):
                raise AuditError("label ID set mismatch")
    weights = rows.allocation.weights
    if weights is None:
        raise AuditError("insufficient candidates")
    if (len(weights) != n or len(rows.decisions) != n or len(rows.scores.values) != n
            or len(rows.scores.groups) not in (0, n)):
        raise AuditError("invalid comparison lengths")


def _index(data,meta):
    result={}
    for row in data:
        key,group,score,pred,w,_,y,fn,fp=row
        if not key or key in result:
            raise AuditError("invalid comparison keys")
        if w is None or w=="":
            raise AuditError("insufficient candidates")
        result[key]=(group,number(score,meta) if isinstance(score,str) else score,int(pred),float(w),
                     None if y in (None,"") else int(y),
                     None if fn in (None,"") else float(fn),
                     None if fp in (None,"") else float(fp))
    if not result:
        raise AuditError("empty run")
    return result


def _open(run):
    if isinstance(run, Run):
        if run.path is None:
            _validate_memory(run)
            m=run.rows.scores.meta
            return (None,m,policy_dict(run.rows),run.rows.allocation.k,
                    _index(details(run),m),run.labels.digest if run.labels else None)
    # Rebuild the saved rows from their own scores before exposing any
    # contributions. Only replay can recheck the original input files.
    try:
        saved = snapshot(run)
    except OSError:
        raise OSError("comparison input could not be read") from None
    meta = saved.rows.scores.meta
    return (saved.run_id, meta, saved.policy, saved.rows.allocation.k,
            _index(details(saved), meta), saved.labels.digest if saved.labels else None)


def _align_memory(ids, right):
    """Build a comparison-only view. Preserve the manifest, hashes and original run."""
    rows = right.rows
    scores = rows.scores
    # Consuming each position once rejects duplicate keys on either side.
    positions = dict(zip(ids, range(len(ids))))
    if len(positions) != len(ids):
        raise AuditError("duplicate ID")
    try:
        order = tuple(map(positions.pop, scores.ids))
    except KeyError:
        raise AuditError("ID mismatch") from None
    del positions

    def permute(values):
        aligned = [None] * len(ids)
        for pos, value in zip(order, values, strict=True):
            aligned[pos] = value
        return tuple(aligned)

    aligned = replace(scores, ids=ids, values=permute(scores.values),
                      groups=permute(scores.groups) if scores.groups else ())
    allocation = replace(rows.allocation, weights=permute(rows.allocation.weights))
    return replace(right, rows=replace(rows, scores=aligned, allocation=allocation,
                                       decisions=permute(rows.decisions)))


def _memory_changes(left, right):
    """Only for already validated in-memory runs with identical ordered IDs."""
    a, b = left.rows, right.rows
    ids = a.scores.ids
    va, vb = a.scores.values, b.scores.values
    da, db = a.decisions, b.decisions
    wa, wb = a.allocation.weights, b.allocation.weights
    labels = left.labels.values if left.labels is not None else None
    indices = range(len(ids))
    if not all(map(lt, ids, islice(ids, 1, None))):
        indices = sorted(indices, key=ids.__getitem__)
    for j in indices:
        if va[j] == vb[j] and da[j] == db[j] and wa[j] == wb[j]:
            continue
        key = ids[j]
        y = labels[key] if labels is not None else None
        p, q = da[j], db[j]
        u, v = wa[j], wb[j]
        # Subtract the two original per-row contributions in their original order.
        fn = ((1-v) if y and not q else 0.0) - ((1-u) if y and not p else 0.0)
        fp = ((1-v) if not y and q else 0.0) - ((1-u) if not y and p else 0.0)
        yield key, va[j], vb[j], p, q, u, v, y, fn, fp


def _indexed_changes(a, b):
    for key in sorted(a):
        _,s0,p0,w0,y,f0,g0=a[key]
        _,s1,p1,w1,_,f1,g1=b[key]
        if s0!=s1 or p0!=p1 or w0!=w1:
            yield (key,s0,s1,p0,p1,w0,w1,y,
                   f1-f0 if y is not None else None,g1-g0 if y is not None else None)


class _Line:
    """Let the CSV formatter return the exact text for one row."""
    @staticmethod
    def write(text):
        return text


def _emit(changes, result, lines=False):
    """Collect ID summaries while streaming the optional CSV in sorted order."""
    # Only in-memory rows qualify. The runs own the actual objects throughout
    # the iteration, so identity distinguishes signed zeros and Decimal scales.
    if lines:
        render = csv.writer(_Line(), lineterminator="\n").writerow
        suffixes = {}
    for key,s0,s1,p0,p1,w0,w1,y,fn,fp in changes:
        event = ""
        if p0 != p1:
            result["changed_ids"].append(key)
            if y is not None:
                event = ("introduced_" if p1!=y else "resolved_") + ("fn" if y else "fp")
                result[event].append(key)
        if w0 != w1:
            result["weight_changed_ids"].append(key)
        if lines:
            if (type(key) is str and ',' not in key and '"' not in key and
                    '\r' not in key and '\n' not in key):
                tag = id(s0), id(s1), id(p0), id(p1), id(w0), id(w1), y
                suffix = suffixes.get(tag)
                if suffix is None:
                    suffix = render(("",s0,s1,p0,p1,int(p0!=p1),event,w0,w1,w1-w0,
                                     fn if y is not None else None,fp if y is not None else None))
                    if len(suffixes) < 8192:
                        suffixes[tag] = suffix
                yield key + suffix
                continue
        row = (key,s0,s1,p0,p1,int(p0!=p1),event,w0,w1,w1-w0,
               fn if y is not None else None,fp if y is not None else None)
        yield render(row) if lines else row


def _weight_lines(left, right, result):
    """Stream a sorted comparison with identical scores and decisions."""
    a, b = left.rows, right.rows
    ids = a.scores.ids
    lookup = left.labels.values
    y_values = lookup.values() if ordered_keys(ids, lookup) else map(lookup.__getitem__, ids)
    render = csv.writer(_Line(), lineterminator="\n").writerow
    cache = {}
    record = result["weight_changed_ids"].append
    for key,s,t,p,q,u,v,y in zip(ids, a.scores.values, b.scores.values, a.decisions,
                                  b.decisions, a.allocation.weights, b.allocation.weights,
                                  y_values, strict=True):
        if u == v:
            continue
        record(key)
        # Values are held by the tuples for the lifetime of this cache.
        tag = id(s), id(t), id(p), id(q), id(u), id(v), y
        text = cache.get(tag)
        if text is None:
            delta = (1-v) - (1-u)
            text = render(("",s,t,p,q,0,"",u,v,v-u,delta if y and not p else 0.0,
                           delta if not y and p else 0.0))
            if len(cache) < 8192:
                cache[tag] = text
        if type(key) is str and key.isalnum():
            yield key + text
        else:
            yield render((key,)).removesuffix("\n") + text


def _allowed_changes(allow_changes):
    """Reject mixed experiments before reading either input."""
    allowed = field_set(allow_changes)
    if not (allowed <= {"scores", *SUBSTITUTION} or allowed in ({"cutoff"}, {"rule"}, {"rate"})):
        raise AuditError("unsupported or mixed comparison")
    if allowed & SUBSTITUTION and "scores" not in allowed:
        raise AuditError("model substitution must be a score experiment")
    return allowed


class _Conflict(AuditError):
    """Programmatic details for preflight and the original error for compare."""

    def __init__(self, message, code, changes, fields=()):
        super().__init__(message)
        self.code = code
        self.changes = sorted(changes)
        self.fields = sorted(fields)


def _comparison_fields(ma, mb, pa, pb, ka, kb, score_changes, allowed):
    """One experiment contract for compare and the preflight check."""
    changes = {k for k in ma if k not in ("scores_sha256", "labels_sha256")
               and ma[k] != mb[k]}
    if score_changes:
        changes.add("scores")
    for key in ("cutoff", "rate"):
        if decimal(pa[key]) != decimal(pb[key]):
            changes.add(key)
    if pa["rule"] != pb["rule"]:
        changes.add("rule")
    forbidden = changes - allowed
    if forbidden:
        msg = "undeclared or protected fields: " + ",".join(sorted(forbidden))
        raise _Conflict(msg, "undeclared_or_protected", changes, forbidden)
    if ka != kb and "rate" not in allowed:
        raise _Conflict("quota mismatch", "quota_mismatch", changes)
    if not (set(pa["allow_transfer"]) ^ set(pb["allow_transfer"])) <= (changes & EXPERIMENT):
        raise _Conflict("transfer exceptions changed", "transfer_mismatch", changes)
    for key in ("target_sensitivity", "reason"):
        if pa[key] != pb[key] and "cutoff" not in allowed:
            raise _Conflict("selection differs: " + key, "selection_mismatch", changes, [key])
    for key in ("comparison", "ties", "rounding", "precision", "schema_version",
                "source_manifest_sha256", "source_labels_sha256"):
        if pa[key] != pb[key]:
            raise _Conflict("policy mismatch: " + key, "policy_mismatch", changes, [key])
    return changes


def compare(left, right, *, allow_changes=(), out=None) -> dict:
    """Compare aligned decisions, with explicit exceptions for changed fields.

    Use allow_changes=("scores", "model") for a model substitution. Each
    changed checkpoint, fold or seed must also be declared. Threshold transfer
    and rule comparisons keep their own restrictions.
    """
    allowed = _allowed_changes(allow_changes)
    cached_lines = False
    if isinstance(left, Run) and isinstance(right, Run) and left.path is right.path is None:
        _validate_memory(left)
        _validate_memory(right, join_left=True)
        x, y = left.rows, right.rows
        ids = x.scores.ids
        n = len(ids)
        if len(y.scores.ids) != n:
            raise AuditError("invalid comparison lengths")
        if ids != y.scores.ids:
            right = _align_memory(ids, right)
            y = right.rows
        evaluated = left.labels is not None
        if evaluated != (right.labels is not None) or (
                evaluated and left.labels.values != right.labels.values):
            raise AuditError("label mismatch")
        if x.scores.groups != y.scores.groups:
            raise AuditError("group mismatch")
        ida = idb = None
        ma,mb = x.scores.meta,y.scores.meta
        pa,pb = policy_dict(x),policy_dict(y)
        ka,kb = x.allocation.k,y.allocation.k
        ha,hb = (left.labels.digest,right.labels.digest) if evaluated else (None,None)
        score_changes = x.scores.values != y.scores.values
        if out is not None and n >= 4096 and not score_changes:
            held = (x.scores.values, y.scores.values, x.decisions, y.decisions,
                    x.allocation.weights, y.allocation.weights)
            cached_lines = (all(type(seq) is tuple for seq in held)
                            and len(set(map(id, x.scores.values[:4096]))) <= 2048)
        row_changes = _memory_changes(left,right)
    else:
        ida,ma,pa,ka,a,ha=_open(left)
        idb,mb,pb,kb,b,hb=_open(right)
        if a.keys()!=b.keys():
            raise AuditError("ID mismatch")
        if any(a[i][4]!=b[i][4] for i in a):
            raise AuditError("label mismatch")
        if any(a[i][0]!=b[i][0] for i in a):
            raise AuditError("group mismatch")
        score_changes = any(a[i][1]!=b[i][1] for i in a)
        n, evaluated = len(a), next(iter(a.values()))[4] is not None
        row_changes = _indexed_changes(a,b)
    changes = _comparison_fields(ma, mb, pa, pb, ka, kb, score_changes, allowed)
    result=dict(left=ida,right=idb,n=n,changed_fields=sorted(changes),
                allowed=sorted(allowed),changed_ids=[],weight_changed_ids=[],
                introduced_fn=[],resolved_fn=[],introduced_fp=[],resolved_fp=[],
                score_hash_equal=ma["scores_sha256"]==mb["scores_sha256"],
                label_hash_equal=ha==hb if ha is not None else None,
                evaluated=evaluated)
    if (cached_lines and evaluated and x.decisions == y.decisions
            and all(map(lt, ids, islice(ids, 1, None)))):
        table = _weight_lines(left, right, result)
    else:
        table = _emit(row_changes,result,cached_lines)
    if out is None:
        for _ in table:
            pass
        result["decision_change_rate"]=len(result["changed_ids"])/n
    else:
        with stage(out,"comparison") as (temp, final):
            write_table(temp/"changes.csv",
                        "observation_id score_a score_b decision_a decision_b decision_changed error_event weight_a weight_b delta_weight delta_fn delta_fp".split(),table,lines=cached_lines)
            result["decision_change_rate"]=len(result["changed_ids"])/n
            summary={k:len(v) if isinstance(v,list) and k not in ("allowed","changed_fields") else v
                     for k,v in result.items()}
            write_json(temp / "summary.json", summary)
        result["path"]=str(final)
    return result
