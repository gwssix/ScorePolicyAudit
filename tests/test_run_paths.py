# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Resolve user paths first and verify the saved ID against the actual folder."""
from contextlib import chdir
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import scorepolicyaudit as sr
from examples.fixtures import write


class RunPaths(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.target = write(self.root / "target")
        p = sr.freeze(cutoff="0.5", reason="synthetic path check")
        rows = sr.apply(sr.load_scores(self.target), p, withholding=("Closest", "0.25"))
        labels = sr.load_labels(self.target)
        self.memory = sr.evaluate(rows, labels)
        with chdir(self.root):
            self.run = sr.evaluate(rows, labels, out="result folder")
        self.saved = self.run.path
        self.assertTrue(self.saved.is_absolute())

    def test_three_operations_and_four_forms(self):
        paths = [".", "record.json", "../" + self.saved.name, str(self.saved)]
        before = {f.name: f.read_bytes() for f in self.saved.iterdir()}
        with chdir(self.saved):
            for value in paths:
                for ref in (value, Path(value)):
                    with self.subTest(path=value, kind=type(ref).__name__):
                        result = sr.replay(ref, inputs="../../target")
                        self.assertEqual(result["status"], "PASS")
                        self.assertEqual(Path(result["path"]).parent.parent, self.saved.parent)
                        self.assertEqual(result["reference_run"], self.saved.name)
                        for a, b in ((ref, self.memory), (self.run, ref), (ref, ref)):
                            self.assertEqual(sr.compare(a, b)["changed_ids"], [])
                            v = sr.contrast_bounds(a, b)
                            self.assertEqual(v["probability"]["eq"], "1")
                            self.assertEqual(v["left"]["run_id"], self.saved.name)
        self.assertEqual(before, {f.name: f.read_bytes() for f in self.saved.iterdir()})

    def test_record_identity_is_checked_even_after_normalization(self):
        record = self.saved / "record.json"
        source = json.loads(record.read_bytes())
        for key in ("run_id", "output"):
            record.write_text(json.dumps(source | {key: "../ignored"}), encoding="utf-8")
            with chdir(self.saved):
                summary = sr.replay(".", inputs=self.target)
                self.assertEqual(summary["steps"]["record"], "FAIL")
                with self.assertRaises(sr.AuditError):
                    sr.compare("record.json", self.memory)
                with self.assertRaises(sr.AuditError):
                    sr.contrast_bounds(self.memory, ".")
        self.assertFalse((self.saved.parent / "ignored").exists())

    def test_moved_to_wrong_directory_is_rejected(self):
        moved = self.saved.rename(self.saved.parent / "run-renamed")
        self.assertEqual(sr.replay(moved, inputs=self.target)["steps"]["record"], "FAIL")
        with self.assertRaises(sr.AuditError):
            sr.compare(moved, self.memory)
        with self.assertRaises(sr.AuditError):
            sr.contrast_bounds(moved / "record.json", self.memory)
