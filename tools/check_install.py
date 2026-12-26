# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Run the first Python block in README.md against the installed package."""
from importlib import metadata
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    import scorepolicyaudit as sr

    dist = metadata.distribution("scorepolicyaudit")
    if sr.__version__ != dist.version or dist.version != "1.0.0" or dist.requires:
        raise RuntimeError("Unexpected distribution metadata")
    package = Path(sr.__file__).resolve().parent
    if package.is_relative_to(root / "src") or not package.samefile(dist.locate_file("scorepolicyaudit")):
        raise RuntimeError("Test the installed package from a clean environment")
    readme = (root / "README.md").read_text(encoding="utf-8")
    block = re.search(r"^```python\n(.*?)\n```", readme, re.M | re.S)
    if block is None:
        raise RuntimeError("Missing README example")
    with tempfile.TemporaryDirectory() as tmp:
        child = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", block.group(1)],
            cwd=tmp, env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
            text=True, encoding="utf-8", check=True, capture_output=True,
        )
        if child.stdout.strip() != "['A'] ['C']" or child.stderr or list(Path(tmp).iterdir()):
            raise RuntimeError("Unexpected output or files in the working directory")
    print(f"Installed ScorePolicyAudit {dist.version} / README passed / {child.stdout.strip()}")


if __name__ == "__main__":
    main()
