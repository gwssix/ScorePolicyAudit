"""Additional local reader for re-pairing and a new threshold question.
It is not a new product API. It operates on evaluated archives with no withholding.
"""
import json
from files14 import parse,sha
from transport import decode


def snapshots(documents, reference):
    result = {}
    labels = None
    baseline = None
    for model, bundle in documents.items():
        x = json.loads(decode(bundle['pair.json']))
        rows = x['decisions']
        current = {k: y for k, a, b, y in rows}
        first = {k: a for k, a, b, y in rows}
        if len(current) != len(rows):
            raise ValueError('repeated key')
        if labels is None:
            labels, baseline = current, (x['spec'][0], x['baseline'][0])
            result[reference] = first
        if current != labels or baseline != (x['spec'][0], x['baseline'][0]) or first != result[reference]:
            raise ValueError('inconsistent shared model')
        result[model] = {k: b for k, a, b, y in rows}
    return result, labels


def combine(decisions, labels, left, right, event_reader):
    if set(decisions[left]) != set(labels) or set(decisions[right]) != set(labels):
        raise ValueError('unaligned keys')
    rows = [(k, decisions[left][k], decisions[right][k], y) for k, y in labels.items()]
    return event_reader(rows)


def add_scores(extra, expected, decisions):
    result = {}
    for m, block in extra.items():
        raw = decode(block)
        if sha(raw) != expected[m]:
            raise ValueError('different input file')
        values = parse(raw)
        result[m] = {r['observation_id']: float(r['score']) for r in values}
        if len(result[m]) != len(values) or set(result[m]) != set(decisions[m]):
            raise ValueError('unaligned scores')
    return result


def apply_later(scores, cut):
    return {key: val >= float(cut) for key, val in scores.items()}
