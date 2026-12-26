# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Exercise distribution metadata and package resources after installation."""
from importlib import metadata, resources
from inspect import signature
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import scorepolicyaudit as dpa
from examples.fixtures import write


class DistributionTests(TestCase):
    def test_entrypoints(self):
        for name in ("freeze", "apply", "evaluate", "replay", "compare"):
            with self.subTest(name=name):
                self.assertTrue(callable(getattr(dpa, name)))
        self.assertEqual(list(signature(dpa.apply).parameters),
                         ["target", "policy", "withholding", "allow_transfer"])

    def test_distribution(self):
        dist = metadata.distribution("scorepolicyaudit")
        self.assertEqual(dist.version, dpa.__version__)
        self.assertFalse(dist.requires)
        self.assertEqual(dist.metadata["Requires-Python"], ">=3.11")

    def test_schemas_and_manifest(self):
        schemas = resources.files(dpa).joinpath("schemas")
        spec = json.loads(schemas.joinpath("manifest.json").read_text(encoding="utf-8"))
        cols = json.loads(schemas.joinpath("tables.json").read_text(encoding="utf-8"))
        self.assertEqual(cols["scores.csv"]["required"], ["observation_id", "score"])
        self.assertEqual(cols["labels.csv"]["required"], ["observation_id", "y_true"])
        with TemporaryDirectory() as tmp:
            for labeled in (True, False):
                args = {} if labeled else {"labels": None}
                directory = write(Path(tmp) / str(labeled), **args)
                obj = json.loads((directory / "manifest.json").read_bytes())
                self.assertEqual(obj["schema_version"], cols["schema_version"])
                self.assertEqual(obj["schema_version"], spec["properties"]["schema_version"]["const"])
                self.assertEqual(set(obj), set(spec["required"]) | ({"labels_sha256"} if labeled else set()))
                self.assertTrue(set(obj) <= set(spec["properties"]))
