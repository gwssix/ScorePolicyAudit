# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Synthetic regression tests for iterable exceptions and typed run inventories."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import scorepolicyaudit as dpa
from examples.fixtures import write


class ContractChecks(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.target = write(self.base / "target")
        self.scores = dpa.load_scores(self.target)
        self.policy = dpa.freeze(cutoff=".5", reason="fixed")
        self.rows = dpa.apply(self.scores, self.policy, withholding=("Closest", ".25"))

    def test_transfer_iterator(self):
        src = write(self.base / "v", cohort="source", split="validation", fold="other")
        policy = dpa.freeze(src, target_sensitivity="0.5")
        result = dpa.apply(self.scores, policy, allow_transfer=iter(["fold"]))
        self.assertEqual(result.transfer_changes, ("fold",))

    def test_unnecessary_transfer_iterator(self):
        src = write(self.base / "v", cohort="source", split="validation")
        policy = dpa.freeze(src, target_sensitivity="0.5")
        with self.assertRaises(dpa.AuditError):
            dpa.apply(self.scores, policy, allow_transfer=iter(["fold"]))

    def test_malformed_permissions(self):
        for bad in (None, "", [[]], [1]):
            with self.subTest(value=bad), self.assertRaises(dpa.AuditError):
                dpa.apply(self.scores, self.policy, allow_transfer=bad)
            with self.subTest(value=bad), self.assertRaises(dpa.AuditError):
                dpa.compare(None, None, allow_changes=bad)

    def reject(self, change):
        run = dpa.evaluate(self.rows, dpa.load_labels(self.target), out=self.base)
        f = run.path / "record.json"
        data = json.loads(f.read_bytes())
        change(data)
        f.write_text(json.dumps(data), encoding="utf-8")
        result = dpa.replay(f, inputs=self.target)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["steps"]["record"], "FAIL")
        self.assertEqual(result["steps"]["recalculation"], "NOT VERIFIED")
        with self.assertRaises(dpa.AuditError):
            dpa.compare(run.path, run.path)

    def test_bool_not_integer(self):
        self.reject(lambda r: r["allocation"].update(k=True))

    def test_integer_not_bool(self):
        self.reject(lambda r: r["allocation"].update(available=1))

    def test_results_must_be_map(self):
        self.reject(lambda r: r.update(results=list(r["results"])))

    def test_missing_digest(self):
        # A score-only registration can legitimately receive labels later.
        # Only comparison with the original input distinguishes these two cases.
        run = dpa.evaluate(self.rows, dpa.load_labels(self.target), out=self.base)
        f = run.path / "record.json"
        record = json.loads(f.read_bytes())
        record["manifest"].pop("labels_sha256")
        f.write_text(json.dumps(record), encoding="utf-8")
        check = dpa.replay(f, inputs=self.target)
        self.assertEqual(check["status"], "FAIL")
        self.assertEqual(check["steps"]["target"], "FAIL")
        self.assertEqual(check["steps"]["recalculation"], "NOT VERIFIED")

    def test_later_labels(self):
        target = write(self.base / "late", labels=None)
        rows = dpa.apply(dpa.load_scores(target), self.policy)
        (target / "labels.csv").write_bytes((self.target / "labels.csv").read_bytes())
        run = dpa.evaluate(rows, dpa.load_labels(target), out=self.base)
        self.assertEqual(dpa.replay(run.path, inputs=target)["status"], "PASS")
        self.assertEqual(dpa.compare(run, run)["changed_ids"], [])

    def test_missing_reference(self):
        self.reject(lambda r: r.pop("reference_run"))

    def test_labels_optional_and_not_read(self):
        with patch("pathlib.Path.read_bytes", side_effect=AssertionError("IO")):
            rows = dpa.apply(self.scores, self.policy)
            self.assertFalse(dpa.evaluate(rows).metrics)
        out = dpa.evaluate(rows, out=self.base)
        self.assertFalse((out.path / "metrics.csv").exists())
        self.assertEqual(dpa.replay(out.path, inputs=self.target)["status"], "PASS")

    def test_implicit_manifest_edit(self):
        # Even when evaluation omits labels, preserve the registered manifest in full.
        run = dpa.evaluate(self.rows, out=self.base)
        f = run.path / "record.json"
        record = json.loads(f.read_bytes())
        record["manifest"].pop("labels_sha256")
        f.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(dpa.replay(f, inputs=self.target)["status"], "FAIL")
