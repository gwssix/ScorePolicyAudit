# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Offline acceptance checks for an installed ScorePolicyAudit distribution.

Run with the installed interpreter and -I. All data are synthetic. The script
writes one JSON object to stdout and exits with status 1 on any failed check.
"""
import csv
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory


# At sensitivity 60%, at least two of three positive validation examples
# must pass. Their scores in descending order are 0.8, 0.5, 0.2.
SOURCE = (("V1", "0.80", 1), ("V2", "0.50", 1),
          ("V3", "0.20", 1), ("V4", "0.90", 0))
# In this order the four outcomes at c = 0.5 are FN, FP, TP, TN.
TARGET = (("0001", "0.40", 1), ("0002", "0.60", 0),
          ("0003", "0.50", 1), ("0004", "0.20", 0))


def verify(root, checks):
    import scorepolicyaudit as dpa

    def check(name, ok):
        if name in checks:
            raise ValueError("duplicate check name")
        checks[name] = "PASS" if ok else "FAIL"

    def rejected(name, action):
        try:
            action()
        except dpa.AuditError:
            check(name, True)
        else:
            check(name, False)

    def fixture(name, data, *, split="test", fold="0", labeled=True):
        directory = root / name
        directory.mkdir()
        scores = "observation_id,score\n" + "".join(
            f"{key},{score}\n" for key, score, _ in data)
        (directory / "scores.csv").write_bytes(scores.encode("ascii"))
        if labeled:
            # Labels deliberately arrive in a different order.
            labels = "observation_id,y_true\n" + "".join(
                f"{key},{y}\n" for key, _, y in reversed(data))
            (directory / "labels.csv").write_bytes(labels.encode("ascii"))
        meta = dict(task="synthetic", cohort="demo", unit="row",
                    positive_definition="event", window="static",
                    split=split, model="fixed", checkpoint="one", fold=fold,
                    seed="1", scale="probability", transform="identity",
                    precision="decimal")
        dpa.register(directory, meta, labeled=labeled)
        return directory

    source = fixture("validation", SOURCE, split="validation")
    policy = dpa.freeze(source, target_sensitivity="0.60")
    check("source_cutoff", policy.cutoff == Decimal("0.50"))
    blind = fixture("blind", TARGET, labeled=False)
    blind_rows = dpa.apply(dpa.load_scores(blind), policy)
    check("unlabeled_transfer", blind_rows.decisions == (0, 1, 1, 0)
          and not dpa.evaluate(blind_rows).metrics)
    rejected("validation_as_target", lambda: dpa.apply(dpa.load_scores(source), policy))
    overlap = fixture("overlap", SOURCE)
    rejected("shared_ids", lambda: dpa.apply(dpa.load_scores(overlap), policy))
    wrong_fold = fixture("fold", TARGET, fold="1")
    rejected("wrong_fold", lambda: dpa.apply(dpa.load_scores(wrong_fold), policy))

    target = fixture("target", TARGET)
    scores = dpa.load_scores(target)
    check("string_ids", scores.ids == ("0001", "0002", "0003", "0004"))
    rows = dpa.apply(scores, policy)
    check("equality_positive", rows.decisions == (0, 1, 1, 0))
    labels = dpa.load_labels(target)
    base = dpa.evaluate(rows, labels)
    check("label_alignment", all(base.metrics[k].value == 1
                                 for k in ("fn", "fp", "tp", "tn")))

    # At 37.5% the budget rounds from 1.5 to 2. Closest takes 0003 and
    # either 0001 or 0002. These two possibilities leave (FN,FP) of
    # (0,1) or (1,0). Random selects each of the six pairs equally often.
    # Each row lists weights, FN extrema and mean, FP extrema and mean, WPF.
    expected = {
        "Random": ((.5, .5, .5, .5), (0, .5, 1), (0, .5, 1), .5),
        "Closest": ((.5, .5, 1, 0), (0, .5, 1), (0, .5, 1), .75),
        "Highest": ((0, 1, 1, 0), (1, 1, 1), (0, 0, 0), .5),
        "Highest-below": ((1, 0, 0, 1), (0, 0, 0), (1, 1, 1), .5),
    }
    runs = {}
    for rule, (weights, fn, fp, wpf) in expected.items():
        allocated = dpa.apply(scores, policy, withholding=(rule, "0.375"))
        runs[rule] = run = dpa.evaluate(allocated, labels)
        check(rule + "_budget", allocated.allocation.k == 2
              and allocated.allocation.weights == weights)
        values = {k: metric.value for k, metric in run.metrics.items()}
        check(rule + "_bounds", (values["fn_min"], values["remaining_fn"],
                                  values["fn_max"]) == fn
              and (values["fp_min"], values["remaining_fp"], values["fp_max"]) == fp)
        check(rule + "_rates", values["coverage"] == .5 and values["wpf"] == wpf
              and values["mpr"] == fn[1] / 2 and values["fp_per_1000"] == fp[1] * 250)
    closest = runs["Closest"]
    edge = closest.rows.allocation
    check("partial_tie", (edge.strict, edge.d, edge.m) == (1, 1, 2))
    # Rounding 0.5 to 1 distinguishes the budget rule from rounding to even.
    half = dpa.apply(scores, policy, withholding=("Closest", "0.125"))
    check("half_up", half.allocation.k == 1 and half.allocation.weights == (0, 0, 1, 0))
    too_few = dpa.apply(scores, policy, withholding=("Highest-below", "0.75"))
    unavailable = dpa.evaluate(too_few, labels)
    check("insufficient", too_few.allocation.weights is None
          and (too_few.allocation.candidates, too_few.allocation.k) == (2, 3)
          and unavailable.metrics["remaining_fn"].value is None
          and unavailable.metrics["coverage"].status == "insufficient_candidates")
    rejected("incomparable", lambda: dpa.compare(unavailable, runs["Highest-below"],
                                                  allow_changes=("rate",)))
    rule_change = dpa.compare(runs["Random"], closest, allow_changes=("rule",))
    check("allocation_only", not rule_change["changed_ids"]
          and rule_change["weight_changed_ids"] == ["0003", "0004"])

    saved = dpa.evaluate(closest.rows, labels, out=root / "runs")
    check("saved_outputs", all((saved.path / name).is_file()
          for name in ("policy.json", "record.json", "rows.csv", "metrics.csv")))

    def replay_case(name, directory=target, failed_step=None):
        report = dpa.replay(saved.path, source=source, inputs=directory, out=root / "checks")
        steps = report["steps"]
        persisted = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        if failed_step is None:
            correct = report["status"] == "PASS" and steps["recalculation"] == "PASS"
        else:
            correct = (report["status"] == "FAIL" and steps[failed_step] == "FAIL"
                       and steps["recalculation"] == "NOT VERIFIED")
        check(name, correct and persisted["steps"] == steps
              and persisted["status"] == report["status"])

    replay_case("replay")
    original = (source / "scores.csv").read_bytes()
    (source / "scores.csv").write_bytes(original.replace(b"0.80", b"0.81"))
    replay_case("source_mutation", failed_step="source")
    (source / "scores.csv").write_bytes(original)
    reverse = fixture("reverse", TARGET[::-1])
    replay_case("reordered_bytes", reverse, "target")
    reordered = dpa.evaluate(dpa.apply(dpa.load_scores(reverse), policy,
                                        withholding=("Closest", "0.375")),
                             dpa.load_labels(reverse))
    for kind, left in (("memory", closest), ("saved", saved.path)):
        comparison = dpa.compare(left, reordered)
        check(kind + "_reordered", comparison["score_hash_equal"] is False
              and comparison["label_hash_equal"] is False
              and not comparison["changed_fields"] and not comparison["changed_ids"]
              and not comparison["weight_changed_ids"]
              and comparison["decision_change_rate"] == 0)

    def score_run(name, records):
        folder = fixture(name, records)
        return dpa.evaluate(dpa.apply(dpa.load_scores(folder), policy), dpa.load_labels(folder))

    relabeled = score_run("relabeled", (("0001", "0.40", 0), *TARGET[1:]))
    rejected("different_labels", lambda: dpa.compare(base, relabeled, allow_changes=("scores",)))
    # Exchanging the scores of two rows of the same class preserves every
    # unwithheld metric. The error moves from the first row to the second.
    for error, i, j in (("fn", 0, 2), ("fp", 1, 3)):
        data = list(TARGET)
        for a, b in ((i, j), (j, i)):
            data[a] = (TARGET[a][0], TARGET[b][1], TARGET[a][2])
        changed = score_run(error, data)
        rejected(error + "_undeclared", lambda: dpa.compare(base, changed))
        comparison = dpa.compare(base, changed, allow_changes=("scores",), out=root / "changes")
        first, second = TARGET[i][0], TARGET[j][0]
        check(error + "_offset", base.metrics == changed.metrics
              and comparison["decision_change_rate"] == .5
              and comparison["changed_ids"] == [first, second]
              and comparison["resolved_" + error] == [first]
              and comparison["introduced_" + error] == [second])
        with (Path(comparison["path"]) / "changes.csv").open(encoding="utf-8", newline="") as stream:
            deltas = [(r["observation_id"], float(r["delta_" + error])) for r in csv.DictReader(stream)]
        check(error + "_contributions", deltas == [(first, -1), (second, 1)])

    with (saved.path / "rows.csv").open("ab") as stream:
        stream.write(b"\n")
    replay_case("changed_output", failed_step="saved_results")
    rejected("changed_output_compare", lambda: dpa.compare(saved.path, closest))


def main():
    checks = {}
    errors = []
    try:
        with TemporaryDirectory(prefix="audit-check-") as tmp:
            verify(Path(tmp), checks)
    except Exception as exc:
        errors.append(type(exc).__name__)
    passed = sum(result == "PASS" for result in checks.values())
    ok = bool(checks) and not errors and passed == len(checks)
    print(json.dumps(dict(status="PASS" if ok else "FAIL", checks=checks, total=len(checks),
                          passed=passed, failed=len(checks) - passed, errors=errors),
                     sort_keys=True, separators=(",", ":")))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
