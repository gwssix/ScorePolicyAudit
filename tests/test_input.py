# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from examples.fixtures import write, META
from scorepolicyaudit import register, load_scores, load_labels, AuditError
from scorepolicyaudit.validation import aligned


class InputChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_keys(self):
        p = write(self.root, ids=("01", "1", "02", "2"), groups=("g","g","h","i"), order=(1,0,3,2))
        s = load_scores(p)
        self.assertEqual(s.ids, ("1","01","2","02"))
        self.assertEqual(s.groups, ("g","g","i","h"))
        self.assertEqual(aligned(s, load_labels(p)), (0,1,0,1))

    def test_reject(self):
        for i, kw in enumerate([dict(ids=("","B","C","D")),dict(ids=("A","A","C","D")),
                                dict(groups=("g"," ","h","i")),dict(ids=(),values=(),labels=())]
                               + [dict(values=(v,0,0,0)) for v in ("", "inf","-Inf","nan","bad","1.01")]):
            with self.subTest(i=i), self.assertRaises(AuditError):
                load_scores(write(self.root / str(i), **kw))

    def test_labels(self):
        for i, kw in enumerate([dict(labels=(0,1,1)),dict(labels=(1,2,0,0)),dict(labels=()),
                                dict(ids=("A","A","B","C"))]):
            p = write(self.root / str(i), **kw)
            with self.assertRaises(AuditError):
                labels = load_labels(p)
                aligned(load_scores(p), labels)

    def test_strict_schema(self):
        p = write(self.root)
        (p/"scores.csv").write_text("observation_id,score,y_true\nA,1,0\n")
        with self.assertRaises(AuditError):
            load_scores(p)
        with self.assertRaises(FileExistsError):
            register(p, META)
        (p/"manifest.json").unlink()
        register(p, META)
        with self.assertRaises(AuditError):
            load_scores(p)
        with self.assertRaises(AuditError):
            write(self.root/"bad", precision="guess")
