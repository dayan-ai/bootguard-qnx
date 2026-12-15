"""Command line entry point: `bootguard compare ...` / `bootguard inspect ...` (or `py -3 -m bootguard`).

Exit codes: 0 = no violation (and nothing unresolved in a declared check); 1 = at least one proven
violation (with --strict: also any warning or unresolved finding); 2 = invalid input, or a declared
check is unresolved and no violation is proven.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path, PurePath

from . import __version__
from .api import analyze_bytes
from .parser import MAX_INPUT_BYTES, InputError, load_buildfile
from .report import annotation_lines, console_lines, describe_input, write_reports
from .rules import MAX_POLICY_BYTES


def display_name(arg: str) -> str:
    """Name shown in reports: relative paths as given (POSIX separators), absolute paths reduced to the name."""
    path = PurePath(arg)
    return path.name if path.is_absolute() else path.as_posix()


def _read(arg: str, limit: int, errors: list[str]) -> bytes | None:
    path = Path(arg)
    try:
        if not path.is_file():
            errors.append(f"{display_name(arg)}: not a regular file")
            return None
        if path.stat().st_size > limit:
            errors.append(f"{display_name(arg)}: exceeds the {limit}-byte limit")
            return None
        return path.read_bytes()
    except OSError as exc:
        errors.append(f"{display_name(arg)}: cannot read ({exc.strerror})")
        return None


def run_compare(args: argparse.Namespace) -> int:
    errors: list[str] = []
    data = (_read(args.baseline, MAX_INPUT_BYTES, errors), _read(args.candidate, MAX_INPUT_BYTES, errors),
            _read(args.policy, MAX_POLICY_BYTES, errors))
    names = (display_name(args.baseline), display_name(args.candidate), display_name(args.policy))
    report = analyze_bytes(*data, names=names, strict=args.strict, errors=errors)
    try:
        write_reports(report, Path(args.out), args.triage_packet)
    except OSError as exc:
        print(f"BootGuard ERROR: cannot write reports to {display_name(args.out)} ({exc.strerror})")
        return 2
    for line in console_lines(report, display_name(args.out)):
        print(line)
    if args.github_annotations:
        for line in annotation_lines(report):
            print(line)
    return report["result"]["exit_code"]


def run_inspect(args: argparse.Namespace) -> int:
    try:
        doc = load_buildfile(Path(args.buildfile), display_name(args.buildfile))
    except InputError as exc:
        print(f"BootGuard ERROR: {exc}")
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
    return 2 if doc.errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bootguard", description="Policy-driven regression checks for QNX SDP 8.0 "
                                     "mkifs buildfiles (host-based static analysis; no boot guarantee).")
    parser.add_argument("--version", action="version", version=f"BootGuard {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    compare = sub.add_parser("compare", help="compare a baseline and a candidate buildfile under a JSON policy")
    compare.add_argument("--baseline", required=True, help="known-good buildfile")
    compare.add_argument("--candidate", required=True, help="proposed buildfile")
    compare.add_argument("--policy", required=True, help="BootGuard policy JSON")
    compare.add_argument("--out", required=True, help="directory for report.json and report.html")
    compare.add_argument("--strict", action="store_true",
                         help="CI gate: warnings and unresolved findings also fail (exit 1)")
    compare.add_argument("--github-annotations", action="store_true",
                         help="also print GitHub Actions ::error/::warning annotations")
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
