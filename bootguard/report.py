"""Deterministic JSON, HTML, console and triage-packet output for BootGuard.

No timestamps, host names or absolute host paths are written. Every value
taken from an input file is escaped before it is placed in HTML.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from html import escape
from pathlib import Path

from . import __version__
from .diff import Change
from .parser import Buildfile
from .rules import Finding, Policy

SCOPE = ("Static, policy-driven comparison of two QNX SDP 8.0 mkifs buildfiles. BootGuard parses a documented "
         "subset of buildfile syntax (attributes, file and link mappings, inline files, the bootstrap block and "
         "[+script] steps). It does not run mkifs, read source files from the host, follow [+include], expand "
         "variables, or boot anything.")
DISCLAIMER = ("No boot guarantee: a PASS means the declared policy checks passed on the supported syntax. It is "
              "not a boot test, an image validation, or safety evidence. Confirm on a real image and target.")
DOCS = {
    "buildfile": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/"
                 "buildfile_structure.html",
    "script": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/"
              "nto_script.html",
    "mkifs": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html",
    "dumpifs": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/dumpifs.html",
}
_STATUS = {0: "PASS", 1: "FAIL", 2: "UNKNOWN"}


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


def build_report(baseline: Buildfile | None, candidate: Buildfile | None, policy: Policy | None,
                 policy_name: str, findings: tuple[Finding, ...], changes: tuple[Change, ...],
                 errors: list[str], code: int) -> dict:
    counts = {r: sum(1 for f in findings if f.result == r) for r in ("fail", "unknown", "pass")}
    status = "INVALID" if errors else _STATUS[code]
    return {
        "tool": {"name": "BootGuard", "version": __version__},
        "scope": SCOPE,
        "disclaimer": DISCLAIMER,
        "inputs": {
            "baseline": describe_input(baseline),
            "candidate": describe_input(candidate),
            "policy": None if policy is None else {"file": policy_name, "name": policy.name,
                                                   "sha256": policy.sha256, "checks": len(policy.checks)},
        },
        "result": {"status": status, "exit_code": code, "counts": counts, "changes": len(changes)},
        "errors": list(errors),
        "findings": [asdict(f) for f in findings],
        "changes": [asdict(c) for c in changes],
        "docs": DOCS,
    }


def write_reports(report: dict, out_dir: Path, triage: bool) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {"report.json": json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
               "report.html": render_html(report)}
    if triage:
        outputs["triage.md"] = render_triage(report)
    written = []
    for name, text in outputs.items():
        path = out_dir / name
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        written.append(path)
    return written


def console_lines(report: dict, out_label: str) -> list[str]:
    result = report["result"]
    counts = result["counts"]
    lines = [f"BootGuard {result['status']}: {counts['fail']} fail, {counts['unknown']} unknown, "
             f"{counts['pass']} pass; {result['changes']} change(s); exit {result['exit_code']}; "
             f"report {out_label}/report.html"]
    lines.extend(f"  ERROR {e}" for e in report["errors"])
    for finding in report["findings"]:
        if finding["result"] == "pass":
            continue
        lines.append(f"  {finding['result'].upper():7} {finding['id']} {finding['subject']}: {finding['detail']}")
        anchor = "" if finding["candidate"] else "  [baseline anchor]"
        for ev in finding["candidate"] or finding["baseline"]:
            lines.append(f"          {ev['file']}:{ev['line']}: {ev['text'].strip()}{anchor}")
    return lines


# ---------------------------------------------------------------- HTML

_CSS = """
body{font:15px/1.5 system-ui,Segoe UI,sans-serif;margin:0;background:#f6f7f9;color:#1c2330}
main{max-width:1100px;margin:0 auto;padding:24px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 8px}
.banner{border-radius:8px;padding:16px 20px;color:#fff;margin:16px 0}
.PASS{background:#1f7a3f}.FAIL{background:#b42318}.UNKNOWN{background:#9a6700}.INVALID{background:#6b21a8}
.card{background:#fff;border:1px solid #d9dee5;border-radius:8px;padding:14px 16px;margin:10px 0}
.tag{display:inline-block;font-weight:600;border-radius:4px;padding:1px 8px;font-size:12px;color:#fff}
.fail{background:#b42318}.unknown{background:#9a6700}.pass{background:#1f7a3f}
table{border-collapse:collapse;width:100%;background:#fff}
td,th{border:1px solid #d9dee5;padding:6px 8px;text-align:left;vertical-align:top;font-size:13px}
code,pre{font:12.5px/1.45 Consolas,Menlo,monospace}td code{word-break:break-all}
pre{background:#0f172a;color:#e2e8f0;padding:8px 10px;border-radius:6px;overflow-x:auto;margin:4px 0}
.muted{color:#5b6472;font-size:13px}.note{background:#fff8e6;border-left:4px solid #9a6700;padding:10px 14px}
"""


def _e(value: object) -> str:
    return escape("" if value is None else str(value), quote=True)


def _evidence_html(label: str, items: list[dict]) -> str:
    if not items:
        return f"<div class='muted'>{_e(label)}: no matching line</div>"
    rows = "".join(f"<div class='muted'>{_e(label)} {_e(ev['file'])} line {_e(ev['line'])} &middot; "
                   f"{_e(ev['note'])}</div><pre>{_e(ev['text'])}</pre>" for ev in items)
    return rows


def _finding_html(f: dict) -> str:
    why = f"<div class='muted'>Why: {_e(f['why'])}</div>" if f["why"] else ""
    return (f"<div class='card'><span class='tag {_e(f['result'])}'>{_e(f['result'].upper())}</span> "
            f"<b>{_e(f['id'])}</b> <code>{_e(f['rule'])}</code> &middot; {_e(f['subject'])}"
            f"<p>{_e(f['detail'])}</p>{why}"
            f"{_evidence_html('Baseline', f['baseline'])}{_evidence_html('Candidate', f['candidate'])}"
            f"<div class='muted'>Baseline result: {_e(f['baseline_result'])} &middot; "
            f"Next check: {_e(f['next_check'])}</div></div>")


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


def render_html(report: dict) -> str:
    result = report["result"]
    counts = result["counts"]
    policy = report["inputs"]["policy"]
    policy_row = (f"<tr><td>policy</td><td><code>{_e(policy['file'])}</code></td><td><code>{_e(policy['sha256'])}"
                  f"</code></td><td colspan='2'>{_e(policy['name'])} ({_e(policy['checks'])} checks)</td></tr>"
                  if policy else "<tr><td>policy</td><td colspan='4'>not loaded</td></tr>")
    errors = "".join(f"<div class='card'><span class='tag fail'>ERROR</span> {_e(e)}</div>" for e in report["errors"])
    ordered = sorted(report["findings"], key=lambda f: ({"fail": 0, "unknown": 1, "pass": 2}[f["result"]], f["id"]))
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>BootGuard report: {_e(result['status'])}</title><style>{_CSS}</style></head><body><main>"
        f"<h1>BootGuard report</h1><div class='muted'>BootGuard {_e(report['tool']['version'])} &middot; "
        "QNX SDP 8.0 mkifs buildfile policy check</div>"
        f"<div class='banner {_e(result['status'])}'><b>{_e(result['status'])}</b> &middot; exit code "
        f"{_e(result['exit_code'])} &middot; {_e(counts['fail'])} fail, {_e(counts['unknown'])} unknown, "
        f"{_e(counts['pass'])} pass &middot; {_e(result['changes'])} semantic change(s)</div>"
        f"<div class='note'>{_e(report['disclaimer'])}</div>{errors}"
        "<h2>Inputs and provenance</h2><table><tr><th>Role</th><th>File</th><th>SHA-256</th><th>Parsed</th>"
        f"<th>Coverage</th></tr>{_input_row('baseline', report['inputs']['baseline'])}"
        f"{_input_row('candidate', report['inputs']['candidate'])}{policy_row}</table>"
        f"<h2>Policy checks</h2>{''.join(_finding_html(f) for f in ordered) or '<p>No findings.</p>'}"
        "<h2>Semantic changes (informational)</h2><table><tr><th>Change</th><th>Subject</th><th>Baseline</th>"
        f"<th>Candidate</th></tr>{_change_rows(report['changes'])}</table>"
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
        "# BootGuard triage packet",
        "",
        "Review this file before sharing it. File names are reduced to base names; no host paths are included.",
        "",
        "## Instructions for the assistant",
        "",
        "- Explain each finding using only the cited lines below.",
        "- List hypotheses separately and label them as hypotheses.",
        "- Do not invent buildfile content, change the findings or their results, or claim the image boots.",
        "",
        f"Overall: {report['result']['status']} (exit {report['result']['exit_code']}).",
        "",
        "## Findings",
    ]
    for f in report["findings"]:
        if f["result"] == "pass":
            continue
        lines += ["", f"### {f['id']} - {f['result'].upper()} - {f['rule']}", "", f"Subject: `{f['subject']}`",
                  "", f"Detail: {f['detail']}", ""]
        for role in ("baseline", "candidate"):
            for ev in f[role]:
                lines += [f"{role} `{_base_name(ev['file'])}` line {ev['line']} ({ev['note']}):", "",
                          "```text", ev["text"], "```", ""]
    lines += ["## References", ""] + [f"- {name}: {url}" for name, url in report["docs"].items()]
    return "\n".join(lines) + "\n"
