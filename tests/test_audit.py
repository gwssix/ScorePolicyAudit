# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Observable safety and error-flow properties of the public audit interface."""
from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from examples.fixtures import write, S2
import scorepolicyaudit as spa
from scorepolicyaudit.__main__ import main


class AuditTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.a = write(self.root / "left")
        self.b = write(self.root / "right", S2, model="second")
        self.allowed = ("model", "scores")

    def make(self, folder=None, rule=None, rate=".25", *, save=False,
             labeled=True, cutoff=".50", reason="synthetic", policy=None):
        folder = folder or self.a
        rows = spa.apply(spa.load_scores(folder),
                         policy or spa.freeze(cutoff=cutoff, reason=reason),
                         withholding=(rule, rate) if rule else None)
        return spa.evaluate(rows, spa.load_labels(folder) if labeled else None,
                            out=self.root / "runs" if save else None)

    def test_preflight_has_no_write_or_diff(self):
        a, b = self.make(save=True), self.make(self.b, save=True)
        before = set(self.root.rglob("*"))
        with patch("scorepolicyaudit.comparison._emit", side_effect=AssertionError):
            info = spa.check_eligibility(a.path, b, allow_changes=iter(self.allowed))
        self.assertTrue(info["eligible"])
        self.assertEqual(info["changed_fields"], ["model", "scores"])
        self.assertEqual(before, set(self.root.rglob("*")))

    def test_reject_wrong_experiment(self):
        a, b = self.make(), self.make(self.b)
        for allow in (("model",), ("scores", "rule"), ["typo"], "scores", None):
            info = spa.check_eligibility(a, b, allow_changes=allow)
            self.assertFalse(info["eligible"])
            self.assertEqual(info["issues"][0]["code"], "invalid_experiment")
        blocked = spa.audit_report(a, b)
        self.assertEqual(blocked["status"], "blocked")
        self.assertIsNone(blocked["movement"])
        self.assertEqual(blocked["eligibility"]["issues"][0]["fields"], ["model", "scores"])

    def test_protected_fields(self):
        left = self.make()
        for name, value in (("task", "other"), ("cohort", "different"), ("window", "other"),
                            ("unit", "exam"), ("transform", "other"), ("scale", "logit"),
                            ("positive_definition", "alternate"), ("split", "external"),
                            ("precision", "binary64")):
            right = self.make(write(self.root / name, **{name: value}))
            info = spa.check_eligibility(left, right, allow_changes=self.allowed)
            self.assertFalse(info["eligible"], name)
            self.assertIn(name, info["issues"][0]["fields"])

    def test_alignment_and_groups(self):
        left = self.make()
        for code, kw in (("id_mismatch", dict(ids=("A", "B", "C", "0009"))),
                         ("label_mismatch", dict(labels=(0, 0, 1, 0))),
                         ("group_mismatch", dict(groups=("1", "2", "2", "3")))):
            right = self.make(write(self.root / code, **kw))
            self.assertIn(code, [z["code"] for z in spa.check_eligibility(left, right)["issues"]])
        b = self.make(write(self.root / "reordered", order=(2, 0, 3, 1)))
        self.assertEqual(spa.audit_report(left, b)["movement"]["decision_changes"], 0)

    def test_fold_and_reason_changes(self):
        a = self.make()
        b = self.make(write(self.root / "fold", fold="10"))
        self.assertFalse(spa.check_eligibility(a, b, allow_changes=self.allowed)["eligible"])
        self.assertTrue(spa.check_eligibility(a, b, allow_changes=("fold", "scores"))["eligible"])
        bad = spa.check_eligibility(a, self.make(reason="other"))
        self.assertEqual(bad["issues"][0]["code"], "selection_mismatch")

    def test_threshold_and_rate_are_separate(self):
        a = self.make()
        b = self.make(cutoff=".25")
        r = spa.audit_report(a, b, allow_changes=["cutoff"])
        self.assertEqual(r["movement"]["threshold_errors"]["fn"]["net"], -1)
        self.assertIsNone(r["contrast"]["probability"])
        l, h = (self.make(rule="Closest", rate=x) for x in (".25", ".5"))
        self.assertTrue(spa.check_eligibility(l, h, allow_changes=["rate"])["eligible"])
        self.assertFalse(spa.check_eligibility(l, h, allow_changes=["rule"])["eligible"])

    def test_shortage_is_not_zero(self):
        a = self.make(rule="Random", rate="1")
        b = self.make(rule="Highest-below", rate="1")
        r = spa.audit_report(a, b, allow_changes=["rule"])
        self.assertEqual(r["status"], "blocked")
        self.assertEqual(r["eligibility"]["issues"][0]["code"], "insufficient_candidates")
        self.assertEqual(r["eligibility"]["inputs"]["right"]["candidates"], 2)
        self.assertIsNone(r["movement"])
        self.assertIsNone(r["contrast"]["bounds"])

    def test_complete_cancellation(self):
        r = spa.audit_report(self.make(), self.make(self.b), allow_changes=self.allowed)
        flow = r["movement"]["threshold_errors"]["total"]
        self.assertEqual(flow, dict(introduced=1, resolved=1, net=0, gross=2, offset_pairs=1))
        self.assertEqual(r["movement"]["expected_residual"]["fn"]["offset_mass"], 1)
        self.assertEqual(r["replay"]["status"], "not_checked")
        self.assertEqual(r["contrast"]["status"], "not_applicable")
        self.assertIn("1 introduced, 1 resolved", spa.format_report(r))

    def test_asymmetric_and_partial_mass(self):
        left = self.make(rule="Random")
        right = self.make(rule="Closest")
        for metric in ("remaining_fn", "remaining_fp"):
            for method in ("exact", "auto", "float64"):
                for order in ("shared_rank", "independent"):
                    kw = dict(metric=metric, probability_method=method, coupling=order)
                    r = spa.audit_report(left, right, allow_changes=["rule"], **kw)
                    c = spa.contrast_bounds(left, right, **kw)
                    self.assertEqual(r["contrast"]["probability"], c["probability"])
                    self.assertEqual(r["movement"]["threshold_errors"]["total"]["gross"], 0)
                    self.assertEqual(r["movement"]["expected_residual"][metric[-2:]]["net"], -.25)
                    self.assertEqual(r["right"]["metrics"][metric]["value"], .5)
                    self.assertIn("P(equal)", spa.format_report(r))

    def test_rule_change_residual_offsets_despite_same_expectation(self):
        folder = write(self.root / "allwrong", (".625", ".75", ".875", ".94"),
                       labels=(0, 0, 0, 0))
        l = self.make(folder, "Closest", ".5")
        h = self.make(folder, "Highest", ".5")
        r = spa.audit_report(l, h, allow_changes=["rule"])
        self.assertEqual(r["movement"]["threshold_errors"]["total"]["net"], 0)
        self.assertEqual(r["movement"]["expected_residual"]["fp"],
                         dict(increase=2, decrease=2, net=0, gross=4, offset_mass=2))
        for k in ("fn", "fp"):
            self.assertEqual(r["movement"]["expected_residual"][k]["net"],
                             h.metrics["remaining_" + k].value - l.metrics["remaining_" + k].value)

    def test_no_labels(self):
        l, r = self.make(labeled=False), self.make(self.b, labeled=False)
        p = spa.audit_report(l, r, allow_changes=self.allowed)
        self.assertEqual(p["status"], "ok")
        self.assertIsNone(p["left"]["metrics"])
        self.assertIsNone(p["movement"]["threshold_errors"])
        self.assertEqual(p["contrast"]["status"], "labels_absent")
        self.assertIn("No reference labels", spa.format_report(p))
        self.assertFalse(spa.check_eligibility(l, self.make())["eligible"])

    def test_zero_denominator(self):
        f = write(self.root / "negative", labels=(0, 0, 0, 0))
        r = spa.audit_report(self.make(f), self.make(f))
        m = r["right"]["metrics"]["mpr"]
        self.assertEqual(m["status"], "zero_denominator")
        self.assertIsNone(m["value"])
        json.dumps(r, allow_nan=False)

    def test_limit_retains_bounds(self):
        l, h = self.make(rule="Random"), self.make(rule="Closest")
        with patch("scorepolicyaudit._contrast_plan.Cost.select",
                   return_value=(None, "work_limit")), patch(
                "scorepolicyaudit._contrast_plan.Cost.limit", return_value="work_limit"):
            r = spa.audit_report(l, h, allow_changes=["rule"], probability_method="exact")
        self.assertEqual(r["status"], "review")
        self.assertEqual(r["contrast"]["status"], "probability_limit")
        self.assertIsNone(r["contrast"]["probability"])
        self.assertIsNotNone(r["contrast"]["bounds"])
        self.assertIn("work_limit", spa.format_report(r))

    def test_missing_or_corrupt(self):
        x = self.make(save=True)
        missing = self.root / "sensitive-filename"
        report = spa.audit_report(missing, x)
        self.assertEqual(report["eligibility"]["issues"][0]["code"], "unreadable_run")
        self.assertNotIn(str(missing), json.dumps(report))
        f = x.path / "metrics.csv"
        f.write_bytes(f.read_bytes() + b"\n")
        info = spa.check_eligibility(x, self.make())
        self.assertEqual(info["issues"][0]["code"], "invalid_run")
        self.assertFalse(info["eligible"])

    def test_memory_inconsistency_rejected(self):
        r = self.make()
        broken = replace(r, rows=replace(r.rows, decisions=(1, 1, 1, 1)))
        self.assertFalse(spa.check_eligibility(broken, r)["eligible"])
        self.assertFalse(spa.check_eligibility(replace(r, metrics={}), r)["eligible"])

    def test_aggregate_output_excludes_identifiers_paths_and_free_text(self):
        stem = "SyntheticPrivateToken"
        f = write(self.root / stem, ids=tuple(stem + str(j) for j in range(4)), model=stem)
        a = self.make(f, reason=stem, save=True)
        p = spa.audit_report(a, a.path, replay_inputs=(f, f))
        self.assertEqual(p["replay"]["status"], "passed")
        for text in json.dumps(p), spa.format_report(p):
            self.assertNotIn(stem, text)
            self.assertNotIn(str(self.root), text)
            self.assertNotIn(a.path.name, text)

    def test_failed_replay_distinct_from_blocked(self):
        a, b = self.make(save=True), self.make(self.b, save=True)
        options = dict(allow_changes=self.allowed)
        r = spa.audit_report(a, b, replay_inputs=[self.b, self.b], **options)
        self.assertEqual(r["replay"]["status"], "failed")
        self.assertEqual(r["replay"]["sides"]["left"]["stage"], "target")
        self.assertEqual(r["status"], "review")
        self.assertTrue(r["eligibility"]["eligible"])
        q = spa.audit_report(a, self.make(), replay_inputs=(self.a, self.a))
        self.assertEqual(q["replay"]["status"], "incomplete")
        self.assertEqual(q["replay"]["sides"]["right"]["status"], "not_saved")

    def test_selection_source_required(self):
        overlap = write(self.root / "overlap", split="validation")
        with self.assertRaisesRegex(spa.AuditError, "source/target overlap"):
            self.make(policy=spa.freeze(overlap, target_sensitivity=".9"))
        source = write(self.root / "validation", split="validation",
                       ids=("V1", "V2", "V3", "V4"))
        p = spa.freeze(source, target_sensitivity=".9")
        run = self.make(policy=p, save=True)
        r = spa.audit_report(run.path, run.path, replay_inputs=(self.a, self.a))
        self.assertEqual(r["replay"]["status"], "failed")
        r = spa.audit_report(run, run, replay_inputs=(self.a, self.a),
                             replay_sources=(source, source))
        self.assertEqual(r["replay"]["status"], "passed")

    def test_unchanged_input_validation(self):
        a = self.make()
        for kw in (dict(replay_inputs=("a",)), dict(replay_sources=(None, None)),
                   dict(probability_method="unknown"), dict(coupling="wrong"), dict(metric="bad")):
            with self.assertRaises(spa.AuditError):
                spa.audit_report(a, a, **kw)

    def test_module_user_journey(self):
        a = self.make(save=True).path
        b = self.make(self.b, save=True).path
        ab = [str(a), str(b / "record.json")]
        for args, expected in ((["demo", "--json"], 0), (["check", *ab], 2),
                               (["report", *ab, "--json"], 2),
                               (["check", *ab, "--allow", *self.allowed], 0),
                               (["report", *ab, "--allow", *self.allowed, "--json",
                                 "--inputs", str(self.b), str(self.b)], 3),
                               (["report", *ab, "--allow", *self.allowed, "--json",
                                 "--inputs", str(self.a), str(self.b)], 0)):
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(main(args), expected)
            json.loads(stream.getvalue())
