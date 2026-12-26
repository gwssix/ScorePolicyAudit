# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Exercise the packaged example using public calls and an independent answer."""
import hashlib
from importlib import metadata, resources
import json
from pathlib import Path
from unittest import TestCase

import scorepolicyaudit as sr


class InstalledExample(TestCase):
    def case(self, model):
        return resources.files(sr) / "samples" / model

    def test_sample_bytes_and_labels(self):
        for name in ("alpha", "beta"):
            folder = self.case(name)
            meta = json.loads((folder / "manifest.json").read_bytes())
            self.assertEqual((meta["task"], meta["model"]), ("synthetic", name))
            for field in ("scores", "labels"):
                digest = hashlib.sha256((folder / (field + ".csv")).read_bytes()).hexdigest()
                self.assertEqual(digest, meta[field + "_sha256"])
            self.assertEqual(dict(sr.load_labels(folder).values), dict(A=1, B=0, C=1, D=0))

    def test_installed_schemas(self):
        folder = resources.files(sr) / "schemas"
        self.assertEqual({item.name for item in folder.iterdir() if item.name.endswith(".json")},
                         {"audit-1.schema.json", "eligibility-1.schema.json", "tables.json", "manifest.json", "contrast.schema.json",
                          "contrast-2.schema.json", "contrast-3.schema.json", "record-1.schema.json", "record-2.schema.json", "record-3.schema.json"})

    def test_installed_license_and_version(self):
        info = metadata.distribution("scorepolicyaudit")
        self.assertEqual(info.metadata["License-Expression"], "MIT")
        self.assertEqual(info.version, "1.0.0")
        self.assertEqual(sr.__version__, info.version)
        self.assertFalse(info.requires)

    def test_example_bidirectional(self):
        policy = sr.freeze(cutoff=".5", reason="independent four-row test")

        def run(model):
            path = self.case(model)
            return sr.evaluate(sr.apply(sr.load_scores(path), policy), sr.load_labels(path))

        a, b = run("alpha"), run("beta")
        for first, second, resolved, new in ((a, b, "A", "C"), (b, a, "C", "A")):
            with self.assertRaises(sr.AuditError):
                sr.compare(first, second)
            change = sr.compare(first, second, allow_changes=["model", "scores"])
            self.assertEqual(change["changed_ids"], ["A", "C"])
            self.assertEqual(change["resolved_fn"], [resolved])
            self.assertEqual(change["introduced_fn"], [new])
            self.assertEqual(change["introduced_fp"], [])
            self.assertEqual(change["resolved_fp"], [])
            for result in (first, second):
                self.assertEqual(result.metrics["remaining_fn"].value, 1)
                self.assertEqual(result.metrics["remaining_fp"].value, 1)

    def test_installed_example_no_private_resources(self):
        root = Path(sr.__file__).resolve().parent / "samples"
        files = {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()}
        self.assertEqual(files, {f"{name}/{f}" for name in ("alpha", "beta")
                                 for f in ("manifest.json", "scores.csv", "labels.csv")})
