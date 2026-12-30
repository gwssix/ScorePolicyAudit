# SPDX-License-Identifier: MIT
"""Assemble the companion deterministically, using only explicit public files."""
import argparse
import hashlib
from pathlib import Path
import zipfile


WHEEL = "scorepolicyaudit-1.0.0-py3-none-any.whl"
WHEEL_HASH = "d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d"
NAME = "ScorePolicyAudit_1.0.0_QuickStart.zip"
TOP = "ScorePolicyAudit_QuickStart"
FILES = ("README.md", "START_HERE.html", "START_WINDOWS.cmd", "quickstart.py", "audit_flow.py",
         "errors.py", "report_view.py", "templates/left/labels.csv", "templates/left/scores.csv",
         "templates/left/metadata.json", "templates/right/labels.csv", "templates/right/scores.csv",
         "templates/right/metadata.json")
BUNDLED = tuple(sorted((*FILES, "LICENSE.txt", "archives/" + WHEEL)))


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def build(root, output):
    files = {rel: (root / "quickstart" / rel if rel in FILES else root / rel) for rel in BUNDLED}
    if any(not f.is_file() or f.is_symlink() for f in files.values()):
        raise ValueError("Require all companion sources and the exact public release files")
    if sha(files["archives/" + WHEEL]) != WHEEL_HASH:
        raise ValueError("Unrecognized wheel digest")
    output.mkdir(parents=True, exist_ok=True)
    target = output / NAME
    with zipfile.ZipFile(target, "x") as archive:
        for rel in BUNDLED:
            info = zipfile.ZipInfo(TOP + "/" + rel, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[rel].read_bytes())
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() or archive.namelist() != [TOP + "/" + rel for rel in BUNDLED]:
            raise ValueError("Unexpected archive")
        for rel in BUNDLED:
            if archive.read(TOP + "/" + rel) != files[rel].read_bytes():
                raise ValueError("File did not round-trip")
    return target


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_output", type=Path)
    p.add_argument("--expect", help="Required SHA-256 for cross-platform verification")
    args = p.parse_args()
    result = build(Path.cwd(), args.new_output)
    print(sha(result), NAME)
    if args.expect and args.expect != sha(result):
        raise SystemExit("Companion archive digest mismatch")
