# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Check the six archives, the embedded wheel and the historical source bridge."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NOTICE = b"# SPDX-FileCopyrightText: 2026 Dayoung Ryu\n# SPDX-License-Identifier: MIT\n"
LICENSE = (ROOT / "LICENSE.txt").read_bytes()
HISTORICAL = "176ff062335a319d5d36bca1d46e1dbe4020dad95c204e2730e736875553ab10"


def require(valid, what):
    if not valid:
        raise ValueError(what)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def members(name, data):
    if name.endswith(".tar.gz"):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as stream:
            entries = [m for m in stream if m.isfile()]
            result = {m.name: stream.extractfile(m).read() for m in entries}
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as stream:
            entries = [m for m in stream.infolist() if not m.is_dir()]
            result = {m.filename: stream.read(m) for m in entries}
    require(len(result) == len(entries), "Duplicate member in " + name)
    return result


def notice_check(files):
    texts = [v for n, v in files.items() if n.split("/")[-1] == "LICENSE.txt"]
    require(texts and all(v == LICENSE for v in texts), "MIT text missing or altered")
    scripts = {n: v for n, v in files.items() if n.endswith(".py")}
    for n, v in scripts.items():
        require(v.startswith(NOTICE) and sum(line.startswith(b"# SPDX-License-Identifier:")
                                             for line in v.splitlines()) == 1,
                "Expected one MIT header in " + n)
    return len(scripts)


def identity(files):
    rows = sorted((n, digest(b)) for n, b in files.items())
    return digest(json.dumps(rows, separators=(",", ":")).encode())


def verify(archives, expected):
    require(digest(LICENSE) == "3fe983a968573c1175ba3ed79b5796fdf9f12ecd2f90e5e47b38408a088c0067",
            "Wrong MIT text")
    counts = {}
    for name, expected_hash in expected["archives"].items():
        data = (archives / name).read_bytes()
        require(digest(data) == expected_hash, "Archive mismatch in " + name)
        if name == "SHA256SUMS.txt":
            continue
        items = members(name, data)
        counts[name] = notice_check(items)
        if name.endswith(".whl"):
            wheel = data
            runtime = {n: v for n, v in items.items() if n.startswith("scorepolicyaudit/")
                       and (n.endswith(".py") or
                            (n.startswith("scorepolicyaudit/schemas/") and n.endswith(".json")))}
        if name.endswith("_Study.zip"):
            embedded, = [v for n, v in items.items() if n.endswith(".whl")]
    require(len(counts) == 6 and wheel == embedded, "Missing asset or embedded wheel mismatch")
    require(len(runtime) == 30 and sum(k.endswith(".py") for k in runtime) == 20,
            "Runtime inventory")
    require(identity(runtime) == expected["product_fingerprint"], "Current runtime mismatch")
    before = {n: v.removeprefix(NOTICE) if n.endswith(".py") else v
              for n, v in runtime.items()}
    require(identity(before) == HISTORICAL, "More than a notice differs from the previous runtime")
    return counts


if __name__ == "__main__":
    contract = json.loads((ROOT / "reproduction/reference.json").read_bytes())
    print(json.dumps(verify(ROOT / "archives", contract), indent=2))
