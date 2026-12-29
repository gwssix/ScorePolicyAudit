"""Persistence extension for the checked pandas reference on the fixed fixtures."""
import json


def save(faults, inputs, allow, path):
    issue, record, baseline = faults.pandas_initial(inputs, allow, True)
    if issue != "ok":
        raise ValueError(issue)
    total, decisions = record
    state = dict(total=total, decisions=decisions, baseline=baseline, allow=allow,
                 spec=[(m, c) for _, m, c in inputs])
    path.write_text(json.dumps(state, allow_nan=False), encoding="utf-8")


def receive(faults, inputs, allow, path):
    state = json.loads(path.read_text(encoding="utf-8"))
    if state["allow"] != list(allow) or state["spec"] != [[m, c] for _, m, c in inputs]:
        raise ValueError("changed run specification")
    total = tuple(state["total"])
    decisions = [tuple(row) for row in state["decisions"]]
    hashes = tuple(tuple(row) for row in state["baseline"])
    sides = []
    for i, (folder, _, cut) in enumerate(inputs):
        if not folder.is_dir():
            sides.append("missing")
        elif hashes[i] != faults.hashes(folder):
            sides.append("failed")
        else:
            data = faults.side(folder, cut, True)
            actual = sorted(zip(data.observation_id, data.decision, data.y_true))
            expected = sorted((r[0], r[1+i], r[3]) for r in decisions)
            sides.append("passed" if actual == expected else "failed")
    if "failed" in sides:
        status = "failed"
    elif "missing" in sides:
        status = "not_checked" if sides.count("missing") == 2 else "partial"
    else:
        stage = ("ok", (total, decisions), hashes)
        _, status, _ = faults.pandas_finish(inputs, allow, stage, True)
    return list(total), status, sides
