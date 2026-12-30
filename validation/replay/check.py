# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Offline checks of the published synthetic examples and the compatibility reader."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
COMPAT = ROOT / "compatibility"
WHEEL = COMPAT / "wheels/reader/scorepolicyaudit-1.0.0-1replay1-py3-none-any.whl"
WHEEL_HASH = "08be1b84e0db82a59169f5e24763f858d53bf71120655dc08fb317732f690f1b"
KIT = COMPAT / "ScorePolicyAudit_1.0.0_QuickStart_Replay.zip"
KIT_HASH = "cbab44ed48a65e967a1b91991b07b03347b70e34d3e629887de5f38624f22631"
HOSTS = {
    "windows-2025": ("Windows", "x64"),
    "ubuntu-24.04": ("Linux", "x64"),
    "macos-15": ("Darwin", "arm64"),
    "macos-15-intel": ("Darwin", "x64"),
    "macos-26": ("Darwin", "arm64"),
    "macos-26-intel": ("Darwin", "x64"),
}
EXCHANGE = ROOT / "exchange"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def tree(root):
    files = {}
    for path in root.rglob("*"):
        require(not path.is_symlink(), "A synthetic handover contains a link")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = sha(path)
    require(files, "Missing handover files")
    return files


def check_host(host, version):
    system, arch = HOSTS[host]
    machine = platform.machine().lower()
    require(platform.system() == system and os.environ["RUNNER_ARCH"].lower() == arch,
            "Runner OS or architecture mismatch")
    require(machine in (("x86_64", "amd64") if arch == "x64" else ("arm64",)),
            "Python architecture mismatch")
    require(sys.implementation.name == "cpython" and
            "%d.%d" % sys.version_info[:2] == version, "Unexpected interpreter")
    detail = platform.release()
    if system == "Darwin":
        detail = platform.mac_ver()[0]
        require(detail.split(".")[0] == host.split("-")[1], "Wrong macOS version")
    elif system == "Linux":
        detail = platform.freedesktop_os_release()["VERSION_ID"]
        require(detail == "24.04", "Wrong Ubuntu version")
    return dict(host=host, system=system, release=detail, machine=machine,
                python=platform.python_version(), commit=os.environ["GITHUB_SHA"])


def run(py, *args, cwd=ROOT):
    proc = subprocess.run([py, "-IB", "-X", "utf8", *args], cwd=cwd,
                          capture_output=True, encoding="utf-8", timeout=900)
    if proc.returncode:
        print(proc.stdout[-1600:], proc.stderr[-3200:], file=sys.stderr)
        raise RuntimeError("Verification command failed: " + str(args[0]))
    return proc.stdout


def install(tmp):
    require(sha(WHEEL) == WHEEL_HASH, "Reader wheel digest mismatch")
    env = tmp / "clean"
    run(sys.executable, "-m", "venv", env, cwd=tmp)
    py = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    pip = ("-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir")
    run(py, *pip, "install", "--no-index", "--no-deps", "--no-compile", WHEEL, cwd=tmp)
    run(py, *pip, "check", cwd=tmp)
    run(py, ROOT / "tools/check_install.py")
    return py


def regression(py):
    tests = subprocess.run([py, "-IB", "-X", "utf8", "-m", "unittest", "discover",
                            "-s", "tests", "-t", "."], cwd=ROOT, capture_output=True,
                           encoding="utf-8", timeout=900)
    text = tests.stdout + tests.stderr
    require(tests.returncode == 0 and re.search(r"Ran 203 tests in ", text) and
            text.rstrip().endswith("\nOK"), "Unit tests (expected 203): " + text[-2800:])
    checks = json.loads(run(py, ROOT / "examples/verify_install.py"))
    require(checks["status"] == "PASS" and checks["passed"] == checks["total"] == 40,
            "Installed checks (expected 40)")
    return dict(tests=203, installation_checks=40, reader_sha256=WHEEL_HASH)


def quickstart(py, tmp):
    require(sha(KIT) == KIT_HASH, "QuickStart ZIP digest mismatch")
    with zipfile.ZipFile(KIT) as archive:
        require(archive.testzip() is None, "QuickStart corrupt")
        archive.extractall(tmp)
    root = tmp / "ScorePolicyAudit_QuickStart_Replay"
    require(sha(root / "archives" / WHEEL.name) == WHEEL_HASH, "QuickStart reader mismatch")
    require("CHECK PASSED" in run(py, "quickstart.py", "--check", cwd=root), "QuickStart check")
    progress = run(py, "quickstart.py", cwd=root)
    require("[8/8] PASS" in progress and all(f"[{n}/8]" in progress for n in range(1, 9)),
            "QuickStart did not complete all stages")
    folder, = (root / "results").glob("audit-*")
    original = tree(folder)
    report = load(folder / "audit.json")
    m = report["model"]
    fn = m["movement"]["threshold_errors"]["fn"]
    require(report["version"] == "1.0.0" and report["wheel_sha256"] == WHEEL_HASH
            and m["replay"]["status"] == "passed"
            and (m["movement"]["decision_changes"], fn["introduced"], fn["resolved"]) == (2, 1, 1),
            "QuickStart arithmetic or reader version mismatch")
    verified = run(py, "quickstart.py", "--verify", folder, cwd=root)
    require("6 runs" in verified and tree(folder) == original, "QuickStart verification")
    return dict(quickstart_sha256=KIT_HASH, quickstart_steps=8, quickstart_runs=6)


def verify_handover(py, folder):
    before = tree(folder)
    message = run(py, COMPAT / "compat.py", "verify-demo", folder)
    require(before == tree(folder), "Verification modified the handover")
    print(message.strip()[-650:], flush=True)
    return before


def produce(py, info):
    target = EXCHANGE / "out"
    target.mkdir(parents=True, exist_ok=False)
    folder = target / "exported"
    result = run(py, COMPAT / "compat.py", "demo", "--out", folder)
    print(result.strip()[-650:], flush=True)
    manifest = verify_handover(py, folder)
    (target / "receipt.json").write_text(
        json.dumps(dict(writer=info, files=manifest), sort_keys=True), encoding="utf-8")
    return dict(synthetic_files=len(manifest), verified_locally=True)


def receive(py, info):
    parent = EXCHANGE / "in"
    require({f.name for f in parent.iterdir()} == {"handover-" + host for host in HOSTS},
            "Expected one artifact from each platform")
    senders = []
    for sender in sorted(HOSTS):
        artifact = parent / ("handover-" + sender)
        receipt = load(artifact / "receipt.json")
        writer = receipt["writer"]
        require(writer["host"] == sender and writer["commit"] == info["commit"]
                and writer["python"].startswith("3.11."), "Unexpected handover source")
        folder = artifact / "exported"
        require(tree(folder) == receipt["files"], "Handover bytes changed in transit")
        print(f"Sender {sender} -> receiver {info['host']}", flush=True)
        verify_handover(py, folder)
        senders.append(sender)
    return dict(verified_senders=senders, same_platform=1, different_platform=5)


def main():
    mode, host, version = sys.argv[1:]
    require(mode in ("matrix", "receive"), "Use matrix or receive")
    info = check_host(host, version)
    print("PLATFORM", json.dumps(info, sort_keys=True), flush=True)
    # A Windows sandbox may put TEMP more than 120 characters below the drive.
    # Keep generated comparison filenames within the ordinary Win32 path limit.
    base = ROOT if os.name == "nt" and len(tempfile.gettempdir()) > len(str(ROOT)) else None
    with tempfile.TemporaryDirectory(prefix="spa-", dir=base) as folder:
        tmp = Path(folder).resolve()
        py = install(tmp)
        if mode == "matrix":
            result = {**regression(py), **quickstart(py, tmp), **produce(py, info)}
        else:
            result = receive(py, info)
    print("REPLAY_OK", json.dumps(dict(mode=mode, **info, **result), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
