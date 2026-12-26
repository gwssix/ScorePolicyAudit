# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import json
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from pathlib import Path
from examples.fixtures import write
from scorepolicyaudit import apply, evaluate, freeze, load_labels, load_scores, replay

class Reproduction(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.d=write(self.root/"target")
        self.source=write(self.root/"validation",cohort="val",split="validation")
        self.r=apply(load_scores(self.d),freeze(self.source,target_sensitivity=".9"),
                     withholding=("Closest","0.25"))
        self.y=load_labels(self.d)
        self.run=evaluate(self.r,self.y,out=self.root)

    def test_round_trip(self):
        path=self.run.path
        r=replay(path/"record.json",inputs=self.d,source=self.source)
        self.assertEqual(r["status"],"PASS",r)
        self.assertTrue(Path(r["path"]).is_file())
        self.assertNotIn("record.json",json.loads((path/"record.json").read_bytes())["results"])
        for folder,name,stage in [(self.d,"scores.csv","target"),(self.d,"labels.csv","target"),
                                  (self.source,"scores.csv","source"),(self.source,"labels.csv","source"),
                                  (path,"policy.json","policy"),(path,"metrics.csv","saved_results"),
                                  (path,"rows.csv","saved_results")]:
            f=folder/name
            original=f.read_bytes()
            f.write_bytes(original+b" ")
            check=replay(path,inputs=self.d,source=self.source)
            self.assertEqual(check["steps"][stage],"FAIL",check)
            f.write_bytes(original)

    def test_unlabeled(self):
        d=write(self.root/"no-labels",labels=None)
        r=apply(load_scores(d),freeze(cutoff=".50",reason="protocol"))
        run=evaluate(r,out=self.root)
        self.assertEqual(replay(run.path,inputs=d)["status"],"PASS")

    def test_version(self):
        f=self.run.path/"record.json"
        original=json.loads(f.read_bytes())
        for key in ("schema_version","package_version"):
            f.write_text(json.dumps(original | {key:"unavailable"}))
            self.assertEqual(replay(f,inputs=self.d,source=self.source)["reason"],key)

    def test_atomic(self):
        before=(self.run.path/"record.json").read_bytes()
        with patch("scorepolicyaudit.storage.write_table",side_effect=OSError("synthetic")):
            with self.assertRaises(OSError):
                evaluate(self.r,self.y,out=self.root)
        self.assertFalse(list(self.root.glob(".run-*")))
        with ThreadPoolExecutor(4) as pool:
            paths=set(pool.map(lambda _:evaluate(self.r,self.y,out=self.root).path,range(8)))
        self.assertEqual(len(paths),8)
        self.assertTrue(all((p/"record.json").is_file() for p in paths))
        self.assertEqual((self.run.path/"record.json").read_bytes(),before)
