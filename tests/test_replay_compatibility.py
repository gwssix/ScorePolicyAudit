# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Historical fixtures retain the exact synthetic file bytes emitted by each release."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import scorepolicyaudit as sr
from examples.fixtures import write

FIXTURES = Path(__file__).with_name("fixtures") / "replay.json"


def digest(data):
    return sha256(data).hexdigest()


def inventory(root):
    return {f.relative_to(root).as_posix(): digest(f.read_bytes())
            for f in root.rglob("*") if f.is_file()}


class SameVersionReplay(TestCase):
    """Unedited alpha runs made with the three historical 1.0.0 wheels."""
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = copytree(files(sr) / "samples" / "alpha", self.root / "inputs")
        archive = json.loads(FIXTURES.with_name("replay_100.json").read_bytes())
        self.assertEqual(len({item["wheel_sha256"] for item in archive}), 3)
        self.runs = []
        for item in archive:
            content = item["files"]
            self.assertEqual(set(content), {"record.json", "rows.csv", "policy.json", "metrics.csv"})
            rec = json.loads(content["record.json"])
            self.assertRegex(rec["run_id"], r"\Arun-[0-9a-f]{32}\Z")
            path = self.root / rec["run_id"]
            path.mkdir()
            for name, text in content.items():
                (path / name).write_bytes(text.encode("utf-8"))
            self.runs.append(path)
        self.previous = self.runs[1]

    def test_default_recomputes_every_reviewed_build_and_preserves_identity(self):
        for run in self.runs:
            with self.subTest(run=run.name):
                before = inventory(run)
                res = sr.replay(run, inputs=self.target)
                self.assertEqual(res["status"], "PASS", res)
                self.assertTrue(res["artifacts_match"])
                self.assertEqual(res["steps"]["recalculation"], "PASS")
                self.assertEqual(res["source_fingerprint_status"], "compatible_build")
                self.assertNotEqual(res["source_fingerprint"], res["current_source_fingerprint"])
                self.assertEqual(res["source_fingerprint"],
                                 json.loads((run / "record.json").read_bytes())["source_fingerprint"])
                self.assertIs(res["version_differs"], False)
                self.assertEqual(json.loads(Path(res.pop("path")).read_bytes()), res)
                self.assertEqual(inventory(run), before)

    def test_strict_rejects_predecessor_even_with_a_trusted_record_digest(self):
        pin = digest((self.previous / "record.json").read_bytes())
        result = sr.replay(self.previous, inputs=self.target, strict_version=True,
                           reviewed_record_sha256=pin)
        self.assertEqual((result["status"], result["reason"]), ("FAIL", "source_fingerprint"))
        self.assertEqual(result["steps"]["target"], "NOT VERIFIED")
        self.assertEqual(result["source_fingerprint_status"], "mismatch")

    def test_one_changed_score_stops_before_recalculation(self):
        scores = self.target / "scores.csv"
        original = scores.read_bytes()
        self.assertEqual(original.count(b"0.375"), 1)
        scores.write_bytes(original.replace(b"0.375", b"0.376"))
        result = sr.replay(self.previous, inputs=self.target)
        self.assertEqual((result["status"], result["reason"]), ("FAIL", "target scores SHA-256"))
        self.assertEqual(result["steps"]["target"], "FAIL")
        self.assertEqual(result["steps"]["recalculation"], "NOT VERIFIED")
        self.assertIsNone(result["artifacts_match"])

    def test_compatibility_is_scoped_to_the_reviewed_contract(self):
        record = self.previous / "record.json"
        rec = json.loads(record.read_bytes())
        for key, value in (("calculation_version", "binary-policy-2"),
                           ("package_name", "other"), ("package_version", "1.0.1"),
                           ("record_schema", "record-4"), ("schema_version", "2"),
                           ("source_fingerprint", digest(b"unreviewed build"))):
            with self.subTest(field=key):
                data = json.dumps(rec | {key: value}).encode()
                record.write_bytes(data)
                result = sr.replay(record, inputs=self.target, reviewed_record_sha256=digest(data))
                self.assertEqual((result["status"], result["reason"]), ("FAIL", key))
                self.assertEqual(result["steps"]["record"], "FAIL")
                self.assertIsNone(result["artifacts_match"])
                with self.assertRaises(sr.AuditError):
                    sr.compare(record, self.runs[0])

    def test_saved_byte_check_and_recalculation_are_independent(self):
        table = self.previous / "rows.csv"
        table.write_bytes(table.read_bytes() + b"\n")
        self.assertEqual(sr.replay(self.previous, inputs=self.target)["steps"]["saved_results"],
                         "FAIL")
        record = self.previous / "record.json"
        rec = json.loads(record.read_bytes())
        rec["results"][table.name] = digest(table.read_bytes())
        record.write_bytes(json.dumps(rec).encode())
        result = sr.replay(self.previous, inputs=self.target)
        self.assertEqual((result["status"], result["steps"]["recalculation"]), ("FAIL", "FAIL"))
        self.assertIsNone(result["artifacts_match"])

    def test_paired_report_does_not_confuse_saved_rows_with_input_replay(self):
        pair = (self.previous, self.runs[-1])
        observed = sr.audit_report(*pair)
        self.assertTrue(observed["eligibility"]["eligible"])
        self.assertEqual(observed["replay"]["status"], "not_checked")
        verified = sr.audit_report(*pair, replay_inputs=(self.target, self.target))
        self.assertEqual(verified["replay"]["status"], "passed")
        self.assertEqual(verified["movement"]["decision_changes"], 0)


class ReplayCompatibility(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.target = write(self.root / "target")
        self.rows = sr.apply(sr.load_scores(self.target), sr.freeze(cutoff=".5", reason="fixed"))
        self.labels = sr.load_labels(self.target)
        self.saved = sr.evaluate(self.rows, self.labels, out=self.root / "saved")
        self.path = self.saved.path / "record.json"
        self.record = json.loads(self.path.read_bytes())

    def historical(self):
        archive = json.loads(FIXTURES.read_bytes())
        self.assertEqual(set(archive), {"1.0.0", "1.1.0"})
        for version, item in archive.items():
            folder = self.root / version
            for key, text in item["files"].items():
                path = (folder / key).resolve()
                self.assertTrue(path.is_relative_to(folder))
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(text.encode("utf-8"))
            yield version, folder, json.loads((folder / "index.json").read_bytes())

    def test_two_releases_with_eleven_original_records_each(self):
        for version, folder, index in self.historical():
            self.assertEqual(len(index), 11)
            before = inventory(folder)
            for name, entry in index.items():
                with self.subTest(version=version, name=name):
                    directory = folder / "runs" / entry["run"]
                    self.assertEqual(inventory(directory), entry["files"])
                    source = folder / entry["source"] if entry["source"] else None
                    options = dict(inputs=folder / entry["target"], source=source, out=self.root)
                    r = sr.replay(directory / "record.json", **options)
                    self.assertEqual(r["status"], "PASS", r)
                    self.assertIs(r["version_differs"], True)
                    self.assertEqual(r["recorded_package_version"], version)
                    self.assertIs(r["artifacts_match"], True)
                    self.assertIsNone(r["source_fingerprint"])
                    self.assertEqual(r["source_fingerprint_status"], "legacy_unavailable")
                    strict = sr.replay(directory, strict_version=True, **options)
                    self.assertEqual(strict["steps"]["record"], "FAIL")
                    self.assertEqual(strict["reason"], "package_version")
                    self.assertEqual(strict["steps"]["target"], "NOT VERIFIED")
            self.assertEqual(inventory(folder), before)

    def test_saved_release_pairs_in_both_directions(self):
        (_, a, left), (_, b, right) = self.historical()
        old = a / "runs" / left["ranked"]["run"]
        other = b / "runs" / right["random"]["run"]
        with chdir(old):
            for x, y, mean in ((".", other, "0.5"), (other, "record.json", "-0.5")):
                r = sr.compare(x, y, allow_changes=["rule"])
                self.assertEqual(r["weight_changed_ids"], ["01", "E", "F", "G"])
                self.assertEqual(sr.contrast_bounds(x, y)["bounds"]["mean"], mean)

    def test_current_record_and_validation_identify_the_installed_source(self):
        package = Path(sr.__file__).resolve().parent
        sources = [f for f in package.rglob("*.py") if "__pycache__" not in f.parts]
        sources += list((package / "schemas").rglob("*.json"))
        pairs = sorted((f.relative_to(package.parent).as_posix(), digest(f.read_bytes()))
                       for f in sources)
        expected = digest(json.dumps(pairs, separators=(",", ":")).encode())
        self.assertEqual(self.record["record_schema"], "record-3")
        self.assertEqual(self.record["package_name"], "scorepolicyaudit")
        self.assertEqual(self.record["calculation_version"], "binary-policy-1")
        self.assertEqual(self.record["source_fingerprint"], expected)
        for strict in (False, True):
            result = sr.replay(self.path, inputs=self.target, strict_version=strict)
            self.assertEqual(result["source_fingerprint_status"], "match")
            self.assertEqual(result["current_source_fingerprint"], expected)
            self.assertIs(result["version_differs"], False)
            self.assertEqual(result["status"], "PASS")
            file = Path(result.pop("path"))
            self.assertEqual(json.loads(file.read_bytes()), result)

    def test_bad_options_never_create_a_validation(self):
        before = inventory(self.root)
        for option in ("False", 0, 1, None, []):
            with self.assertRaises(sr.AuditError):
                sr.replay(self.path, inputs=self.target, strict_version=option)
        with self.assertRaises(sr.AuditError):
            sr.replay(self.path, inputs=self.target, out=self.saved.path / "checks")
        self.assertEqual(inventory(self.root), before)

    def reject(self, stage):
        result = sr.replay(self.path, inputs=self.target)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["steps"][stage], "FAIL")
        if stage != "recalculation":
            self.assertEqual(result["steps"]["recalculation"], "NOT VERIFIED")
        for check in (sr.compare, sr.contrast_bounds):
            with self.assertRaises(sr.AuditError):
                check(self.path, self.path)

    def test_unknown_contracts_and_downgrades(self):
        for key, value in (("package_version", "1.1.0"), ("package_version", "99.0.0"),
                           ("record_schema", "record-4"), ("calculation_version", "other"),
                           ("source_fingerprint", "0" * 64), ("unexpected", "field")):
            with self.subTest(key=key, value=value):
                self.path.write_bytes(json.dumps(self.record | {key: value}).encode())
                self.reject("record")
        for key in ("package_name", "record_schema", "calculation_version", "source_fingerprint"):
            damaged = self.record.copy()
            del damaged[key]
            self.path.write_bytes(json.dumps(damaged).encode())
            self.reject("record")

    def test_rehashed_result_is_recomputed(self):
        table = self.saved.path / "rows.csv"
        lines = table.read_text(encoding="utf-8").splitlines()
        row = lines[1].split(",")
        row[3] = str(1 - int(row[3]))
        lines[1] = ",".join(row)
        table.write_bytes(("\n".join(lines) + "\n").encode())
        self.record["results"][table.name] = digest(table.read_bytes())
        self.path.write_bytes(json.dumps(self.record).encode())
        self.reject("recalculation")

    def test_rehashed_policy_must_use_the_registered_rules(self):
        file = self.saved.path / "policy.json"
        p = json.loads(file.read_bytes())
        for key, value in (("comparison", ">"), ("ties", "first"), ("new_field", 1)):
            file.write_bytes(json.dumps(p | {key: value}).encode())
            self.record["policy_sha256"] = digest(file.read_bytes())
            self.path.write_bytes(json.dumps(self.record).encode())
            self.reject("policy")

    def test_failed_validation_write_rolls_back_and_retries(self):
        before = inventory(self.saved.path)
        dest = self.root / "checks"
        write_bytes = Path.write_bytes

        def short(file, data):
            return write_bytes(file, data[:-1] if file.name == "validation.json" else data)

        with patch.object(Path, "write_bytes", short), self.assertRaises(OSError):
            sr.replay(self.path, inputs=self.target, out=dest)
        self.assertEqual(list(dest.iterdir()), [])
        self.assertEqual(sr.replay(self.path, inputs=self.target, out=dest)["status"], "PASS")
        self.assertEqual(inventory(self.saved.path), before)

    def test_concurrent_replays_are_independent(self):
        before = inventory(self.saved.path)
        dest = self.root / "parallel"

        def repeat(_):
            return sr.replay(self.path, inputs=self.target, out=dest)

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(repeat, range(8)))
        self.assertTrue(all(r["status"] == "PASS" for r in results))
        self.assertEqual(len({r["path"] for r in results}), 8)
        self.assertEqual(len(list(dest.iterdir())), 8)
        self.assertEqual(inventory(self.saved.path), before)

    def test_reviewed_record_requires_external_pin_and_exact_recomputation(self):
        for fp in ("c4b81560d7a01b73dc8d4cde26a24260b3209b33dee1a73c60b708cc2fb7d377",
                   "83d99ba1c1ce6fa56490023bcb159bdfb58898b39690c7f1b84fa03aaf989bdb"):
            old = self.record.copy()
            del old["package_name"]
            raw = json.dumps(dict(old, package_version="1.2.0",
                                  record_schema="record-2", source_fingerprint=fp)).encode()
            self.path.write_bytes(raw)
            self.assertEqual(sr.replay(self.path,inputs=self.target)["status"],"FAIL")
            opts = dict(inputs=self.target, reviewed_record_sha256=digest(raw))
            strict = sr.replay(self.path, strict_version=True, **opts)
            self.assertEqual((strict["status"],strict["reason"]),("FAIL","package_version"))
            r = sr.replay(self.path, **opts)
            self.assertEqual((r["status"],r["source_fingerprint_status"]),("PASS","reviewed_build"))
            self.assertTrue(r["artifacts_match"] and r["reviewed_record_match"])
            self.assertNotEqual(r["current_source_fingerprint"],r["source_fingerprint"])
            self.assertNotEqual(r["recorded_build"],r["current_build"])
            with self.assertRaises(sr.AuditError):
                sr.compare(self.path,self.path)
            self.path.write_bytes(raw+b"\n")
            self.assertEqual(sr.replay(self.path, **opts)["reason"],"reviewed record SHA-256")
        self.path.write_bytes(raw)
        rows = self.path.parent/"rows.csv"
        rows.write_bytes(rows.read_bytes()+b"\n")
        tamper = sr.replay(self.path, **opts)
        self.assertEqual(tamper["steps"]["saved_results"],"FAIL")
        self.assertIsNone(tamper["artifacts_match"])

    def test_reviewed_record_cannot_admit_other_contracts(self):
        for k,v in (("source_fingerprint","0"*64),("schema_version","2"),
                    ("calculation_version","other"),("record_schema","record-3"),
                    ("package_version","1.3.0")):
            record = dict(self.record,source_fingerprint=
                          "83d99ba1c1ce6fa56490023bcb159bdfb58898b39690c7f1b84fa03aaf989bdb")
            del record["package_name"]
            record.update(package_version="1.2.0", record_schema="record-2")
            record[k] = v
            raw = json.dumps(record).encode()
            self.path.write_bytes(raw)
            r = sr.replay(self.path,inputs=self.target,reviewed_record_sha256=digest(raw))
            self.assertEqual(r["steps"]["record"],"FAIL")
            self.assertEqual(r["steps"]["target"],"NOT VERIFIED")
        for bad in (False, b"x", 123, "", "C"*64):
            self.assertEqual(sr.replay(self.path,inputs=self.target,reviewed_record_sha256=bad)
                             ["reason"],"reviewed record SHA-256")
