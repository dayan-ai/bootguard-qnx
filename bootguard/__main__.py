"""Command line entry point: `py -3 -m bootguard compare ...` and `py -3 -m bootguard inspect ...`.

Exit codes: 0 = every policy check passed; 1 = at least one proven violation;
2 = invalid input, or a required check is unknown and no violation is proven.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path, PurePath

from . import __version__
from .diff import semantic_diff
from .parser import Buildfile, InputError, load_buildfile
from .report import build_report, console_lines, describe_input, write_reports
from .rules import Policy, PolicyError, evaluate, exit_code, load_policy


def display_name(arg: str) -> str:
    """Name shown in reports: relative paths as given (POSIX separators), absolute paths reduced to the name."""
    path = PurePath(arg)
    return path.name if path.is_absolute() else path.as_posix()


def _load_doc(arg: str, errors: list[str]) -> Buildfile | None:
    name = display_name(arg)
    try:
        doc = load_buildfile(Path(arg), name)
    except InputError as exc:
        errors.append(str(exc))
        return None
    errors.extend(f"{name}:{e.line}: {e.message}" for e in doc.errors)
    return doc


def _load_policy(arg: str, errors: list[str]) -> Policy | None:
    try:
        return load_policy(Path(arg), display_name(arg))
    except PolicyError as exc:
        errors.append(str(exc))
        return None


def run_compare(args: argparse.Namespace) -> int:
    errors: list[str] = []
    baseline = _load_doc(args.baseline, errors)
    candidate = _load_doc(args.candidate, errors)
    policy = _load_policy(args.policy, errors)
    findings, changes = (), ()
    if not errors:
        findings = evaluate(policy, baseline, candidate)
        changes = semantic_diff(baseline, candidate)
    code = exit_code(findings, errors)
    report = build_report(baseline, candidate, policy, display_name(args.policy), findings, changes, errors, code)
    try:
        write_reports(report, Path(args.out), args.triage_packet)
    except OSError as exc:
        print(f"BootGuard ERROR: cannot write reports to {display_name(args.out)} ({exc.strerror})")
        return 2
    for line in console_lines(report, display_name(args.out)):
        print(line)
    return code


def run_inspect(args: argparse.Namespace) -> int:
    errors: list[str] = []
    doc = _load_doc(args.buildfile, errors)
    if doc is None:
        print(f"BootGuard ERROR: {errors[0]}")
        return 2
    info = describe_input(doc)
    print(f"{info['name']} sha256={info['sha256']} lines={info['lines']} entries={info['entries']} "
          f"links={info['links']} blocks={info['blocks']} script_steps={info['script_steps']} "
          f"issues={len(info['issues'])} errors={len(info['errors'])}")
    for item in info["errors"] + info["issues"]:
        print(f"  line {item['line']}: {item['code']}: {item['message']}")
    if args.steps:
        for block in doc.blocks:
            for step in block.steps:
                print(f"  {block.kind} '{block.name}' line {step.line}: {step.command}")
    return 2 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bootguard", description="Policy-driven regression checks for QNX SDP 8.0 "
                                     "mkifs buildfiles (static analysis only; no boot guarantee).")
    parser.add_argument("--version", action="version", version=f"BootGuard {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    compare = sub.add_parser("compare", help="compare a baseline and a candidate buildfile under a JSON policy")
    compare.add_argument("--baseline", required=True, help="known-good buildfile")
    compare.add_argument("--candidate", required=True, help="proposed buildfile")
    compare.add_argument("--policy", required=True, help="BootGuard policy JSON")
    compare.add_argument("--out", required=True, help="directory for report.json and report.html")
    compare.add_argument("--triage-packet", action="store_true",
                         help="also write triage.md (findings and cited lines only) for review by an operator")
    compare.set_defaults(func=run_compare)
    inspect = sub.add_parser("inspect", help="show how BootGuard parses one buildfile (coverage check)")
    inspect.add_argument("buildfile")
    inspect.add_argument("--steps", action="store_true", help="list parsed bootstrap and script steps")
    inspect.set_defaults(func=run_inspect)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
