# SPDX-License-Identifier: MIT
"""Collect results from the frozen public API. No model is trained."""
import json
import hashlib
import tempfile
import shutil
from pathlib import Path


def save(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, allow_nan=False,
                                 indent=2, sort_keys=True) + "\n").encode("utf-8"))


class Audit:
    def __init__(self, spa, folder, sample, stop, wheel_hash):
        # The engine returns resolved paths. A temporary folder can use an
        # alias (for example /var and /private/var on macOS).
        self.spa, self.root, self.sample, self.stop = spa, folder.resolve(), sample.resolve(), stop
        self.paths = {}
        self.info = {"schema": "quickstart-1", "version": spa.__version__,
                     "mode": "demo", "records": self.paths, "wheel_sha256": wheel_hash}
        self.allowed = ("model", "scores")

    def require(self, ok, text):
        if not ok:
            raise self.stop(text, 3)

    def inputs(self):
        self.inputs_pair = self.root / "inputs/left", self.root / "inputs/right"
        for src, dest in zip(("alpha", "beta"), self.inputs_pair):
            shutil.copytree(self.sample / src, dest)
        self.policy = self.spa.freeze(cutoff="0.50", reason="synthetic example")

    def setup_pair(self, args):
        """Register copies of plain CSVs once. Never alter a supplied source."""
        from errors import explain

        def strict_keys(items):
            obj = dict(items)
            if len(obj) != len(items):
                raise ValueError("duplicate keys")
            return obj

        self.info["mode"] = "pair"
        self.allowed = tuple(args.allow)
        self.policy = self.spa.freeze(cutoff=args.cutoff, reason=args.reason)
        self.inputs_pair = self.root / "inputs/left", self.root / "inputs/right"
        for side, src, dst in zip(("Left", "Right"), args.pair, self.inputs_pair):
            dst.mkdir(parents=True, mode=0o700)
            for name in ("metadata.json", "scores.csv", "labels.csv"):
                p = src / name
                if not p.is_file() or p.is_symlink():
                    raise self.stop(f"{side} requires a regular file named {name}. See templates/.")
                shutil.copyfile(p, dst / name)
            try:
                meta = json.loads((dst / "metadata.json").read_text(encoding="utf-8-sig"),
                                  object_pairs_hook=strict_keys)
                if not isinstance(meta, dict):
                    raise ValueError
            except (ValueError, RecursionError) as error:
                raise self.stop(side + " metadata.json must be one UTF-8 object with unique keys.") from error
            try:
                self.spa.register(dst, meta)
            except self.spa.AuditError as error:
                raise self.stop(side + " metadata.json. " + explain(error)) from error

    def saved(self, key, data):
        from errors import explain
        context = "scores.csv"
        try:
            scores = self.spa.load_scores(data)
            if self.info["mode"] == "pair":
                from itertools import chain
                for value in chain(scores.ids, scores.groups):
                    if value and (value[0] in "=+-@" or any(ord(c) < 32 for c in value)):
                        raise self.stop(key + " scores.csv. Use plain text keys without control "
                                        "characters or spreadsheet formula prefixes.")
            context = "cutoff and evaluation split"
            rows = self.spa.apply(scores, self.policy)
            context = "labels.csv"
            run = self.spa.evaluate(rows, self.spa.load_labels(data), out=self.root / "records")
        except self.spa.AuditError as error:
            raise self.stop(key + " " + context + ". " + explain(error)) from error
        self.paths[key] = run.path.relative_to(self.root).as_posix()
        return run.path

    def audit(self, dirs, allowed, inputs):
        data = self.spa.audit_report(*dirs, allow_changes=allowed, replay_inputs=inputs)
        self.require(data["status"] == "ok" and data["eligibility"]["eligible"],
                     "The audit could not be confirmed. Check eligibility and input provenance.")
        self.require(data["replay"]["status"] == "passed" and
                     all(data["replay"]["sides"][k]["status"] == "passed" for k in ("left","right")),
                     "Original input replay failed. Restore the exact original files.")
        return data

    def policies(self, original):
        # Re-use the package allocation and replay APIs for every rule.
        rules = ("Random", "Closest", "Highest", "Highest-below")
        runs = {}
        data = []
        for rule in rules:
            rows = self.spa.apply(self.spa.load_scores(original), self.policy,
                                  withholding=(rule, "0.25"))
            saved = self.spa.evaluate(rows, self.spa.load_labels(original), out=self.root / "records")
            runs[rule] = saved.path
            self.paths[rule] = saved.path.relative_to(self.root).as_posix()
            a = rows.allocation
            m = saved.metrics
            data.append(dict(rule=rule, k=a.k, boundary=a.m, slots=a.d,
                             weights=list(a.weights), coverage=m["coverage"].value,
                             fn=m["remaining_fn"].value, fp=m["remaining_fp"].value))
        contrast = self.audit((runs["Random"], runs["Closest"]), ("rule",), (original, original))
        self.require(contrast["contrast"]["status"] == "ok",
                     "The rule-only probability comparison was unavailable.")
        self.info.update(policies=data, rule_comparison=contrast)

    def run(self):
        from errors import eligibility
        if self.info["mode"] == "demo":
            self.inputs()
        print("[2/8] Prepared local copies of both inputs.", flush=True)
        left, right = self.inputs_pair
        pair = self.saved("left", left), self.saved("right", right)
        print("[3/8] Saved both threshold decisions and evaluations.", flush=True)
        check = self.spa.check_eligibility(*pair, allow_changes=self.allowed)
        if not check["eligible"]:
            raise self.stop(eligibility(check))
        print("[4/8] Pair eligible. Keys, labels and allowed changes checked.", flush=True)
        diff = self.spa.compare(*pair, allow_changes=self.allowed, out=self.root)
        comparison = Path(diff["path"])
        self.info["comparison"] = comparison.name
        shutil.copyfile(comparison / "changes.csv", self.root / "changes.csv")
        report = self.audit(pair, self.allowed, self.inputs_pair)
        self.info["model"] = report
        moved = report["movement"]
        fn = moved["threshold_errors"]["fn"]
        self.require(moved["decision_changes"] == len(diff["changed_ids"]),
                     "The row and aggregate change counts differ.")
        print("[5/8] Compared decisions by observation ID. Direction is right minus left.",
              flush=True)
        if self.info["mode"] == "demo":
            self.policies(left)
            print("[6/8] Calculated four withholding rules on the left model.", flush=True)
        else:
            print("[6/8] Paired input mode. No withholding applied.", flush=True)
        save(self.root / "audit.json", self.info)
        count = verify_runs(self.spa, self.root, self.info, self.stop)
        print(f"[7/8] Replayed {count} saved runs with original inputs.", flush=True)
        from report_view import render
        (self.root / "summary.html").write_bytes(render(self.info).encode("utf-8"))
        make_inventory(self.root)
        print("Matched observations", diff["n"], "| Changed decisions", moved["decision_changes"])
        print("New false negatives", fn["introduced"], "| Resolved", fn["resolved"],
              "| Net", fn["net"])


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    return {q.relative_to(root).as_posix(): digest(q) for q in sorted(root.rglob("*"))
            if q.is_file() and q != root / "checksums.json"
            and q.name not in {".DS_Store", "Thumbs.db", "desktop.ini"}}


def make_inventory(root):
    save(root / "checksums.json", inventory(root))


def verify_runs(spa, root, details, stop):
    expected = {"left", "right"}
    if details["mode"] == "demo":
        expected.update(("Random", "Closest", "Highest", "Highest-below"))
    paths = details["records"]
    if (details["mode"] not in ("demo", "pair") or set(paths) != expected or len(set(paths.values())) != len(paths)
            or details["schema"] != "quickstart-1" or details["version"] != spa.__version__):
        raise stop("Unexpected audit structure. Check the source bundle.", 3)
    with tempfile.TemporaryDirectory() as work:
        for key, rel in paths.items():
            folder = (root / rel).resolve()
            if folder.parent != (root / "records").resolve() or not folder.name.startswith("run-"):
                raise stop("Invalid run location. Restore the original result folder.", 3)
            target = root / "inputs" / ("right" if key == "right" else "left")
            state = spa.replay(folder, inputs=target, out=work, strict_version=True)
            if state["status"] != "PASS":
                raise stop("Replay failed for " + key + ". Restore the original inputs.", 3)
    return len(paths)



def reconcile(spa, root, details, stop, wheel_hash, sample):
    """Compare the saved presentation with new calls to the original package."""
    from report_view import render
    job = Audit(spa, root, sample, stop, wheel_hash)
    job.require(details["wheel_sha256"] == wheel_hash, "Wrong wheel digest in audit.json.")
    inputs = (root / "inputs/left", root / "inputs/right")
    pair = tuple(root / details["records"][k] for k in ("left", "right"))
    comparison = (root / details["comparison"]).resolve()
    job.require(comparison.parent == root and comparison.name.startswith("comparison-"),
                "Unexpected comparison directory. Restore the original result.")
    allowed = tuple(details["model"]["eligibility"]["allowed"])
    job.require(set(allowed) <= {"model", "scores"} and "scores" in allowed,
                "Invalid set of allowed differences.")
    new_report = job.audit(pair, allowed, inputs)
    job.require(new_report == details["model"], "Audit values disagree with saved records.")
    with tempfile.TemporaryDirectory() as work:
        other = spa.compare(*pair, allow_changes=allowed, out=work)
        new_dir = Path(other["path"])
        job.require(digest(new_dir / "changes.csv") == digest(comparison / "changes.csv")
                    == digest(root / "changes.csv") and
                    digest(new_dir / "summary.json") == digest(comparison / "summary.json"),
                    "The saved comparison disagrees with a new comparison.")
        if details["mode"] == "demo":
            for src, dst in zip(("alpha", "beta"), inputs):
                job.require(inventory(sample / src) == inventory(dst),
                            "Demo inputs do not match the bundled samples.")
            again = Audit(spa, Path(work), sample, stop, wheel_hash)
            again.policy = spa.freeze(cutoff="0.50", reason="synthetic example")
            again.policies(inputs[0])
            job.require(again.info["policies"] == details["policies"] and
                        again.info["rule_comparison"] == details["rule_comparison"],
                        "The saved rule results disagree with the fixed example.")
    job.require(render(details).encode("utf-8") == (root / "summary.html").read_bytes(),
                "The saved page disagrees with this helper. Use the matching QuickStart ZIP.")


def verify(spa, folder, stop, wheel_hash, sample):
    root = folder.resolve()
    if not (root / "checksums.json").is_file():
        raise stop("Choose a completed audit directory containing checksums.json.")
    if any(q.is_symlink() for q in root.rglob("*")):
        raise stop("Symbolic links are not valid saved results.", 3)
    try:
        expected = json.loads((root / "checksums.json").read_bytes())
        if inventory(root) != expected:
            raise stop("Saved files differ from the inventory. Restore an intact copy.", 3)
        details = json.loads((root / "audit.json").read_bytes())
        n = verify_runs(spa, root, details, stop)
        reconcile(spa, root, details, stop, wheel_hash, sample)
    except (KeyError, ValueError, TypeError, AttributeError, FileNotFoundError) as cause:
        raise stop("Incomplete or unreadable audit. Restore the full folder.", 3) from cause
    print(f"VERIFIED. Files, comparison and report agree. Replay passed for {n} runs.")
    return 0
