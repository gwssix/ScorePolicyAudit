# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Model substitutions use a fixed decision rule and exactly the same observations."""
import csv
import json
from dataclasses import replace
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import scorepolicyaudit as sr
from examples.fixtures import write, S1, S2, Y

FIELDS = ("scores", "model")
EVENTS = ("resolved_fn", "introduced_fn", "resolved_fp", "introduced_fp")
KEYS = ("01", "1", "C", "D")
PRE = (".49", ".5", ".5", ".49")
POST = (".5", ".49", ".49", ".5")
TRUTH = (1, 1, 0, 0)
ORDERS = tuple(permutations(range(4)))


class ModelRuns(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cut = sr.freeze(cutoff=".5", reason="fixed comparison")
        self.serial = 0

    def make(self, right=False, *, saved=False, policy=None, rule=None, **kw):
        self.serial += 1
        options = {"model": "beta" if right else "alpha", "values": S2 if right else S1}
        options.update(kw)
        folder = write(self.root / str(self.serial), **options)
        scores = sr.load_scores(folder)
        labels = None if options.get("labels", Y) is None else sr.load_labels(folder)
        rows = sr.apply(scores, policy or self.cut, withholding=rule)
        return sr.evaluate(rows, labels, out=self.root if saved else None)

    def four(self, right=False, **options):
        return self.make(right, ids=KEYS, values=POST if right else PRE,
                         labels=TRUTH, groups=("a", "a", "b", "b"), **options)

    def events(self, result, expected):
        for kind in EVENTS:
            self.assertEqual(result[kind], expected.get(kind, []))
        all_events = sorted(key for kind in EVENTS for key in result[kind])
        self.assertEqual(result["changed_ids"], all_events)
        self.assertEqual(result["decision_change_rate"], len(all_events) / result["n"])


class MemoryModels(ModelRuns):
    def test_all_order_pairs_and_directions(self):
        for four, answers in [
            (False, {"resolved_fn": ["A"], "introduced_fn": ["C"]}),
            (True, dict(zip(EVENTS, (["01"], ["1"], ["C"], ["D"])))),
        ]:
            make = self.four if four else self.make
            left = [make(order=o) for o in ORDERS]
            right = [make(True, order=o) for o in ORDERS]
            reverse = {kind: answers[EVENTS[i ^ 1]] for i, kind in enumerate(EVENTS)
                       if EVENTS[i ^ 1] in answers}
            for a in left:
                for b in right:
                    for x, y, expected in [(a, b, answers), (b, a, reverse)]:
                        result = sr.compare(x, y, allow_changes=FIELDS)
                        self.assertEqual(result["changed_fields"], ["model", "scores"])
                        self.events(result, expected)

    def test_identical_and_same_scores_other_model(self):
        a = self.make()
        self.events(sr.compare(a, a), {})
        other = self.make(True, values=S1)
        for allow in [(), ("scores",), ("model",)]:
            with self.assertRaises(sr.AuditError):
                sr.compare(a, other, allow_changes=allow)
        result = sr.compare(a, other, allow_changes=FIELDS)
        self.assertEqual(result["changed_fields"], ["model"])
        self.assertTrue(result["score_hash_equal"])
        self.events(result, {})

    def test_score_change_without_decision(self):
        b = self.make(True, values=(".11", ".88", ".99", ".44"))
        result = sr.compare(self.make(), b, allow_changes=FIELDS)
        self.assertEqual(result["changed_fields"], ["model", "scores"])
        self.events(result, {})

    def test_weight_only_effect_on_residuals(self):
        # Every decision stays fixed. A,B lose boundary weight, C,D gain it.
        left = self.make(rule=("Closest", ".25"))
        right = self.make(True, rule=("Closest", ".25"), values=(S1[3], S1[2], S1[1], S1[0]))
        result = sr.compare(left, right, allow_changes=FIELDS, out=self.root)
        self.events(result, {})
        self.assertEqual(result["weight_changed_ids"], ["A", "B", "C", "D"])
        with (Path(result["path"]) / "changes.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([float(r["delta_fn"]) for r in rows], [.5, 0, 0, 0])
        self.assertEqual([float(r["delta_fp"]) for r in rows], [0, .5, 0, 0])
        self.assertTrue(all(not r["error_event"] for r in rows))

    def test_explicit_checkpoint_fold_seed(self):
        a, b = self.make(), self.make(True, checkpoint="v2", fold="1", seed="17")
        fields = (*FIELDS, "checkpoint", "fold", "seed")
        for key in fields:
            with self.subTest(omitted=key), self.assertRaises(sr.AuditError):
                sr.compare(a, b, allow_changes=[x for x in fields if x != key])
        out = sr.compare(a, b, allow_changes=iter(fields))
        self.assertEqual(out["changed_fields"], sorted(fields))
        self.events(out, {"resolved_fn": ["A"], "introduced_fn": ["C"]})

    def test_unlabeled(self):
        out = sr.compare(self.make(labels=None), self.make(True, labels=None),
                         allow_changes=FIELDS)
        self.assertFalse(out["evaluated"])
        self.assertIsNone(out["label_hash_equal"])
        self.assertEqual(out["changed_ids"], ["A", "C"])
        self.assertTrue(all(out[k] == [] for k in EVENTS))


class SavedModels(ModelRuns):
    def test_saved_and_mixed_routes_match_memory(self):
        a, b = self.four(), self.four(True, order=(2, 0, 3, 1))
        c, d = self.four(saved=True), self.four(True, saved=True, order=(2, 0, 3, 1))
        reference = sr.compare(a, b, allow_changes=FIELDS)
        # The fixture permutes scores, but writes the labels in their original order.
        self.assertFalse(reference["score_hash_equal"])
        self.assertTrue(reference["label_hash_equal"])
        self.assertEqual(reference["weight_changed_ids"], [])
        self.events(reference, dict(zip(EVENTS, (["01"], ["1"], ["C"], ["D"]))))
        for left in (a, c, c.path, c.path / "record.json"):
            for right in (b, d, d.path, d.path / "record.json"):
                out = sr.compare(left, right, allow_changes=FIELDS, out=self.root)
                for name, value in reference.items():
                    if name not in ("left", "right"):
                        self.assertEqual(out[name], value)
                folder = Path(out["path"])
                summary = json.loads((folder / "summary.json").read_bytes())
                self.assertEqual(summary["changed_ids"], 4)
                self.assertEqual([summary[k] for k in EVENTS], [1] * 4)
                with (folder / "changes.csv").open(newline="") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(tuple(r["observation_id"] for r in rows), KEYS)
                self.assertEqual(tuple(r["error_event"] for r in rows), EVENTS)
                self.assertEqual([float(r["delta_fn"]) for r in rows], [-1, 1, 0, 0])
                self.assertEqual([float(r["delta_fp"]) for r in rows], [0, 0, -1, 1])

    def test_unlabeled_outputs_have_blank_error_columns(self):
        a, b = self.make(labels=None), self.make(True, saved=True, labels=None)
        for left, right in [(a, b.path), (b.path / "record.json", a)]:
            out = sr.compare(left, right, allow_changes=FIELDS, out=self.root)
            self.assertFalse(out["evaluated"])
            self.assertIsNone(out["label_hash_equal"])
            self.assertEqual(out["changed_ids"], ["A", "C"])
            with (Path(out["path"]) / "changes.csv").open(newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            for row in rows:
                self.assertEqual([row[k] for k in ("error_event", "delta_fn", "delta_fp")],
                                 ["", "", ""])

    def test_reject_extra_or_missing_label_id_before_lookup(self):
        a, b = self.make(), self.make(True, saved=True)
        missing = dict(a.labels.values)
        del missing["B"]
        for mapping in [missing, dict(a.labels.values, extra=1)]:
            broken = replace(a, labels=replace(a.labels, values=mapping))
            for left, right in [(broken, b.path), (b.path, broken)]:
                with self.assertRaisesRegex(sr.AuditError, "^label ID set mismatch$"):
                    sr.compare(left, right, allow_changes=FIELDS)

    def test_reject_wrong_lengths_in_mixed_run(self):
        a, b = self.make(), self.make(True, saved=True)
        short = replace(a, rows=replace(a.rows, decisions=a.rows.decisions[:-1]))
        with self.assertRaises(sr.AuditError):
            sr.compare(b.path, short, allow_changes=FIELDS)

    def test_score_only_changes_are_not_flips(self):
        a = self.make(saved=True)
        b = self.make(True, values=(".75", ".51", ".25", ".1"), saved=True)
        out = sr.compare(a.path, b.path, allow_changes=FIELDS, out=self.root)
        self.assertEqual(out["changed_ids"], ["A", "C"])
        with (Path(out["path"]) / "changes.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["decision_changed"] for r in rows], ["1", "0", "1", "0"])

    def test_tampered_saved_run_fails_on_both_sides(self):
        a, b = self.make(), self.make(True, saved=True)
        with (b.path / "rows.csv").open("ab") as file:
            file.write(b"\n")
        for left, right in [(a, b), (b.path, a)]:
            with self.assertRaises(sr.AuditError):
                sr.compare(left, right, allow_changes=FIELDS)

    def test_failed_write_preserves_prior_output(self):
        a, b = self.make(), self.make(True)
        dest = self.root / "changes"
        first = sr.compare(a, b, allow_changes=FIELDS, out=dest)
        folder = Path(first["path"])
        before = {f.name: f.read_bytes() for f in folder.iterdir()}
        with patch("scorepolicyaudit.comparison.write_table", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                sr.compare(a, b, allow_changes=FIELDS, out=dest)
        # The temporary root may use a short Windows name or a symlink on macOS.
        entries = list(dest.iterdir())
        self.assertEqual(len(entries), 1)
        self.assertFalse(entries[0].is_symlink())
        self.assertEqual(entries[0].name, folder.name)
        self.assertTrue(entries[0].samefile(folder))
        self.assertEqual(entries[0].resolve(strict=True), folder)
        self.assertEqual(before, {f.name: f.read_bytes() for f in folder.iterdir()})
        retry = sr.compare(a, b, allow_changes=FIELDS, out=dest)
        self.assertNotEqual(first["path"], retry["path"])

    def test_reordered_labels_have_distinct_bytes_but_identical_events(self):
        a = self.four()
        b = self.make(True, ids=KEYS[::-1], values=POST[::-1], labels=TRUTH[::-1],
                      groups=("b", "b", "a", "a"), saved=True)
        out = sr.compare(a, b.path / "record.json", allow_changes=FIELDS)
        self.assertFalse(out["label_hash_equal"])
        self.events(out, dict(zip(EVENTS, (["01"], ["1"], ["C"], ["D"]))))


class ModelGuards(ModelRuns):
    def reject(self, left, right, reason, fields=FIELDS):
        with self.assertRaisesRegex(sr.AuditError, reason):
            sr.compare(left, right, allow_changes=fields, out=self.root / "rejected")
        self.assertFalse((self.root / "rejected").exists())

    def test_declarations(self):
        a, b = self.make(), self.make(True)
        self.reject(a, b, "model", ("scores",))
        self.reject(a, b, "score experiment", ("model",))
        for field in ("rule", "rate", "cutoff", "scale", "transform", "task"):
            with self.subTest(field=field):
                self.reject(a, b, "unsupported or mixed", (*FIELDS, field))

    def test_fixed_policy(self):
        a = self.make()
        self.reject(a, self.make(True, policy=sr.freeze(cutoff=".7", reason="fixed comparison")),
                    "cutoff")
        self.reject(a, self.make(True, policy=sr.freeze(cutoff=".5", reason="different")),
                    "reason")
        a = self.make(rule=("Closest", ".25"))
        self.reject(a, self.make(True, rule=("Closest", ".5")), "rate")
        self.reject(a, self.make(True, rule=("Random", ".25")), "rule")
        b = self.make(True, rule=("Closest", ".25"))
        corrupt = replace(b.rows, allocation=replace(b.rows.allocation, k=2))
        self.reject(a, replace(b, rows=corrupt), "quota mismatch")
        self.reject(a, replace(b, rows=replace(b.rows, transfer_changes=("model",))),
                    "transfer exceptions")

    def test_protected_metadata(self):
        for field, value in [("scale", "real"), ("transform", "different"),
                             ("precision", "binary64"), ("task", "other"),
                             ("positive_definition", "different"), ("unit", "other"),
                             ("split", "external"), ("window", "next"), ("cohort", "other")]:
            for saved in (False, True):
                with self.subTest(field=field, saved=saved):
                    a = self.make(saved=saved)
                    b = self.make(True, saved=saved, **{field: value})
                    self.reject(a, b, field)

    def test_rows_truth_and_groups(self):
        for saved in (False, True):
            a = self.make(saved=saved)
            self.reject(a, self.make(True, saved=saved, ids=("A", "B", "C", "missing")), "ID")
            self.reject(a, self.make(True, saved=saved, labels=None), "label mismatch")
            self.reject(a, self.make(True, saved=saved, labels=(1, 0, 0, 0)), "label mismatch")
            self.reject(a, self.make(True, saved=saved, groups=("x", "y", "z", "t")),
                        "group mismatch")
        with self.assertRaises(sr.AuditError):
            self.make(True, ids=("A", "B", "C", "C"))

    def test_threshold_cannot_move_across_models(self):
        val = write(self.root / "validation", split="validation", model="alpha", cohort="dev")
        target = write(self.root / "target", model="beta")
        policy = sr.freeze(val, target_sensitivity=".9")
        for exception in ((), ("model",)):
            with self.subTest(exception=exception), self.assertRaises(sr.AuditError):
                sr.apply(sr.load_scores(target), policy, allow_transfer=exception)

    def test_distinct_validation_origins_remain_blocked(self):
        policies = [sr.freeze(write(self.root / name, model=name, cohort="dev",
                                    split="validation"), target_sensitivity=".9")
                    for name in ("alpha", "beta")]
        self.assertEqual(policies[0].cutoff, policies[1].cutoff)
        self.reject(self.make(policy=policies[0]), self.make(True, policy=policies[1]),
                    "policy mismatch: source_manifest_sha256")

    def test_candidate_shortage(self):
        rule = ("Highest-below", ".75")
        for saved in (False, True):
            self.reject(self.make(rule=rule, saved=saved),
                        self.make(True, rule=rule, saved=saved), "insufficient candidates")
