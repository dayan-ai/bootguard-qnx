"""Deterministic JSON, HTML, console, GitHub-annotation and triage-packet output for BootGuard.

No timestamps, host names or absolute host paths are written. Every value taken from an
input file is escaped before it is placed in HTML.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from html import escape
from pathlib import Path

from . import __version__
from .diff import Change
from .parser import Buildfile
from .rules import CATEGORY_ORDER, Finding, Policy

SCOPE = ("Host-based static analysis of QNX SDP 8.0 mkifs buildfiles. BootGuard parses a documented subset of "
         "buildfile syntax (attributes, file and link mappings, inline files, the bootstrap block and [+script] "
         "steps). It does not run mkifs, read source files from the host, follow [+include], expand variables, "
         "execute anything, or boot a target.")
DISCLAIMER = ("No boot guarantee: mkifs, physical hardware boot and QNX runtime execution were not tested. A PASS means "
              "the declared checks passed on the supported syntax; it is not image validation or safety evidence.")
DOCS = {
    "buildfile": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/"
                 "buildfile_structure.html",
    "script": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/"
              "nto_script.html",
    "mkifs": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html",
    "dumpifs": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/dumpifs.html",
}
_STATUS = {0: "PASS", 1: "FAIL", 2: "UNRESOLVED"}
CATEGORIES = tuple(CATEGORY_ORDER)


def describe_input(doc: Buildfile | None) -> dict | None:
    if doc is None:
        return None
    return {
        "name": doc.name,
        "sha256": doc.sha256,
        "bytes": doc.size,
        "lines": doc.line_count,
        "entries": len(doc.entries),
        "links": sum(1 for e in doc.entries if e.kind == "link"),
        "blocks": {kind: sum(1 for b in doc.blocks if b.kind == kind) for kind in ("bootstrap", "script", "inline")},
        "script_steps": sum(len(b.steps) for b in doc.blocks if b.kind == "script"),
        "issues": [asdict(i) for i in doc.issues],
        "errors": [asdict(e) for e in doc.errors],
    }


def build_report(baseline: Buildfile | None, candidate: Buildfile | None, policy: Policy | None, policy_name: str,
                 findings: tuple[Finding, ...], changes: tuple[Change, ...], errors: list[str], code: int,
                 strict: bool = False, startup: list[dict] | None = None) -> dict:
    counts = {c: sum(1 for f in findings if f.category == c) for c in CATEGORIES}
    return {
        "schema": "bootguard-report/1",
        "tool": {"name": "BootGuard", "version": __version__},
        "scope": SCOPE,
        "disclaimer": DISCLAIMER,
        "inputs": {
            "baseline": describe_input(baseline),
            "candidate": describe_input(candidate),
            "policy": None if policy is None else {"file": policy_name, "name": policy.name, "sha256": policy.sha256,
                                                   "checks": len(policy.checks),
                                                   "auto_checks": dict(policy.auto_checks)},
        },
        "result": {"status": "INVALID" if errors else _STATUS[code], "exit_code": code, "strict": strict,
                   "counts": counts, "changes": len(changes)},
        "errors": list(errors),
        "findings": [asdict(f) for f in findings],
        "changes": [asdict(c) for c in changes],
        "startup": startup or [],
        "docs": DOCS,
    }


def write_reports(report: dict, out_dir: Path, triage: bool) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {"report.json": to_json(report), "report.html": render_html(report)}
    if triage:
        outputs["triage.md"] = render_triage(report)
    written = []
    for name, text in outputs.items():
        path = out_dir / name
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        written.append(path)
    return written


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def console_lines(report: dict, out_label: str) -> list[str]:
    result = report["result"]
    c = result["counts"]
    mode = " (strict)" if result["strict"] else ""
    lines = [f"BootGuard {result['status']}{mode}: {c['violation']} violation(s), {c['warning']} warning(s), "
             f"{c['unresolved']} unresolved, {c['pass']} passed; {result['changes']} change(s); "
             f"exit {result['exit_code']}; report {out_label}/report.html"]
    lines.extend(f"  ERROR {e}" for e in report["errors"])
    for f in report["findings"]:
        if f["category"] == "pass":
            continue
        lines.append(f"  {f['category'].upper():10} {f['rule_id']} {f['id']}: {f['detail']}")
        anchor = "" if f["candidate"] else "  [baseline anchor]"
        for ev in f["candidate"] or f["baseline"]:
            lines.append(f"             {ev['file']}:{ev['line']}: {ev['text'].strip()}{anchor}")
    return lines


def _gh_escape(value: str, prop: bool = False) -> str:
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if prop else value


def annotation_lines(report: dict) -> list[str]:
    """GitHub Actions workflow commands (::error / ::warning) for non-passing findings."""
    lines = [f"::error title=BootGuard input error::{_gh_escape(e)}" for e in report["errors"]]
    for f in report["findings"]:
        if f["category"] == "pass":
            continue
        level = "error" if f["category"] == "violation" else "warning"
        ev = (f["candidate"] or f["baseline"] or [None])[0]
        where = f"file={_gh_escape(ev['file'], True)},line={ev['line']}," if ev else ""
        title = _gh_escape(f"BootGuard {f['rule_id']} {f['category']}: {f['id']}", True)
        lines.append(f"::{level} {where}title={title}::{_gh_escape(f['detail'] + ' Fix: ' + f['remediation'])}")
    return lines


# ---------------------------------------------------------------- HTML (offline, light, printable)

_CSS = """
body{font:15px/1.5 system-ui,Segoe UI,sans-serif;margin:0;background:#f6f7f9;color:#1c2330}
main{max-width:1100px;margin:0 auto;padding:24px}h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 8px}
.banner{border-radius:8px;padding:16px 20px;color:#fff;margin:16px 0}
.PASS{background:#1f7a3f}.FAIL{background:#b42318}.UNRESOLVED{background:#9a6700}.INVALID{background:#6b21a8}
.card{background:#fff;border:1px solid #d9dee5;border-radius:8px;padding:14px 16px;margin:10px 0}
.tag{display:inline-block;font-weight:600;border-radius:4px;padding:1px 8px;font-size:12px;color:#fff}
.violation{background:#b42318}.warning{background:#b54708}.unresolved{background:#9a6700}.pass{background:#1f7a3f}
table{border-collapse:collapse;width:100%;background:#fff}
td,th{border:1px solid #d9dee5;padding:6px 8px;text-align:left;vertical-align:top;font-size:13px}
code,pre{font:12.5px/1.45 Consolas,Menlo,monospace}td code{word-break:break-all}
pre{background:#0f172a;color:#cbd5e1;padding:8px 10px;border-radius:6px;overflow-x:auto;margin:4px 0}
pre b{color:#fff;background:#7c2d12;display:block;font-weight:400}
.muted{color:#5b6472;font-size:13px}.note{background:#fff8e6;border-left:4px solid #9a6700;padding:10px 14px}
"""


def _e(value: object) -> str:
    return escape("" if value is None else str(value), quote=True)


def _context_html(ev: dict) -> str:
    rows = ev.get("context") or [[ev["line"], ev["text"]]]
    body = "\n".join((f"<b>{n:>5}  {_e(t)}</b>" if n == ev["line"] else f"{n:>5}  {_e(t)}") for n, t in rows)
    return f"<pre>{body}</pre>"


def _evidence_html(label: str, items: list[dict]) -> str:
    if not items:
        return f"<div class='muted'>{_e(label)}: no matching line</div>"
    return "".join(f"<div class='muted'>{_e(label)} {_e(ev['file'])} line {_e(ev['line'])} &middot; "
                   f"{_e(ev['note'])}</div>{_context_html(ev)}" for ev in items)


def _finding_html(f: dict) -> str:
    why = f"<div class='muted'>Why: {_e(f['why'])}</div>" if f["why"] else ""
    return (f"<div class='card'><span class='tag {_e(f['category'])}'>{_e(f['category'].upper())}</span> "
            f"<b>{_e(f['rule_id'])}</b> <code>{_e(f['id'])}</code> &middot; {_e(f['rule'])} ({_e(f['source'])})"
            f"<p><b>{_e(f['subject'])}</b><br>{_e(f['detail'])}</p>{why}"
            f"{_evidence_html('Baseline', f['baseline'])}{_evidence_html('Candidate', f['candidate'])}"
            f"<p><b>Remediation:</b> {_e(f['remediation'])}<br><span class='muted'>Verify: {_e(f['verify'])}"
            f"</span></p></div>")


def _input_row(role: str, info: dict | None) -> str:
    if info is None:
        return f"<tr><td>{_e(role)}</td><td colspan='4'>not loaded</td></tr>"
    return (f"<tr><td>{_e(role)}</td><td><code>{_e(info['name'])}</code></td><td><code>{_e(info['sha256'])}</code>"
            f"</td><td>{_e(info['lines'])} lines, {_e(info['entries'])} entries, {_e(info['links'])} links, "
            f"{_e(info['script_steps'])} script steps</td><td>{_e(len(info['issues']))} issue(s)</td></tr>")


def _change_rows(changes: list[dict]) -> str:
    if not changes:
        return "<tr><td colspan='4'>No semantic changes.</td></tr>"
    rows = []
    for c in changes:
        old = f"{_e(c['baseline_line'])}: <code>{_e(c['baseline_text'])}</code>" if c["baseline_line"] else "-"
        new = f"{_e(c['candidate_line'])}: <code>{_e(c['candidate_text'])}</code>" if c["candidate_line"] else "-"
        rows.append(f"<tr><td>{_e(c['kind'])}</td><td>{_e(c['subject'])}</td><td>{old}</td><td>{new}</td></tr>")
    return "".join(rows)


def _issue_rows(report: dict) -> str:
    rows = []
    for role in ("baseline", "candidate"):
        info = report["inputs"][role]
        for item in (info["errors"] + info["issues"]) if info else []:
            rows.append(f"<tr><td>{_e(role)}</td><td>{_e(item['line'])}</td><td>{_e(item['code'])}</td>"
                        f"<td>{_e(item['message'])}<pre>{_e(item['text'])}</pre></td></tr>")
    return "".join(rows) or "<tr><td colspan='4'>None: every line was in the supported subset.</td></tr>"


def _sections(report: dict) -> str:
    titles = {"violation": "Violations (proven, error severity)", "warning": "Warnings",
              "unresolved": "Unresolved (cannot be proven statically; never a pass)", "pass": "Passed checks"}
    out = []
    for cat in CATEGORIES:
        items = [f for f in report["findings"] if f["category"] == cat]
        if items:
            out.append(f"<h2>{_e(titles[cat])} ({len(items)})</h2>" + "".join(_finding_html(f) for f in items))
    return "".join(out) or "<p>No findings.</p>"


def render_html(report: dict) -> str:
    result = report["result"]
    c = result["counts"]
    policy = report["inputs"]["policy"]
    policy_row = (f"<tr><td>policy</td><td><code>{_e(policy['file'])}</code></td><td><code>{_e(policy['sha256'])}"
                  f"</code></td><td colspan='2'>{_e(policy['name'])} ({_e(policy['checks'])} checks)</td></tr>"
                  if policy else "<tr><td>policy</td><td colspan='4'>not loaded</td></tr>")
    errors = "".join(f"<div class='card'><span class='tag violation'>ERROR</span> {_e(e)}</div>"
                     for e in report["errors"])
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>BootGuard report: {_e(result['status'])}</title><style>{_CSS}</style></head><body><main>"
        f"<h1>BootGuard report</h1><div class='muted'>BootGuard {_e(report['tool']['version'])} &middot; "
        "QNX SDP 8.0 mkifs buildfile policy check (static analysis)</div>"
        f"<div class='banner {_e(result['status'])}'><b>{_e(result['status'])}</b>"
        f"{' (strict)' if result['strict'] else ''} &middot; exit code {_e(result['exit_code'])} &middot; "
        f"{_e(c['violation'])} violation(s), {_e(c['warning'])} warning(s), {_e(c['unresolved'])} unresolved, "
        f"{_e(c['pass'])} passed &middot; {_e(result['changes'])} change(s)</div>"
        f"<div class='note'>{_e(report['disclaimer'])}</div>{errors}"
        "<h2>Inputs and provenance</h2><table><tr><th>Role</th><th>File</th><th>SHA-256</th><th>Parsed</th>"
        f"<th>Coverage</th></tr>{_input_row('baseline', report['inputs']['baseline'])}"
        f"{_input_row('candidate', report['inputs']['candidate'])}{policy_row}</table>"
        f"{_sections(report)}"
        "<h2>Semantic changes (informational, never affect the exit code)</h2><table><tr><th>Change</th>"
        f"<th>Subject</th><th>Baseline</th><th>Candidate</th></tr>{_change_rows(report['changes'])}</table>"
        "<h2>Unsupported or ambiguous lines</h2><table><tr><th>File</th><th>Line</th><th>Code</th><th>Detail</th>"
        f"</tr>{_issue_rows(report)}</table>"
        f"<h2>Scope</h2><p>{_e(report['scope'])}</p><p class='muted'>References: "
        + " &middot; ".join(f"<a href='{_e(url)}'>{_e(name)}</a>" for name, url in report["docs"].items())
        + "</p></main></body></html>\n"
    )


# ---------------------------------------------------------------- triage packet

def _base_name(name: str) -> str:
    return name.replace("\\", "/").rsplit("/", 1)[-1]


def render_triage(report: dict) -> str:
    """Markdown packet for an operator to review and optionally hand to a coding agent."""
    lines = [
        "# BootGuard triage packet", "",
        "Review this file before sharing it. File names are reduced to base names; no host paths are included.", "",
        "## Instructions for the assistant", "",
        "- Explain each finding using only the cited lines below.",
        "- List hypotheses separately and label them as hypotheses.",
        "- Do not invent buildfile content, change the findings or their results, or claim the image boots.", "",
        f"Overall: {report['result']['status']} (exit {report['result']['exit_code']}).", "",
        "## Findings",
    ]
    for f in report["findings"]:
        if f["category"] == "pass":
            continue
        lines += ["", f"### {f['rule_id']} {f['id']} - {f['category'].upper()} ({f['source']})", "",
                  f"Subject: `{f['subject']}`", "", f"Detail: {f['detail']}", "",
                  f"Suggested remediation (from rules, not AI): {f['remediation']}", ""]
        for role in ("baseline", "candidate"):
            for ev in f[role]:
                lines += [f"{role} `{_base_name(ev['file'])}` line {ev['line']} ({ev['note']}):", "",
                          "```text", ev["text"], "```", ""]
    lines += ["## References", ""] + [f"- {name}: {url}" for name, url in report["docs"].items()]
    return "\n".join(lines) + "\n"
