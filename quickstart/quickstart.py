# SPDX-License-Identifier: MIT
"""Offline first run for the unchanged ScorePolicyAudit 1.0.0 wheel."""
import sys


def isolated():
    if sys.version_info < (3, 11):
        print("Python 3.11 or newer is required. Try py -3.11 or python3.11.", file=sys.stderr)
        return 2
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.utf8_mode
            and sys.dont_write_bytecode):
        import subprocess
        return subprocess.call([sys.executable, "-I", "-S", "-B", "-X", "utf8",
                                __file__, *sys.argv[1:]])
    return None


if __name__ == "__main__":
    code = isolated()
    if code is not None:
        sys.exit(code)

import argparse
import hashlib
import io
from pathlib import Path
import tempfile
import zipfile

HOME = Path(__file__).resolve().parent
WHEEL = "scorepolicyaudit-1.0.0-py3-none-any.whl"
DIGEST = "d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d"


class Stop(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def load_engine(sandbox):
    wheel = HOME / "archives" / WHEEL
    if not wheel.is_file() and HOME.name == "quickstart" and (HOME.parent / "pyproject.toml").is_file():
        # In the validation checkout the same public wheel already exists at repository root.
        wheel = HOME.parent / "archives" / WHEEL
    if not wheel.is_file():
        raise Stop("Missing wheel. Extract the whole QuickStart ZIP, including archives/.")
    if wheel.stat().st_size != 82015:
        raise Stop("Wheel length mismatch. Get a fresh v1.0.0 bundle and check its SHA-256.")
    data = wheel.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise Stop("Wheel SHA-256 mismatch. Use the original v1.0.0 wheel from the release.")
    # Extract exactly the bytes that passed the pinned digest check.
    with zipfile.ZipFile(io.BytesIO(data)) as wheel_zip:
        wheel_zip.extractall(sandbox)
    sys.path.insert(0, str(sandbox))
    import scorepolicyaudit as spa
    if (spa.__version__ != "1.0.0" or
            Path(spa.__file__).resolve().parent != sandbox.resolve() / "scorepolicyaudit"):
        raise Stop("Unexpected engine location or version. Extract a clean copy.")
    sample = sandbox / "scorepolicyaudit" / "samples"
    for name in ["alpha", "beta"]:
        spa.load_scores(sample / name)
        spa.load_labels(sample / name)
    return spa, sample


def args_from_cli():
    p = argparse.ArgumentParser(prog="quickstart.py", allow_abbrev=False,
                                description="Run a local audit with the bundled wheel, offline.")
    p.add_argument("--output", type=Path, metavar="DIRECTORY",
                   help="Parent for a new result folder. Defaults to results/ beside this file.")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path, metavar="RESULT",
                      help="Check a completed result and replay every run without changing it.")
    mode.add_argument("--check", action="store_true",
                   help="Check Python, the bundled wheel, samples and write access, then stop.")
    mode.add_argument("--pair", type=Path, nargs=2, metavar=("LEFT", "RIGHT"),
                      help="Compare two local folders prepared from templates/.")
    p.add_argument("--cutoff", help="Shared manual score threshold for --pair.")
    p.add_argument("--reason", help="Reason for that threshold. Do not put personal data here.")
    p.add_argument("--allow", choices=("model", "scores"), nargs="+",
                   help="Explicitly permit scores or model scores for --pair.")
    args = p.parse_args()
    if args.pair is None:
        if any(x is not None for x in (args.cutoff, args.reason, args.allow)):
            p.error("--cutoff, --reason and --allow require --pair LEFT RIGHT.")
    else:
        if args.output is None or args.cutoff is None or not (args.reason or "").strip():
            p.error("--pair requires --cutoff, --reason and an explicit private --output directory.")
        if not args.allow or "scores" not in args.allow or len(set(args.allow)) != len(args.allow):
            p.error("Declare --allow scores or --allow model scores exactly once.")
    if args.verify is not None and args.output is not None:
        p.error("--verify reads a saved folder. Omit --output.")
    if args.output is None:
        args.output = HOME / "results"
    return args


def main():
    args = args_from_cli()
    try:
        if args.verify is not None:
            print("Checking the wheel, saved files and original inputs...", flush=True)
            with tempfile.TemporaryDirectory() as scratch:
                spa, sample = load_engine(Path(scratch))
                sys.path.append(str(HOME))
                import audit_flow
                return audit_flow.verify(spa, args.verify, Stop, DIGEST, sample)
        if args.pair is not None:
            inputs = [path.resolve() for path in args.pair]
            if inputs[0] == inputs[1]:
                raise Stop("Choose two distinct input directories for --pair.")
            for side, path in zip(("Left", "Right"), inputs):
                if not path.is_dir():
                    raise Stop(side + " input directory is missing. Check --pair LEFT RIGHT.")
                if args.output.resolve().is_relative_to(path):
                    raise Stop("Choose an --output directory outside the input folders.")
                if (path / "manifest.json").exists():
                    raise Stop("Existing manifest detected. Use the package API for registered data.")
        if args.output.exists() and not args.output.is_dir():
            raise Stop("Output points to a file. Choose a writable directory with --output.")
        base = args.output.resolve()
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base, prefix=".engine-") as scratch:
            spa, sample = load_engine(Path(scratch))
            print("ScorePolicyAudit 1.0.0   |   Python " + sys.version.split()[0])
            print(("[1/8] " if not args.check else "") +
                  "Python, wheel digest, samples and output folder verified.", flush=True)
            if args.check:
                print("CHECK PASSED. No audit was run.")
                return 0
            try:
                return perform(args, base, spa, sample)
            except spa.AuditError as exc:
                from errors import explain
                raise Stop(explain(exc)) from exc
    except Stop as err:
        print("STOP  " + str(err), file=sys.stderr)
        return err.code
    except (PermissionError, FileExistsError, NotADirectoryError):
        print("STOP  Check read access. Choose a writable folder with --output.", file=sys.stderr)
        return 2
    except FileNotFoundError:
        print("STOP  Missing file. Check the input, result or extraction directory.", file=sys.stderr)
        return 2
    except OSError as err:
        print(f"STOP  File operation failed ({err.errno}). Check paths, space and permissions.",
              file=sys.stderr)
        return 2
    except (ImportError, zipfile.BadZipFile):
        print("STOP  Cannot load a required file. Extract the complete bundle again.", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted. Existing completed runs are unchanged.", file=sys.stderr)
        return 130
    except Exception as err:
        print("STOP  Unexpected " + type(err).__name__ +
              ". Retry with a clean bundle and synthetic inputs.", file=sys.stderr)
        return 1


def command_for_check(folder):
    argv = [sys.executable, str(HOME / "quickstart.py"), "--verify", str(folder)]
    if sys.platform == "win32":
        return "PowerShell  & " + " ".join("'" + a.replace("'", "''") + "'" for a in argv)
    import shlex
    return "Terminal  " + shlex.join(argv)


def perform(args, base, spa, sample):
    import datetime
    import secrets
    import os
    sys.path.append(str(HOME))
    import audit_flow
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    dest = base / ("audit-" + stamp + "-" + secrets.token_hex(4))
    with tempfile.TemporaryDirectory(dir=base, prefix=".working-") as tmp:
        partial = Path(tmp) / "audit"
        partial.mkdir(mode=0o700)
        job = audit_flow.Audit(spa, partial, sample, Stop, DIGEST)
        if args.pair is not None:
            job.setup_pair(args)
        job.run()
        if dest.exists():
            raise Stop("A result with this name already exists. Please run again.")
        os.rename(partial, dest)
    print("[8/8] PASS. Saved the completed audit. Original inputs replayed on both sides.")
    print("Results:", dest)
    print("Open:", dest / "summary.html")
    print("Recheck this result in a terminal")
    print(command_for_check(dest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
