# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scorepolicyaudit import AuditError, freeze, apply, load_scores
from scorepolicyaudit.threshold import policy_dict
from scorepolicyaudit.validation import encode
from examples.fixtures import write, IDS


class Threshold(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.s = write(self.d/"src", split="validation", cohort="source")

    def test_select(self):
        p = freeze(self.s,target_sensitivity=".90")
        self.assertEqual(str(p.cutoff),"0.375")
        self.assertEqual(str(freeze(self.s,target_sensitivity=".5").cutoff),"0.875")
        r = apply(load_scores(write(self.d/"test",labels=None)),p)
        self.assertEqual(r.decisions,(1,1,1,0))
        self.assertEqual(r.allocation.weights,(0,)*4)
        (self.d/"policy.json").write_bytes(encode(policy_dict(r)))
        self.assertEqual(json.loads((self.d/"policy.json").read_bytes())["comparison"],">=")

    def test_manual(self):
        with self.assertRaises(AuditError):
            freeze(cutoff=0.5)
        p=freeze(cutoff="0.625",reason="predefined")
        d=write(self.d/"a")
        (d/"labels.csv").unlink()
        self.assertEqual(apply(load_scores(d),p).decisions,(0,1,1,0))
        with self.assertRaises(TypeError):
            apply(load_scores(d),p,labels={})

    def test_guard(self):
        p=freeze(self.s,target_sensitivity=0.9)
        for key in ("model","fold","seed","checkpoint","scale","transform"):
            d=write(self.d/key, **{key:"real" if key=="scale" else "other"})
            with self.assertRaises(AuditError):
                apply(load_scores(d),p)
        d=write(self.d/"same",cohort="source")
        with self.assertRaises(AuditError):
            apply(load_scores(d),p)
        with self.assertRaises(AuditError):
            freeze(d,target_sensitivity=1)
        zero=write(self.d/"zero",split="validation", labels=(0,)*4)
        with self.assertRaises(AuditError):
            freeze(zero,target_sensitivity=0.9)
        source=write(self.d/"g1",split="validation",groups=IDS)
        target=write(self.d/"g2",ids=("1","2","3","4"),groups=IDS)
        with self.assertRaises(AuditError):
            apply(load_scores(target),freeze(source,target_sensitivity=1))

    def test_zero_goal_and_tied_cutoff(self):
        source=write(self.d/"ties",values=("0.4","0.9","0.4","0.1"),split="validation")
        self.assertEqual(str(freeze(source,target_sensitivity=0).cutoff),"0.9")
        self.assertEqual(str(freeze(source,target_sensitivity=1).cutoff),"0.4")
