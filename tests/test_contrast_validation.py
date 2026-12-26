# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Negative controls for in-memory, saved and mixed contrasts."""
from contextlib import chdir
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import csv
import hashlib
import json

import scorepolicyaudit as audit
from examples.fixtures import write


class ContrastValidation(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "contrasts"
        self.seq = 0
        self.left = self.make()

    def make(self, *, rule="Closest", rate=".25", cutoff=".50", reason="test", save=False,
             policy=None, transfer=(), **kwargs):
        self.seq += 1
        folder = write(self.root / str(self.seq), **kwargs)
        rows = audit.apply(audit.load_scores(folder), policy or audit.freeze(cutoff=cutoff, reason=reason),
                           withholding=(rule,rate), allow_transfer=transfer)
        labels = audit.load_labels(folder) if kwargs.get("labels", True) is not None else None
        return audit.evaluate(rows, labels, out=self.root if save else None)

    def reject(self, right, left=None):
        if left is None:
            left = self.left
        for a,b in ((left,right), (right,left)):
            with self.assertRaises(audit.AuditError) as caught:
                audit.contrast_bounds(a,b,out=self.out)
            self.assertNotIn(str(self.root), str(caught.exception))
            self.assertNotIn("SYNTHETIC-SENTINEL", str(caught.exception))
        self.assertFalse(self.out.exists())

    @staticmethod
    def tamper(run,name,change,update_digest=True):
        """Corrupt a saved result, optionally refreshing the outer byte digest."""
        p = run.path / name
        if name.endswith(".json"):
            d = json.loads(p.read_bytes())
            change(d)
            p.write_text(json.dumps(d), encoding="utf-8")
        else:
            with p.open(newline="",encoding="utf-8") as f:
                table = list(csv.reader(f))
            change(table)
            with p.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f, lineterminator="\n").writerows(table)
        if name != "record.json" and update_digest:
            record = run.path / "record.json"
            rec = json.loads(record.read_bytes())
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            if name == "policy.json":
                rec["policy_sha256"] = digest
            else:
                rec["results"][name] = digest
            record.write_text(json.dumps(rec), encoding="utf-8")

    def test_arguments(self):
        for options in (dict(metric="fp"), dict(metric=None), dict(coupling="mixed"),
                        dict(probability_method=None), dict(probability_method="other"),
                        dict(coupling=""), dict(metric="remaining_FP")):
            with self.assertRaises(audit.AuditError):
                audit.contrast_bounds(self.left,self.left,out=self.out,**options)
        valid = audit.contrast_bounds(self.left, self.left, coupling="independent")
        self.assertEqual(valid["status"], "ok")
        self.reject(None)
        self.reject(self.left.rows)
        self.reject({"fake": "record"})
        self.assertFalse(self.out.exists())

    def test_guard_metadata_labels_groups_rate(self):
        for options in (dict(task="other"), dict(cohort="other"), dict(unit="view"), dict(split="external"),
                        dict(fold="2"), dict(window="different"), dict(checkpoint="two"), dict(model="two"),
                        dict(seed="new"), dict(positive_definition="other"), dict(scale="real"),
                        dict(precision="binary64"), dict(transform="other"), dict(labels=None),
                        dict(labels=(1,1,0,0)), dict(groups=("x","x","y","y")),
                        dict(ids=("A","B","C","SYNTHETIC-SENTINEL")), dict(rate=".26"), dict(rate=".8"),
                        dict(cutoff=".5000000000000000001"), dict(reason="changed"),
                        dict(values=(".37",".625",".875",".125"))):
            for save in (True,False):
                with self.subTest(options=options, save=save):
                    self.reject(self.make(rule="Highest",save=save,**options))

    def test_cannot_mix_selection_sources(self):
        def policy(label):
            data = write(self.root / label, split="validation",cohort=label)
            return audit.freeze(data,target_sensitivity=".8")
        left = self.make(policy=policy("s0"))
        right = self.make(policy=policy("s1"),rule="Highest",save=True)
        self.reject(right, left)
        self.reject(self.make(cutoff=".375"), left)

    def test_group_membership_by_id(self):
        a = self.make(groups=("g1","g2","g1","g2"))
        b = self.make(groups=("g1","g2","g1","g2"),order=(2,1,3,0),save=True)
        self.assertEqual(audit.contrast_bounds(a,b)["reason"],"expected_tie")
        self.reject(self.make(groups=("g1","g1","g2","g2"),save=True),a)

    def test_live_structure_is_checked_even_for_self_comparison(self):
        run = self.make(groups=("a","b","c","d"))
        for field in ("ids","groups"):
            scores = run.rows.scores
            malformed = replace(scores, **{field: "".join(getattr(scores, field))})
            fake = replace(run, rows=replace(run.rows, scores=malformed))
            self.reject(fake, fake)

    def test_live_sensitivity_cutoff_must_be_observed(self):
        for precision in ("binary64", "decimal"):
            data = write(self.root / precision, split="validation", cohort="held-out", precision=precision)
            policy = audit.freeze(data, target_sensitivity=".8")
            cutoff = .5 if precision == "binary64" else Decimal(".5")
            fake = self.make(policy=replace(policy, cutoff=cutoff), precision=precision)
            self.reject(fake, fake)

    def test_zero_sensitivity_uses_largest_observed_cutoff(self):
        data = write(self.root / "zero", split="validation", cohort="held-out")
        policy = audit.freeze(data, target_sensitivity="0")
        run = self.make(policy=policy)
        self.assertEqual(audit.contrast_bounds(run,run)["cutoff"],"0.875")
        fake = self.make(policy=replace(policy,cutoff=Decimal(".625")))
        self.reject(fake, fake)

    def test_invalid_precedes_insufficient_or_unlabeled(self):
        b = self.make(rate=".75",rule="Highest-below",labels=None,save=True)
        self.reject(b,self.make(rate=".75",rule="Random"))
        self.reject(b,self.make(rate=".75",rule="Random",labels=None,fold="two"))
        self.reject(b,self.make(rate=".76",rule="Random",labels=None))

    def test_malformed_live_allocation_and_scores(self):
        r = self.left.rows
        for change in (dict(k=True),dict(k=0),dict(strict=False),dict(m=1),dict(d=True),
                       dict(candidates=0),dict(weights=None),dict(weights=(.5,.5)),
                       dict(weights=(.5,.5,0,0)),dict(weights=(.5,.5,0.,float("nan"))),
                       dict(rule="other"),dict(rate="NaN")):
            self.reject(replace(self.left,rows=replace(r,allocation=replace(r.allocation,**change))))
        for change in (dict(ids=("A","A","C","D")),dict(ids=("A","B"," C","D")),
                       dict(ids=("A","B","C","")),dict(groups=("x",)*3),
                       dict(values=(Decimal(".5"),)*3),dict(values=(Decimal("NaN"),)*4),
                       dict(values=(0.375,0.625,0.875,0.125)),dict(manifest_hash="x")):
            self.reject(replace(self.left,rows=replace(r,scores=replace(r.scores,**change))))
        for calls in ((0,1,1),(1,0,1,0),(False,True,True,False)):
            self.reject(replace(self.left, rows=replace(r,decisions=calls)))

    def test_malformed_live_label_and_metric(self):
        a = self.left
        for labels in (dict(A=1,B=0,C=1),dict(A=1,B=False,C=1,D=0),dict(A=1,B=2,C=1,D=0)):
            self.reject(replace(a,labels=replace(a.labels,values=labels)))
        self.reject(replace(a,metrics={}))
        self.reject(replace(a,metrics=dict(a.metrics,fp=replace(a.metrics["fp"],numerator=True))))
        self.reject(replace(a,metrics=dict(a.metrics,remaining_fp=replace(a.metrics["remaining_fp"],value=.25))))

    def test_record_fields_and_types(self):
        for change in (lambda r:r.update(extra=True),lambda r:r.update(package_version="0.1.0"),
                       lambda r:r.update(schema_version=1),lambda r:r.update(manifest_sha256="malformed"),
                       lambda r:r.update(run_id="fake"),lambda r:r["allocation"].update(k=True),
                       lambda r:r["allocation"].update(m=8),lambda r:r["allocation"].update(available=1),
                       lambda r:r.update(results=[]),lambda r:r["manifest"].update(extra="x"),
                       lambda r:r.pop("policy_sha256"),lambda r:r.update(labels_sha256="0"*64)):
            run = self.make(save=True)
            self.tamper(run,"record.json",change)
            self.reject(run)

    def test_duplicate_record_key(self):
        saved = self.make(save=True)
        f = saved.path / "record.json"
        f.write_bytes(b'{"schema_version":"1",'+f.read_bytes()[1:])
        self.reject(f)

    def test_stale_result_digest_on_saved_run(self):
        for name in ("policy.json","metrics.csv","rows.csv"):
            saved = self.make(save=True)
            with (saved.path / name).open("ab") as f:
                f.write(b" ")
            self.reject(saved)

    def test_saved_malformed_policy_even_when_rehashed(self):
        for change in (dict(comparison=">"),dict(allow_transfer=["fold"]),dict(reason=" "),
                       dict(target_sensitivity=".90"),dict(rule="unknown"),dict(extra=True),
                       dict(cutoff=True),dict(rate=False),dict(precision="real"),dict(rounding="floor"),
                       dict(ties="first"),dict(source_manifest={}),dict(cutoff="Infinity")):
            saved = self.make(save=True)
            self.tamper(saved,"policy.json",lambda p:p.update(change))
            self.reject(saved.path)

    def test_rehashed_table_still_checked_against_calculation(self):
        for column, bad in enumerate(("B","x","NaN","1","-1.0","0","1.0","9.0","nan")):
            with self.subTest(column=column):
                saved = self.make(save=True)
                self.tamper(saved,"rows.csv",lambda rows:rows[1].__setitem__(column,bad))
                self.reject(saved.path / "record.json")
        for column in range(8):
            saved = self.make(save=True)
            self.tamper(saved,"metrics.csv",lambda rows:rows[1].__setitem__(column,"untrusted"))
            self.reject(saved)

    def test_saved_width_keys_and_missing_row(self):
        for file in ("rows.csv","metrics.csv"):
            for change in (lambda rows:rows.pop(),lambda rows:rows.append(rows[-1]),
                           lambda rows:rows[0].reverse(),lambda rows:rows[1].append(""),
                           lambda rows:rows[0].__setitem__(0,rows[0][1])):
                saved = self.make(save=True)
                self.tamper(saved,file,change)
                self.reject(saved)

    def test_unlabeled_record_cannot_gain_metrics_or_hidden_labels(self):
        for change in ("metrics","label"):
            a = self.make(save=True,labels=None)
            b = self.make(labels=None)
            if change=="metrics":
                (a.path/"metrics.csv").write_text("unexpected")
            else:
                self.tamper(a,"rows.csv",lambda rows:rows[1].__setitem__(6,"1"))
            self.reject(a,b)

    def test_current_run_directory_and_bare_relative_record(self):
        saved = self.make(rule="Highest", save=True)
        with chdir(saved.path):
            for path in (".", "record.json", Path("record.json")):
                result = audit.contrast_bounds(self.left, path)
                self.assertEqual(result["right"]["run_id"], saved.path.name)
                self.assertEqual(result["status"], "ok")

    def test_missing_file_is_sanitized(self):
        with self.assertRaises(OSError) as e:
            audit.contrast_bounds(self.root / "SYNTHETIC-SENTINEL",self.left)
        self.assertNotIn("SYNTHETIC-SENTINEL",str(e.exception))
        self.assertNotIn(str(self.root),str(e.exception))
