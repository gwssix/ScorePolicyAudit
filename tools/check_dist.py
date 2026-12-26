# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Build from a reviewed file set and inspect the two local distributions."""
import argparse
import base64
import csv
from email.parser import BytesParser
import gzip
import hashlib
import os
import io
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STEM = "scorepolicyaudit-1.0.0"
DIST = STEM + ".dist-info/"
EGG = "src/scorepolicyaudit.egg-info/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def allowed(root):
    lines = (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines()
    require(lines[0] == "global-exclude *", "Expected an explicit file list")
    generated = ["include " + EGG + name
                 for name in ("PKG-INFO", "dependency_links.txt", "top_level.txt")]
    require(lines[1:4] == generated, "Unexpected build metadata list")
    approved = {}
    for line in lines[4:]:
        found = re.fullmatch(r"include ([a-zA-Z0-9_./-]+)", line)
        require(found, "Expected a single literal file")
        name = found[1]
        parts = PurePosixPath(name).parts
        require(parts and not any(p.startswith(("/", ".")) for p in parts)
                and "/".join(parts) == name and name not in approved,
                "Duplicate or invalid path")
        path = root / name
        require(path.is_file() and path.resolve() == path, "Missing or linked input")
        approved[name] = path.read_bytes()
    return approved


def metadata(data, readme):
    meta = BytesParser().parsebytes(data)
    for field, value in {
        "Name": "scorepolicyaudit", "Version": "1.0.0", "Requires-Python": ">=3.11",
        "License-Expression": "MIT", "License-File": "LICENSE.txt",
        "Description-Content-Type": "text/markdown",
    }.items():
        require(meta.get_all(field) == [value], "Unexpected metadata for " + field)
    require("Requires-Dist" not in meta, "Unexpected runtime dependency")
    body = meta.get_payload(decode=True).replace(b"\r\n", b"\n")
    require(body.rstrip() == readme.replace(b"\r\n", b"\n").rstrip(), "README mismatch")


def check_records(items):
    key = DIST + "RECORD"
    rows = list(csv.reader(io.StringIO(items[key].decode("utf-8"))))
    require(len(rows) == len(items) and {r[0] for r in rows} == items.keys(),
            "Incomplete or duplicate wheel records")
    for name, digest, size in rows:
        data = items[name]
        expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        target = ("", "") if name == key else ("sha256=" + expected, str(len(data)))
        require((digest, size) == target, "Wheel record mismatch")


def inspect_pair(folder, approved):
    wh = folder / (STEM + "-py3-none-any.whl")
    src = folder / (STEM + ".tar.gz")
    require(set(folder.iterdir()) == {wh, src}, "Expected only one wheel and one sdist")
    require(not (wh.is_symlink() or src.is_symlink()), "Unexpected archive link")
    expected = {p[4:]: b for p, b in approved.items() if p.startswith("src/scorepolicyaudit/")}
    expected[DIST + "licenses/LICENSE.txt"] = approved["LICENSE.txt"]
    with zipfile.ZipFile(wh) as archive:
        files = archive.infolist()
        names = {f.filename for f in files}
        auto = {DIST + f for f in ("METADATA", "WHEEL", "top_level.txt", "RECORD")}
        require(len(names) == len(files) and names == expected.keys() | auto,
                "Unexpected wheel inventory")
        require(all((f.external_attr >> 16) & 0o170000 in (0, 0o100000) for f in files),
                "Non-regular wheel member")
        wheel = {f.filename: archive.read(f) for f in files}
    require(all(wheel[k] == v for k, v in expected.items()), "Wheel content mismatch")
    check_records(wheel)
    require(b"Tag: py3-none-any" in wheel[DIST + "WHEEL"].splitlines(), "Wheel tag mismatch")
    metadata(wheel[DIST + "METADATA"], approved["README.md"])
    extras = {"PKG-INFO", "setup.cfg"} | {
        EGG + name for name in ("PKG-INFO", "SOURCES.txt", "dependency_links.txt", "top_level.txt")
    }
    expected_names = approved.keys() | extras
    parents = {str(p) for path in expected_names for p in (PurePosixPath(STEM) / path).parents}
    sdist = {}
    with tarfile.open(src, "r:gz") as archive:
        seen = set()
        for entry in archive:
            require(entry.name not in seen, "Duplicate sdist entry")
            seen.add(entry.name)
            if entry.isdir():
                require(entry.name in parents, "Unexpected sdist directory")
                continue
            name = entry.name.removeprefix(STEM + "/")
            require(entry.isfile() and entry.name == STEM + "/" + name and name in expected_names,
                    "Unexpected sdist member")
            sdist[name] = archive.extractfile(entry).read()
    require(sdist.keys() == expected_names, "Incomplete sdist inventory")
    require(all(sdist[name] == b for name, b in approved.items()), "Source content mismatch")
    for name in ("PKG-INFO", EGG + "PKG-INFO"):
        metadata(sdist[name], approved["README.md"])
    sources = sdist[EGG + "SOURCES.txt"].decode("utf-8").replace("\\", "/").splitlines()
    indexed = expected_names - {"PKG-INFO", "setup.cfg", EGG + "SOURCES.txt"}
    require(len(sources) == len(indexed) and set(sources) == indexed, "Source index mismatch")
    require(sdist["PKG-INFO"] == sdist[EGG + "PKG-INFO"], "Inconsistent generated metadata")
    for data in (sdist[EGG + "top_level.txt"], wheel[DIST + "top_level.txt"]):
        require(data.splitlines() == [b"scorepolicyaudit"], "Invalid top-level package")
    require(not sdist[EGG + "dependency_links.txt"].strip(), "Unexpected dependency links")
    config = [line.strip() for line in sdist["setup.cfg"].splitlines() if line.strip()]
    require(config == [b"[egg_info]", b"tag_build =", b"tag_date = 0"],
            "Unexpected generated build options")
    print(f"Verified {len(wheel)} wheel files and {len(sdist)} sdist files")


# Fixed metadata make two builds comparable within a given toolchain.
# These timestamps do not indicate the time of an experiment or release.
EPOCH = 946684800


def normalize_sdist(archive):
    buf = io.BytesIO()
    with tarfile.open(archive, "r:gz") as source:
        with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=EPOCH) as stream:
            with tarfile.open(fileobj=stream, mode="w|", format=tarfile.PAX_FORMAT) as target:
                for entry in sorted(source, key=lambda obj: obj.name):
                    require(entry.isfile() or entry.isdir(), "Unsupported archive member")
                    clean = tarfile.TarInfo(entry.name)
                    clean.type = tarfile.DIRTYPE if entry.isdir() else tarfile.REGTYPE
                    clean.mtime, clean.mode = EPOCH, 0o755 if entry.isdir() else 0o644
                    clean.size = entry.size
                    if entry.isdir():
                        target.addfile(clean)
                    else:
                        with source.extractfile(entry) as data:
                            target.addfile(clean, data)
    archive.write_bytes(buf.getvalue())


def build(folder, approved):
    require(not folder.exists() or (folder.is_dir() and not folder.is_symlink()
            and not any(folder.iterdir())), "Use an empty dist directory")
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        clean, out = base / "src_copy", base / "built"
        for name, data in approved.items():
            path = clean / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        out.mkdir()
        for operation in ("build_wheel", "build_sdist"):
            subprocess.run([sys.executable, "-I", "-B", "-c",
                            "from setuptools import build_meta as b; import sys; "
                            "getattr(b, sys.argv[1])(sys.argv[2])",
                            operation, str(out)], cwd=clean, check=True,
                           env=dict(os.environ, SOURCE_DATE_EPOCH=str(EPOCH)))
        inspect_pair(out, approved)
        normalize_sdist(out / (STEM + ".tar.gz"))
        inspect_pair(out, approved)
        folder.mkdir(exist_ok=True)
        for file in out.iterdir():
            with (folder / file.name).open("xb") as dest:
                dest.write(file.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    entries = allowed(ROOT)
    if args.build:
        build(ROOT / "dist", entries)
    inspect_pair(ROOT / "dist", entries)
