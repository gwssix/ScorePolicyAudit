# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Run a small local audit or inspect two saved runs."""
import argparse
from importlib.resources import files
import json
import sys

from . import (AuditError, apply, audit_report, check_eligibility, evaluate,
               format_report, freeze, load_labels, load_scores)


def demo():
    policy = freeze(cutoff="0.50", reason="synthetic example")

    def run(name):
        path = files("scorepolicyaudit") / "samples" / name
        return evaluate(apply(load_scores(path), policy), load_labels(path))

    return audit_report(run("alpha"), run("beta"), allow_changes=("model", "scores"))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m scorepolicyaudit")
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("demo", "check", "report"):
        p = modes.add_parser(name)
        if name != "demo":
            p.add_argument("left")
            p.add_argument("right")
            p.add_argument("--allow", nargs="+", default=[])
        if name == "report":
            p.add_argument("--inputs", nargs=2, metavar=("LEFT", "RIGHT"))
            p.add_argument("--sources", nargs=2, metavar=("LEFT", "RIGHT"),
                           help="Use - for a manual cutoff")
            p.add_argument("--metric", choices=("remaining_fn", "remaining_fp"),
                           default="remaining_fp")
            p.add_argument("--coupling", choices=("shared_rank", "independent"),
                           default="shared_rank")
            p.add_argument("--method", choices=("auto", "float64", "exact"), default="auto")
        if name != "check":
            p.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "demo":
            result = demo()
        elif args.mode == "check":
            check = check_eligibility(args.left, args.right, allow_changes=args.allow)
            print(json.dumps(check, indent=2, allow_nan=False))
            return 0 if check["eligible"] else 2
        else:
            sources = [None if v == "-" else v for v in args.sources] if args.sources else None
            result = audit_report(args.left, args.right, allow_changes=args.allow,
                                  metric=args.metric, coupling=args.coupling,
                                  probability_method=args.method, replay_inputs=args.inputs,
                                  replay_sources=sources)
    except (AuditError, OSError):
        print("Audit could not be completed. Check the run files and options.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False) if args.json else format_report(result))
    return {"ok": 0, "blocked": 2, "review": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
