# SPDX-License-Identifier: MIT
"""Install the original wheel offline, then run the repository's own tests."""
from pathlib import Path
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile


WHEEL = "scorepolicyaudit-1.0.0-py3-none-any.whl"
PIN = "d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d"


def run(root, tmp):
    wheel = root / "archives" / WHEEL
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != PIN:
        raise RuntimeError("Unrecognized release wheel")
    env = tmp / "clean"
    subprocess.run([sys.executable, "-I", "-B", "-m", "venv", env],
                   cwd=tmp, check=True, timeout=180)
    py = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def execute(*args, cwd=tmp):
        r = subprocess.run([py, "-I", "-B", "-X", "utf8", *args], cwd=cwd,
                           encoding="utf-8", timeout=900, capture_output=True)
        if r.returncode:
            print(r.stdout[-1800:], r.stderr[-2400:], file=sys.stderr)
            raise RuntimeError("Failed clean installation or verification")
        return r.stdout + r.stderr

    pip = ["-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir"]
    execute(*pip, "install", "--no-index", "--no-deps", "--no-compile", wheel)
    execute(*pip, "check")
    execute("-c", "import scorepolicyaudit as s, pathlib, sys\n"
            "if s.__version__!='1.0.0' or not pathlib.Path(s.__file__).resolve().is_relative_to("
            "pathlib.Path(sys.prefix).resolve()): raise SystemExit(2)")
    demo = json.loads(execute("-m", "scorepolicyaudit", "demo", "--json"))
    if (demo["movement"]["decision_changes"] != 2 or
            demo["replay"]["status"] != "not_checked" or
            demo["contrast"]["status"] != "not_applicable"):
        raise RuntimeError("Unexpected standalone demo")
    checks = json.loads(execute(root / "examples" / "verify_install.py"))
    if checks["status"] != "PASS" or checks["total"] != checks["passed"] or checks["total"] != 40:
        raise RuntimeError("Unexpected installation result")
    output = execute("-m", "unittest", "discover", "-s", "tests", "-t", ".", cwd=root)
    count = re.search(r"Ran (\d+) tests? in ", output)
    if not count or int(count.group(1)) != 197 or output.strip().splitlines()[-1] != "OK":
        raise RuntimeError("Unexpected unit test count or skipped checks. " + output[-380:])
    return dict(platform=platform.system(), machine=platform.machine(), python=platform.python_version(),
                wheel_sha256=PIN, demo="ok", replay_demo=demo["replay"]["status"], pip_check="passed",
                installation_checks=checks["passed"], tests=int(count.group(1)), failed=0, skipped=0)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="spa-clean-") as work:
        report = run(Path.cwd(), Path(work))
        print(json.dumps(report, sort_keys=True))
