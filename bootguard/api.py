"""Single analysis entry point shared by the CLI and the in-browser showcase (Pyodide).

Both paths call `analyze_bytes`, so the browser runs exactly the same engine as the CLI.
"""
from __future__ import annotations

from .analysis import run_auto_checks
from .diff import semantic_diff, startup_map
from .parser import Buildfile, InputError, parse_bytes
from .report import build_report
from .rules import Policy, PolicyError, evaluate, exit_code, policy_from_bytes, sort_findings


def _buildfile(data: bytes | None, name: str, errors: list[str]) -> Buildfile | None:
    if data is None:
        return None
    try:
        doc = parse_bytes(bytes(data), name)
    except InputError as exc:
        errors.append(str(exc))
        return None
    errors.extend(f"{name}:{e.line}: {e.message}" for e in doc.errors)
    return doc


def _policy(data: bytes | None, name: str, errors: list[str]) -> Policy | None:
    if data is None:
        return None
    try:
        return policy_from_bytes(bytes(data), name)
    except PolicyError as exc:
        errors.append(str(exc))
        return None


def analyze_docs(baseline: Buildfile | None, candidate: Buildfile | None, policy: Policy | None, policy_name: str,
                 errors: list[str], strict: bool = False) -> dict:
    findings, changes, startup = (), (), []
    if not errors and baseline and candidate and policy:
        declared = evaluate(policy, baseline, candidate)
        findings = sort_findings(declared + run_auto_checks(policy, baseline, candidate, declared))
        changes = semantic_diff(baseline, candidate)
        startup = startup_map(baseline, candidate)
    code = exit_code(findings, errors, strict)
    return build_report(baseline, candidate, policy, policy_name, findings, changes, errors, code, strict, startup)


def analyze_bytes(baseline: bytes | None, candidate: bytes | None, policy: bytes | None,
                  names: tuple[str, str, str] = ("baseline.build", "candidate.build", "policy.json"),
                  strict: bool = False, errors: list[str] | None = None) -> dict:
    errors = list(errors or [])
    base_doc = _buildfile(baseline, names[0], errors)
    cand_doc = _buildfile(candidate, names[1], errors)
    pol = _policy(policy, names[2], errors)
    return analyze_docs(base_doc, cand_doc, pol, names[2], errors, strict)
