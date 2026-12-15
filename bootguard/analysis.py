"""Automatic, policy-independent checks on statically identifiable QNX constructs (BG101-BG202).

BG101 dependency-removed  A [+script] step runs a program, or names an absolute image path, that the
                          baseline image provides but the candidate image no longer provides.
BG102 barrier-order       A step that ran after a `waitfor`/`reopen` synchronization point in the baseline
                          no longer runs after it in the candidate.
BG201 coverage-gap        The candidate introduces a construct BootGuard cannot evaluate statically.
BG202 duplicate           The candidate introduces a duplicate destination path.

These are inferences from the buildfile only. Filesystems mounted later, scripts inside inline
files and dynamic paths are outside their scope, so they default to warning severity.
"""
from __future__ import annotations

import shlex

from .diff import BARRIER_COMMANDS, is_barrier, pair_steps
from .parser import Block, Buildfile, Step, has_variable, normalize_command
from .rules import Finding, Policy, absence_doubts, categorize, evidence, severity_of

SCRIPT_BUILTINS = frozenset({"display_msg", "waitfor", "reopen", "procmgr_symlink"})
SHELLS = frozenset({"sh", "ksh"})
DEFAULT_SEARCH_PATH = ("/proc/boot", "/bin", "/sbin", "/usr/bin", "/usr/sbin")
COVERAGE_CODES = ("include", "preprocessor", "unresolved-target", "unsupported-line", "unescaped-brace")


def run_auto_checks(policy: Policy, baseline: Buildfile, candidate: Buildfile,
                    policy_findings: tuple[Finding, ...]) -> tuple[Finding, ...]:
    covered = _policy_coverage(policy_findings)
    findings: list[Finding] = []
    if policy.auto_level("BG101") != "off":
        findings += _dependency_findings(baseline, candidate, policy.auto_level("BG101"), covered)
    if policy.auto_level("BG102") != "off":
        findings += _barrier_findings(baseline, candidate, policy.auto_level("BG102"), covered)
    if policy.auto_level("BG201") != "off":
        findings += _issue_findings(baseline, candidate, COVERAGE_CODES, "BG201", policy.auto_level("BG201"))
    if policy.auto_level("BG202") != "off":
        findings += _issue_findings(baseline, candidate, ("duplicate-destination",), "BG202",
                                    policy.auto_level("BG202"))
    return tuple(findings)


def _policy_coverage(findings: tuple[Finding, ...]) -> set[str]:
    """Paths and candidate step lines already reported by a non-passing declared check."""
    covered: set[str] = set()
    for f in findings:
        if f.result == "pass":
            continue
        if f.rule == "required-target":
            covered.add(f.subject)
        if f.rule == "ordering":
            before, after = f.subject.split(": ", 1)[1][1:-1].split("' after '")[::-1]
            covered.update({f"before:{normalize_command(before)}", f"after:{normalize_command(after)}"})
        covered.update(f"line:{ev.line}" for ev in f.candidate)
    return covered


def _selector_covered(command: str, covered: set[str], kind: str) -> bool:
    return any(command == item[len(kind) + 1:] or command.startswith(item[len(kind) + 1:] + " ")
               for item in covered if item.startswith(kind + ":"))


def _make(rule_id: str, rule: str, fid: str, result: str, level: str, subject: str, detail: str,
          baseline: tuple, candidate: tuple, remediation: str, verify: str, why: str) -> Finding:
    return Finding(id=fid, rule_id=rule_id, rule=rule, source="auto", subject=subject, result=result,
                   severity=severity_of(result, level), category=categorize(result, level), detail=detail,
                   baseline_result="pass", baseline=baseline, candidate=candidate, remediation=remediation,
                   verify=verify, why=why)


# ---------------------------------------------------------------- BG101

def search_path(doc: Buildfile) -> tuple[str, ...]:
    for block in doc.blocks:
        for step in block.steps:
            for token in step.text.split():
                if token.startswith("PATH="):
                    dirs = tuple(d for d in token[5:].split(":") if d.startswith("/"))
                    if dirs:
                        return dirs
    return DEFAULT_SEARCH_PATH


def _split(text: str) -> list[str]:
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


def step_references(step: Step) -> tuple[list[str], list[str]]:
    """Programs run by a step (including `sh -c "<cmd>"`) and absolute image paths it names."""
    tokens = _split(step.command)
    if not tokens or tokens[0] in SCRIPT_BUILTINS:
        return [], []
    programs, args = [tokens[0]], tokens[1:]
    if tokens[0] in SHELLS and len(tokens) >= 3 and tokens[1] == "-c":
        inner = _split(tokens[2])
        programs += inner[:1]
        args = inner[1:]
    paths = [a.rstrip(";&") for a in args if a.startswith("/") and not has_variable(a)]
    return [p for p in programs if not has_variable(p)], paths


def resolve_program(doc: Buildfile, program: str, dirs: tuple[str, ...]) -> str | None:
    if program.startswith("/"):
        return program if doc.entries_at(program) else None
    if "/" in program:
        return None
    return next((f"{d.rstrip('/')}/{program}" for d in dirs if doc.entries_at(f"{d.rstrip('/')}/{program}")), None)


def _dependency_findings(baseline: Buildfile, candidate: Buildfile, level: str, covered: set[str]) -> list[Finding]:
    base_dirs, cand_dirs = search_path(baseline), search_path(candidate)
    findings: dict[str, Finding] = {}
    for block in candidate.blocks:
        if block.kind != "script":
            continue
        for step in block.steps:
            programs, paths = step_references(step)
            needed = [(p, resolve_program(baseline, p, base_dirs), resolve_program(candidate, p, cand_dirs))
                      for p in programs]
            needed += [(p, p if baseline.entries_at(p) else None, p if candidate.entries_at(p) else None)
                       for p in paths]
            for name, base_path, cand_path in needed:
                if base_path is None or cand_path is not None or base_path in covered or base_path in findings:
                    continue
                findings[base_path] = _dependency_finding(baseline, candidate, block, step, name, base_path, level)
    return list(findings.values())


def _dependency_finding(baseline: Buildfile, candidate: Buildfile, block: Block, step: Step, name: str,
                        path: str, level: str) -> Finding:
    entry = baseline.entries_at(path)[0]
    doubts = absence_doubts(candidate, path)
    result = "unknown" if doubts else "fail"
    detail = (f"Startup step '{step.command}' (candidate line {step.line}) uses {path}, which the baseline image "
              f"provides (baseline line {entry.line}) but the candidate image no longer defines.")
    if doubts:
        detail += " Not proven: " + "; ".join(doubts) + "."
    return _make("BG101", "dependency-removed", f"BG101:{path}", result, level,
                 f"{block.name} line {step.line}: '{name}' needs {path}", detail,
                 (evidence(baseline, entry.line, entry.text, "baseline provides the dependency"),),
                 (evidence(candidate, step.line, step.text, "step that still uses it"),),
                 f"Restore baseline line {entry.line}: `{entry.text.strip()}`, or remove/replace the step at "
                 f"candidate line {step.line}.",
                 "Rerun BootGuard; after mkifs confirm the path with dumpifs and check the step in the boot log.",
                 "Inferred from the startup script; a filesystem mounted later could still provide the path.")


# ---------------------------------------------------------------- BG102

def _barrier_key(step: Step) -> str:
    return " ".join(step.command.split()[:2])


def _barriers_before(steps: tuple[Step, ...], index: int) -> dict[str, Step]:
    return {_barrier_key(s): s for s in steps[:index] if is_barrier(s)}


def _barrier_findings(baseline: Buildfile, candidate: Buildfile, level: str, covered: set[str]) -> list[Finding]:
    base = {b.name: b for b in baseline.blocks if b.kind == "script"}
    findings = []
    for block in candidate.blocks:
        old_block = base.get(block.name)
        if block.kind != "script" or old_block is None:
            continue
        cand_keys = {_barrier_key(s) for s in block.steps if is_barrier(s)}
        findings += _removed_barriers(baseline, block, old_block, cand_keys, level, covered)
        mapping, _ = pair_steps(old_block.steps, block.steps)
        for i, j in sorted(mapping.items()):
            old_step, new_step = old_block.steps[i], block.steps[j]
            if new_step.kind != "command" or new_step.command.startswith("display_msg"):
                continue
            lost = sorted((set(_barriers_before(old_block.steps, i)) - set(_barriers_before(block.steps, j)))
                          & cand_keys)
            if lost and f"line:{new_step.line}" not in covered and \
                    not _selector_covered(new_step.command, covered, "after"):
                findings.append(_barrier_finding(baseline, candidate, block, old_block, i, new_step, lost, level))
    return findings


def _removed_barriers(baseline: Buildfile, block: Block, old_block: Block, cand_keys: set[str], level: str,
                      covered: set[str]) -> list[Finding]:
    """A synchronization point that disappeared is reported once, not once per later step."""
    findings, seen = [], set()
    for index, step in enumerate(old_block.steps):
        key = _barrier_key(step) if is_barrier(step) else None
        if key is None or key in cand_keys or key in seen or _selector_covered(step.command, covered, "before"):
            continue
        seen.add(key)
        later = [s for s in old_block.steps[index + 1:] if s.kind == "command"]
        findings.append(_make(
            "BG102", "barrier-order", f"BG102:{block.name}:removed:{key}", "fail", level,
            f"{block.name}: synchronization point '{key}' removed",
            f"'{step.command}' (baseline line {step.line}) is no longer in the candidate script; {len(later)} later "
            "step(s) that waited for it in the baseline now start without that guarantee.",
            (evidence(baseline, step.line, step.text, "removed synchronization point"),), (),
            f"Restore baseline line {step.line}: `{step.text.strip()}`, or confirm that no later step needs it.",
            "Confirm in the target boot log that later steps find the device they need.",
            f"{'/'.join(BARRIER_COMMANDS)} block until a path exists; steps after them may depend on it."))
    return findings


def _barrier_finding(baseline: Buildfile, candidate: Buildfile, block: Block, old_block: Block, index: int,
                     new_step: Step, lost: list[str], level: str) -> Finding:
    old_step = old_block.steps[index]
    old_barriers = _barriers_before(old_block.steps, index)
    cand_barriers = {_barrier_key(s): s for s in block.steps if is_barrier(s)}
    parts, base_ev, cand_ev = [], [evidence(baseline, old_step.line, old_step.text, "baseline position")], []
    for key in lost:
        barrier = old_barriers[key]
        base_ev.append(evidence(baseline, barrier.line, barrier.text, "synchronization point"))
        now = cand_barriers.get(key)
        if now is None:
            parts.append(f"'{key}' (baseline line {barrier.line}) was removed")
        else:
            parts.append(f"'{key}' now comes later (candidate line {now.line})")
            cand_ev.append(evidence(candidate, now.line, now.text, "synchronization point"))
    cand_ev.insert(0, evidence(candidate, new_step.line, new_step.text, "candidate position"))
    detail = (f"In the baseline, '{new_step.command}' (line {old_step.line}) ran after {', '.join(lost)}. "
              f"In the candidate it runs at line {new_step.line}, but " + "; ".join(parts) + ".")
    return _make("BG102", "barrier-order", f"BG102:{block.name}:{new_step.command}", "fail", level,
                 f"{block.name}: '{new_step.command}' no longer after {', '.join(lost)}", detail,
                 tuple(base_ev), tuple(cand_ev),
                 f"Move '{new_step.command}' (candidate line {new_step.line}) back below {', '.join(lost)}, or "
                 "set auto_checks.BG102 to 'off' if the new order is intended.",
                 "Confirm the device exists before the step runs in the target boot log.",
                 f"{'/'.join(BARRIER_COMMANDS)} block until a path exists; steps after them may depend on it.")


# ---------------------------------------------------------------- BG201 / BG202

def _issue_findings(baseline: Buildfile, candidate: Buildfile, codes: tuple[str, ...], rule_id: str,
                    level: str) -> list[Finding]:
    known = {(i.code, i.text.strip()) for i in baseline.issues}
    findings = []
    for issue in candidate.issues:
        if issue.code not in codes or (issue.code, issue.text.strip()) in known:
            continue
        duplicate = rule_id == "BG202"
        findings.append(_make(
            rule_id, "duplicate-destination" if duplicate else "coverage-gap", f"{rule_id}:{issue.code}:{issue.line}",
            "fail" if duplicate else "unknown", level, f"line {issue.line}: {issue.code}",
            f"New in the candidate: {issue.message}.", (),
            (evidence(candidate, issue.line, issue.text, issue.code),),
            "Remove the duplicate entry (or mark the intended one with +dupignore)." if duplicate else
            "Replace the construct with literal, statically checkable syntax, or review it by hand.",
            "Rerun BootGuard; after mkifs inspect the image listing (dumpifs).",
            "mkifs rejects duplicate destinations unless +dupignore applies." if duplicate else
            "BootGuard cannot evaluate this construct, so related checks cannot be proven."))
    return findings
