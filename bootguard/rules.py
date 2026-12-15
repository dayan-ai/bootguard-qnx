"""Policy loading and policy checks for BootGuard.

Only declared policy checks are evaluated. Each check is evaluated on the
baseline and on the candidate; the candidate result decides pass/fail/unknown,
and the baseline result supplies the removal anchor and flags pre-existing
violations. Absence is only reported as a failure when nothing in the
candidate (includes, computed destinations, unsupported lines, duplicates)
could make it ambiguous; otherwise the result is "unknown".
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .parser import VAR_PATTERN, Block, Buildfile, Entry, InputError, Step, has_variable, normalize_command

POLICY_SCHEMA = "bootguard-policy/1"
MAX_POLICY_BYTES = 256 * 1024
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SECTIONS = {
    "required_targets": ("required-target", {"path"}, {"why"}),
    "required_links": ("required-link", {"path"}, {"to", "why"}),
    "required_steps": ("required-step", {"match"}, {"script", "why"}),
    "ordering": ("ordering", {"before", "after"}, {"script", "why"}),
}
SEVERITY = {"fail": "error", "unknown": "warning", "pass": "info"}


class PolicyError(ValueError):
    """The policy file is missing, unreadable or does not match the schema."""


@dataclass(frozen=True)
class Check:
    id: str
    rule: str
    params: tuple[tuple[str, str], ...]

    def get(self, key: str) -> str | None:
        return dict(self.params).get(key)


@dataclass(frozen=True)
class Policy:
    name: str
    sha256: str
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class Evidence:
    file: str
    line: int
    text: str
    note: str


@dataclass(frozen=True)
class Outcome:
    result: str
    evidence: tuple[Evidence, ...]
    detail: str
    value: str | None = None


@dataclass(frozen=True)
class Finding:
    id: str
    rule: str
    subject: str
    result: str
    severity: str
    detail: str
    baseline_result: str
    baseline: tuple[Evidence, ...]
    candidate: tuple[Evidence, ...]
    next_check: str
    why: str


# ---------------------------------------------------------------- policy

def load_policy(path: Path, display_name: str) -> Policy:
    try:
        if not path.is_file():
            raise PolicyError(f"{display_name}: not a regular file")
        data = path.read_bytes()
    except OSError as exc:
        raise PolicyError(f"{display_name}: cannot read ({exc.strerror})") from exc
    if len(data) > MAX_POLICY_BYTES:
        raise PolicyError(f"{display_name}: exceeds the {MAX_POLICY_BYTES}-byte limit")
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PolicyError(f"{display_name}: invalid JSON ({exc})") from exc
    try:
        return parse_policy(obj, hashlib.sha256(data).hexdigest())
    except PolicyError as exc:
        raise PolicyError(f"{display_name}: {exc}") from exc


def parse_policy(obj: object, sha256: str = "") -> Policy:
    if not isinstance(obj, dict):
        raise PolicyError("policy must be a JSON object")
    allowed = {"schema", "name", "description", *_SECTIONS}
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise PolicyError(f"unknown policy keys: {', '.join(unknown)}")
    if obj.get("schema") != POLICY_SCHEMA:
        raise PolicyError(f"policy 'schema' must be {POLICY_SCHEMA!r}")
    checks: list[Check] = []
    for section, (rule, required, optional) in _SECTIONS.items():
        items = obj.get(section, [])
        if not isinstance(items, list):
            raise PolicyError(f"'{section}' must be a list")
        checks.extend(_parse_check(section, rule, item, required, optional) for item in items)
    ids = [c.id for c in checks]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise PolicyError(f"duplicate check ids: {', '.join(duplicates)}")
    if not checks:
        raise PolicyError("policy declares no checks")
    name = obj.get("name", "unnamed policy")
    if not isinstance(name, str):
        raise PolicyError("'name' must be a string")
    return Policy(name=name, sha256=sha256, checks=tuple(checks))


def _parse_check(section: str, rule: str, item: object, required: set, optional: set) -> Check:
    if not isinstance(item, dict):
        raise PolicyError(f"'{section}' entries must be objects")
    check_id = item.get("id")
    if not isinstance(check_id, str) or not _ID.match(check_id):
        raise PolicyError(f"'{section}' entry needs an 'id' of 1-64 characters [A-Za-z0-9_.-]")
    extra = sorted(set(item) - required - optional - {"id"})
    missing = sorted(required - set(item))
    if extra or missing:
        raise PolicyError(f"{check_id}: missing {missing or '-'}, unexpected {extra or '-'}")
    params = {}
    for key in sorted(required | optional):
        if key not in item:
            continue
        value = item[key]
        if not isinstance(value, str) or not value.strip():
            raise PolicyError(f"{check_id}: '{key}' must be a non-empty string")
        params[key] = value.strip()
    for key in ("path", "to"):
        if key in params and not params[key].startswith("/"):
            raise PolicyError(f"{check_id}: '{key}' must be an absolute target path")
    return Check(id=check_id, rule=rule, params=tuple(sorted(params.items())))


# ---------------------------------------------------------------- evaluation

def evaluate(policy: Policy, baseline: Buildfile, candidate: Buildfile) -> tuple[Finding, ...]:
    findings = [_evaluate_check(check, baseline, candidate) for check in policy.checks]
    return tuple(sorted(findings, key=lambda f: f.id))


def _evaluate_check(check: Check, baseline: Buildfile, candidate: Buildfile) -> Finding:
    if check.rule == "required-target":
        subject = check.get("path")
        base, cand = (_eval_target(doc, subject) for doc in (baseline, candidate))
    elif check.rule == "required-link":
        subject = check.get("path")
        base, cand = _eval_link_pair(check, baseline, candidate)
    elif check.rule == "required-step":
        subject = f"{check.get('script') or '[+script]'}: {check.get('match')}"
        base, cand = (_eval_step(doc, check) for doc in (baseline, candidate))
    else:
        subject = f"{check.get('script') or '[+script]'}: '{check.get('after')}' after '{check.get('before')}'"
        base, cand = (_eval_order(doc, check) for doc in (baseline, candidate))
    detail = cand.detail
    if cand.result == "fail" and base.result == "fail":
        detail += " Also fails in the baseline (pre-existing, not introduced by the candidate)."
    return Finding(
        id=check.id, rule=check.rule, subject=subject, result=cand.result, severity=SEVERITY[cand.result],
        detail=detail, baseline_result=base.result, baseline=base.evidence, candidate=cand.evidence,
        next_check=_next_check(check, cand.result), why=check.get("why") or "",
    )


def _evidence(doc: Buildfile, line: int, text: str, note: str) -> Evidence:
    return Evidence(file=doc.name, line=line, text=text, note=note)


def _absence(doc: Buildfile, path: str, what: str) -> Outcome:
    doubts = absence_doubts(doc, path)
    if doubts:
        return Outcome("unknown", (), f"{what} not found explicitly, but " + "; ".join(doubts) + ".")
    return Outcome("fail", (), f"{what} is not defined.")


def absence_doubts(doc: Buildfile, path: str) -> list[str]:
    """Reasons why an explicit absence of `path` cannot be proven."""
    doubts = []
    if doc.has_includes():
        doubts.append("the buildfile uses [+include] and included buildfiles are not read")
    for entry in doc.entries:
        if entry.unresolved and _could_expand_to(entry.target, path):
            doubts.append(f"computed destination '{entry.raw_target}' (line {entry.line}) could resolve to it")
    base = PurePosixPath(path).name
    for issue in doc.issues:
        if issue.code in ("unsupported-line", "preprocessor") and base and base in issue.text:
            doubts.append(f"unsupported line {issue.line} mentions '{base}'")
    return doubts


def _could_expand_to(pattern: str, path: str) -> bool:
    parts = VAR_PATTERN.split(pattern)
    regex = ".*".join(re.escape(part) for part in parts)
    return re.fullmatch(regex, path) is not None


def _duplicate(doc: Buildfile, hits: tuple[Entry, ...], path: str) -> Outcome:
    lines = ", ".join(str(e.line) for e in hits)
    evidence = tuple(_evidence(doc, e.line, e.text, "duplicate destination") for e in hits)
    return Outcome("unknown", evidence, f"{path} is defined {len(hits)} times (lines {lines}); "
                                        "which entry mkifs keeps is not modeled.")


def _eval_target(doc: Buildfile, path: str) -> Outcome:
    hits = doc.entries_at(path)
    if len(hits) > 1:
        return _duplicate(doc, hits, path)
    if not hits:
        return _absence(doc, path, f"Required target {path}")
    entry = hits[0]
    return Outcome("pass", (_evidence(doc, entry.line, entry.text, f"{entry.kind} entry"),),
                   f"{path} is present ({entry.kind}).", entry.source)


def _eval_link(doc: Buildfile, path: str) -> Outcome:
    hits = doc.entries_at(path)
    if len(hits) > 1:
        return _duplicate(doc, hits, path)
    if not hits:
        return _absence(doc, path, f"Required link {path}")
    entry = hits[0]
    evidence = (_evidence(doc, entry.line, entry.text, f"{entry.kind} entry"),)
    if entry.kind != "link":
        return Outcome("fail", evidence, f"{path} is a {entry.kind} entry, not a [type=link].")
    if has_variable(entry.source):
        return Outcome("unknown", evidence, f"{path} links to a computed value '{entry.source}'.", entry.source)
    return Outcome("pass", evidence, f"{path} -> {entry.source}", entry.source)


def _eval_link_pair(check: Check, baseline: Buildfile, candidate: Buildfile) -> tuple[Outcome, Outcome]:
    path = check.get("path")
    base, cand = _eval_link(baseline, path), _eval_link(candidate, path)
    declared = check.get("to")
    expected = declared or (base.value if base.result == "pass" else None)
    base = _compare_link(base, declared, "policy") if declared else base
    if cand.result != "pass":
        return base, cand
    if expected is None:
        return base, Outcome("unknown", cand.evidence, f"{path} -> {cand.value}, but no expected target is known: "
                                                       "add 'to' to the policy or define the link in the baseline.")
    source = "policy" if declared else "baseline"
    return base, _compare_link(cand, expected, source)


def _compare_link(outcome: Outcome, expected: str, source: str) -> Outcome:
    if outcome.result != "pass" or outcome.value == expected:
        return outcome
    return Outcome("fail", outcome.evidence,
                   f"Link retargeted: expected -> {expected} ({source}), found -> {outcome.value}.", outcome.value)


def _find_block(doc: Buildfile, script: str | None) -> tuple[Block | None, Outcome | None]:
    if script:
        blocks = [b for b in doc.blocks if b.name == script and b.kind in ("script", "bootstrap")]
        label = f"block '{script}'"
    else:
        blocks = [b for b in doc.blocks if b.kind == "script"]
        label = "a [+script] block"
    if len(blocks) > 1:
        lines = ", ".join(str(b.line) for b in blocks)
        return None, Outcome("unknown", (), f"{len(blocks)} candidates for {label} (lines {lines}).")
    if not blocks:
        if doc.has_includes():
            return None, Outcome("unknown", (), f"No {label} found; [+include] files are not read.")
        return None, Outcome("fail", (), f"No {label} found.")
    return blocks[0], None


def _block_doubts(doc: Buildfile, block: Block) -> list[str]:
    return [f"line {i.line}: {i.message}" for i in doc.issues
            if block.line <= i.line <= block.end_line and i.code in ("unescaped-brace", "include")]


def _first_match(block: Block, selector: str) -> Step | None:
    wanted = normalize_command(selector)
    for step in block.steps:
        if step.command == wanted or step.command.startswith(wanted + " "):
            return step
    return None


def _missing_step(doc: Buildfile, block: Block, selector: str) -> Outcome:
    doubts = _block_doubts(doc, block)
    where = f"'{block.name}' (lines {block.line}-{block.end_line})"
    if doubts:
        return Outcome("unknown", (), f"No step matching '{selector}' in {where}, but " + "; ".join(doubts) + ".")
    return Outcome("fail", (), f"No step matching '{selector}' in {where}.")


def _eval_step(doc: Buildfile, check: Check) -> Outcome:
    block, problem = _find_block(doc, check.get("script"))
    if problem:
        return problem
    step = _first_match(block, check.get("match"))
    if step is None:
        return _missing_step(doc, block, check.get("match"))
    return Outcome("pass", (_evidence(doc, step.line, step.text, "matching step"),),
                   f"Step '{check.get('match')}' is present in '{block.name}'.")


def _eval_order(doc: Buildfile, check: Check) -> Outcome:
    block, problem = _find_block(doc, check.get("script"))
    if problem:
        return problem
    before, after = check.get("before"), check.get("after")
    first_before, first_after = _first_match(block, before), _first_match(block, after)
    if first_before is None:
        return _missing_step(doc, block, before)
    if first_after is None:
        return _missing_step(doc, block, after)
    evidence = (_evidence(doc, first_before.line, first_before.text, f"'{before}' (must run first)"),
                _evidence(doc, first_after.line, first_after.text, f"'{after}' (must run after)"))
    if first_after.line > first_before.line:
        return Outcome("pass", evidence, f"'{after}' (line {first_after.line}) runs after "
                                         f"'{before}' (line {first_before.line}).")
    return Outcome("fail", evidence, f"Ordering violated: '{after}' (line {first_after.line}) runs before "
                                     f"'{before}' (line {first_before.line}).")


def _next_check(check: Check, result: str) -> str:
    if result == "pass":
        return "No action needed for this check."
    if result == "unknown":
        return ("Resolve the ambiguity by hand (expand the variable, read the included file or remove the "
                "duplicate), then rerun BootGuard; confirm in the built image listing (dumpifs).")
    rule = check.rule
    if rule == "required-target":
        return (f"Restore the entry for {check.get('path')} or update the policy if the removal is intended; "
                "after mkifs, confirm it appears in the dumpifs listing.")
    if rule == "required-link":
        return (f"Restore the [type=link] entry for {check.get('path')} or update the policy if the new target "
                "is intended.")
    if rule == "required-step":
        return f"Restore the step '{check.get('match')}' in the startup script or update the policy."
    return (f"Move '{check.get('after')}' below '{check.get('before')}' in the startup script; confirm the "
            "start order in the target boot log.")


def exit_code(findings: tuple[Finding, ...], input_errors: list[str]) -> int:
    if input_errors:
        return 2
    results = {f.result for f in findings}
    if "fail" in results:
        return 1
    if "unknown" in results:
        return 2
    return 0


__all__ = ["Check", "Evidence", "Finding", "InputError", "Policy", "PolicyError", "evaluate", "exit_code",
           "load_policy", "parse_policy"]
