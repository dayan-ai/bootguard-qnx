"""Policy loading and declared policy checks (BG001-BG004).

Each declared check is evaluated on the baseline and on the candidate. The candidate
result decides the outcome; the baseline result supplies removal anchors and flags
pre-existing violations. Absence is reported as a failure only when nothing in the
candidate (includes, computed destinations, unsupported lines, duplicates) could make
it ambiguous; otherwise the check is "unresolved" and can never pass.

Outcome vocabulary used throughout BootGuard:
  result   = pass | fail | unknown                (what the check observed)
  severity = error | warning | info               (how much it matters)
  category = violation | warning | unresolved | pass
             violation  = proven failure of an error-severity check
             warning    = proven failure of a warning-severity check
             unresolved = the check could not be decided statically
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .parser import VAR_PATTERN, Block, Buildfile, Entry, Step, has_variable, normalize_command

POLICY_SCHEMA = "bootguard-policy/1"
MAX_POLICY_BYTES = 256 * 1024
CONTEXT_LINES = 3
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SEVERITIES = ("error", "warning")
_SECTIONS = {
    "required_targets": ("required-target", {"path"}, {"why", "severity"}),
    "required_links": ("required-link", {"path"}, {"to", "why", "severity"}),
    "required_steps": ("required-step", {"match"}, {"script", "why", "severity"}),
    "ordering": ("ordering", {"before", "after"}, {"script", "why", "severity"}),
}
RULE_IDS = {"required-target": "BG001", "required-link": "BG002", "required-step": "BG003", "ordering": "BG004"}
AUTO_RULE_DEFAULTS = {"BG101": "warning", "BG102": "warning", "BG201": "warning", "BG202": "warning"}
CATEGORY_ORDER = {"violation": 0, "warning": 1, "unresolved": 2, "pass": 3}


class PolicyError(ValueError):
    """The policy file is missing, unreadable or does not match the schema."""


@dataclass(frozen=True)
class Check:
    id: str
    rule: str
    params: tuple[tuple[str, str], ...]

    def get(self, key: str) -> str | None:
        return dict(self.params).get(key)

    @property
    def severity(self) -> str:
        return self.get("severity") or "error"


@dataclass(frozen=True)
class Policy:
    name: str
    sha256: str
    checks: tuple[Check, ...]
    auto_checks: tuple[tuple[str, str], ...] = tuple(sorted(AUTO_RULE_DEFAULTS.items()))

    def auto_level(self, rule_id: str) -> str:
        return dict(self.auto_checks).get(rule_id, "off")


@dataclass(frozen=True)
class Evidence:
    file: str
    line: int
    text: str
    note: str
    context: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True)
class Outcome:
    result: str
    evidence: tuple[Evidence, ...]
    detail: str
    value: str | None = None


@dataclass(frozen=True)
class Finding:
    id: str
    rule_id: str
    rule: str
    source: str  # "policy" (declared) or "auto" (policy-independent analysis)
    subject: str
    result: str
    severity: str
    category: str
    detail: str
    baseline_result: str
    baseline: tuple[Evidence, ...]
    candidate: tuple[Evidence, ...]
    remediation: str
    verify: str
    why: str


def categorize(result: str, severity: str) -> str:
    if result == "pass":
        return "pass"
    if result == "unknown":
        return "unresolved"
    return "violation" if severity == "error" else "warning"


def severity_of(result: str, severity: str) -> str:
    if result == "pass":
        return "info"
    return "warning" if result == "unknown" else severity


def evidence(doc: Buildfile, line: int, text: str, note: str) -> Evidence:
    low, high = max(1, line - CONTEXT_LINES), min(len(doc.lines), line + CONTEXT_LINES)
    context = tuple((n, doc.lines[n - 1]) for n in range(low, high + 1)) if doc.lines else ()
    return Evidence(file=doc.name, line=line, text=text, note=note, context=context)


# ---------------------------------------------------------------- policy

def load_policy(path: Path, display_name: str) -> Policy:
    try:
        if not path.is_file():
            raise PolicyError(f"{display_name}: not a regular file")
        data = path.read_bytes()
    except OSError as exc:
        raise PolicyError(f"{display_name}: cannot read ({exc.strerror})") from exc
    return policy_from_bytes(data, display_name)


def policy_from_bytes(data: bytes, display_name: str) -> Policy:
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
    allowed = {"schema", "name", "description", "auto_checks", *_SECTIONS}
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
    return Policy(name=name, sha256=sha256, checks=tuple(checks), auto_checks=_parse_auto(obj.get("auto_checks", {})))


def _parse_auto(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, dict):
        raise PolicyError("'auto_checks' must be an object such as {\"BG102\": \"off\"}")
    levels = dict(AUTO_RULE_DEFAULTS)
    for rule_id, level in raw.items():
        if rule_id not in AUTO_RULE_DEFAULTS:
            raise PolicyError(f"auto_checks: unknown rule {rule_id!r}; known: {', '.join(AUTO_RULE_DEFAULTS)}")
        if level not in ("error", "warning", "off"):
            raise PolicyError(f"auto_checks.{rule_id} must be 'error', 'warning' or 'off'")
        levels[rule_id] = level
    return tuple(sorted(levels.items()))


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
    if params.get("severity", "error") not in _SEVERITIES:
        raise PolicyError(f"{check_id}: 'severity' must be 'error' or 'warning'")
    return Check(id=check_id, rule=rule, params=tuple(sorted(params.items())))


# ---------------------------------------------------------------- evaluation

def evaluate(policy: Policy, baseline: Buildfile, candidate: Buildfile) -> tuple[Finding, ...]:
    return tuple(_evaluate_check(check, baseline, candidate) for check in policy.checks)


def sort_findings(findings: list[Finding] | tuple[Finding, ...]) -> tuple[Finding, ...]:
    return tuple(sorted(findings, key=lambda f: (CATEGORY_ORDER[f.category], f.rule_id, f.id)))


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
        id=check.id, rule_id=RULE_IDS[check.rule], rule=check.rule, source="policy", subject=subject,
        result=cand.result, severity=severity_of(cand.result, check.severity),
        category=categorize(cand.result, check.severity), detail=detail, baseline_result=base.result,
        baseline=base.evidence, candidate=cand.evidence, remediation=_remediation(check, cand, base),
        verify=_verify(check, cand.result), why=check.get("why") or "",
    )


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
    found = tuple(evidence(doc, e.line, e.text, "duplicate destination") for e in hits)
    return Outcome("unknown", found, f"{path} is defined {len(hits)} times (lines {lines}); "
                                     "which entry mkifs keeps is not modeled.")


def _eval_target(doc: Buildfile, path: str) -> Outcome:
    hits = doc.entries_at(path)
    if len(hits) > 1:
        return _duplicate(doc, hits, path)
    if not hits:
        return _absence(doc, path, f"Required target {path}")
    entry = hits[0]
    return Outcome("pass", (evidence(doc, entry.line, entry.text, f"{entry.kind} entry"),),
                   f"{path} is present ({entry.kind}).", entry.source)


def _eval_link(doc: Buildfile, path: str) -> Outcome:
    hits = doc.entries_at(path)
    if len(hits) > 1:
        return _duplicate(doc, hits, path)
    if not hits:
        return _absence(doc, path, f"Required link {path}")
    entry = hits[0]
    found = (evidence(doc, entry.line, entry.text, f"{entry.kind} entry"),)
    if entry.kind != "link":
        return Outcome("fail", found, f"{path} is a {entry.kind} entry, not a [type=link].")
    if has_variable(entry.source):
        return Outcome("unknown", found, f"{path} links to a computed value '{entry.source}'.", entry.source)
    return Outcome("pass", found, f"{path} -> {entry.source}", entry.source)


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
    return base, _compare_link(cand, expected, "policy" if declared else "baseline")


def _compare_link(outcome: Outcome, expected: str, source: str) -> Outcome:
    if outcome.result != "pass" or outcome.value == expected:
        return outcome
    return Outcome("fail", outcome.evidence,
                   f"Link retargeted: expected -> {expected} ({source}), found -> {outcome.value}.", expected)


def find_block(doc: Buildfile, script: str | None) -> tuple[Block | None, Outcome | None]:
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


def first_match(block: Block, selector: str) -> Step | None:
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
    block, problem = find_block(doc, check.get("script"))
    if problem:
        return problem
    step = first_match(block, check.get("match"))
    if step is None:
        return _missing_step(doc, block, check.get("match"))
    return Outcome("pass", (evidence(doc, step.line, step.text, "matching step"),),
                   f"Step '{check.get('match')}' is present in '{block.name}'.")


def _eval_order(doc: Buildfile, check: Check) -> Outcome:
    block, problem = find_block(doc, check.get("script"))
    if problem:
        return problem
    before, after = check.get("before"), check.get("after")
    first_before, first_after = first_match(block, before), first_match(block, after)
    if first_before is None:
        return _missing_step(doc, block, before)
    if first_after is None:
        return _missing_step(doc, block, after)
    found = (evidence(doc, first_before.line, first_before.text, f"'{before}' (must run first)"),
             evidence(doc, first_after.line, first_after.text, f"'{after}' (must run after)"))
    if first_after.line > first_before.line:
        return Outcome("pass", found, f"'{after}' (line {first_after.line}) runs after "
                                      f"'{before}' (line {first_before.line}).")
    return Outcome("fail", found, f"Ordering violated: '{after}' (line {first_after.line}) runs before "
                                  f"'{before}' (line {first_before.line}).")


def _baseline_line(base: Outcome) -> str:
    if not base.evidence:
        return ""
    ev = base.evidence[-1]
    return f"baseline line {ev.line}: `{ev.text.strip()}`"


def _remediation(check: Check, cand: Outcome, base: Outcome) -> str:
    if cand.result == "pass":
        return "None needed."
    if cand.result == "unknown":
        return ("Make the construct statically explicit: replace the computed destination with a literal path, "
                "inline or check the included buildfile, or remove the duplicate entry.")
    anchor = _baseline_line(base)
    restore = f"Restore {anchor}" if anchor else "Add the missing definition"
    if check.rule == "required-target":
        return f"{restore}, or update the policy if removing {check.get('path')} is intended."
    if check.rule == "required-link":
        target = check.get("to") or cand.value
        return f"{restore} so that {check.get('path')} links to {target}, or update the policy if the change is intended."
    if check.rule == "required-step":
        return f"{restore} in the startup script, or update the policy if the step is no longer required."
    lines = " / ".join(f"line {ev.line}" for ev in cand.evidence)
    return (f"Move '{check.get('after')}' below '{check.get('before')}' (candidate {lines or 'lines'}), "
            "matching the baseline order.")


def _verify(check: Check, result: str) -> str:
    if result == "pass":
        return "No action needed."
    if check.rule in ("required-step", "ordering"):
        return "Rerun BootGuard, then confirm the start order in the target boot log (slog2info)."
    return "Rerun BootGuard, then after mkifs confirm the path in the image listing (dumpifs)."


def exit_code(findings: tuple[Finding, ...], input_errors: list[str], strict: bool = False) -> int:
    """0 pass, 1 proven violation (or, in strict mode, any warning/unresolved), 2 invalid input or unresolved."""
    if input_errors:
        return 2
    if any(f.category == "violation" for f in findings):
        return 1
    if strict and any(f.category in ("warning", "unresolved") for f in findings):
        return 1
    if any(f.category == "unresolved" and f.source == "policy" for f in findings):
        return 2
    return 0
