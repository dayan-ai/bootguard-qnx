# BootGuard for QNX 8.0

[![ci](https://github.com/dayan-ai/bootguard-qnx/actions/workflows/ci.yml/badge.svg)](https://github.com/dayan-ai/bootguard-qnx/actions/workflows/ci.yml)
[![pages](https://github.com/dayan-ai/bootguard-qnx/actions/workflows/pages.yml/badge.svg)](https://dayan-ai.github.io/bootguard-qnx/)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Catch QNX boot-image configuration regressions before you flash.** BootGuard is a host-based static analysis tool
for QNX SDP 8.0 `mkifs` buildfiles. It compares a known-good buildfile with a proposed one under a declared policy,
shows the exact source line behind every finding, suggests a concrete fix, and gives CI a deterministic exit code.

- **Demo video (2:44):** [youtu.be/JnREco86mGk](https://youtu.be/JnREco86mGk)
- **Live showcase:** [dayan-ai.github.io/bootguard-qnx](https://dayan-ai.github.io/bootguard-qnx/). It shows
  precomputed reports from the genuine RPi4/RPi5 buildfiles and also runs the same Python engine on your own files, in
  the browser.
- **Codelab:** [Preventing QNX Boot Configuration Regressions with Semantic Analysis and CI](docs/CODELAB.md)
- **Release:** [v0.1.0](https://github.com/dayan-ai/bootguard-qnx/releases/tag/v0.1.0), a pure-Python wheel with no
  dependencies, published with SHA-256 checksums.
- **Category:** Developer Tooling & Host Tools. Target: QNX SDP 8.0 buildfiles. Host: Windows (also Linux).

> **What was and was not tested.** BootGuard reads buildfile text only. `mkifs`, physical hardware boot and QNX
> runtime execution were **not** tested. A pass is not a boot guarantee, image validation or safety evidence.
> BootGuard is not a full `mkifs` parser.

![BootGuard showcase: genuine QNX SDP 8.0 RPi5 buildfile vs a deliberate variation](docs/images/showcase-rpi5.png)

## What it finds

| Rule | Source | Finding | Default |
|---|---|---|---|
| BG001 | policy | A required target (a driver, app or library path) was removed from the image | error |
| BG002 | policy | A required `[type=link]` alias was removed, retargeted or replaced by a file. Both paths are shown | error |
| BG003 | policy | A required startup-script step was removed or commented out | error |
| BG004 | policy | A declared start order was violated (e.g. an app now runs before `waitfor /dev/sd0`) | error |
| BG101 | automatic | A `[+script]` step still runs a program, or names an absolute image path, that the baseline image provided and the candidate no longer does. This includes programs inside `sh -c "…"` | warning |
| BG102 | automatic | A step lost its position after a `waitfor`/`reopen` synchronization point, or a synchronization point was removed | warning |
| BG201 | automatic | The candidate introduces something BootGuard cannot evaluate: `[+include]`, a computed destination such as `${DIR}/ksh`, or an unsupported line | unresolved |
| BG202 | automatic | The candidate introduces a duplicate destination path | warning |

Every finding falls into exactly one category:

- **Violation:** a proven failure of an error-severity check. It always fails CI.
- **Warning:** a proven failure of a warning-severity check or of an automatic inference.
- **Unresolved:** the check cannot be decided statically. **It is never a pass.**
- **Pass.**

Ordinary **semantic changes** are listed separately and never affect the exit code: targets added, removed or
changed, steps added, removed or moved, and inline-file edits.

Each finding carries:

- a stable rule ID and the file and line
- a ±3-line source excerpt with the cited line highlighted
- the baseline anchor for removals
- a **remediation** that quotes the exact baseline line to restore
- a verification step

## Quick start (Windows PowerShell; on Linux use `python3`)

Install the release wheel. BootGuard has no dependencies and needs Python 3.11+:

```powershell
py -3 -m pip install https://github.com/dayan-ai/bootguard-qnx/releases/download/v0.1.0/bootguard_qnx-0.1.0-py3-none-any.whl
```

Alternatively, work from source; nothing needs installing:

```powershell
git clone https://github.com/dayan-ai/bootguard-qnx; cd bootguard-qnx
```

```powershell
py -3 -m bootguard compare --baseline fixtures/good.build --candidate fixtures/regression.build --policy fixtures/policy.json --out out
```

```powershell
$LASTEXITCODE
```

The fixture run prints `BootGuard FAIL: 3 violation(s), 2 warning(s), 2 unresolved, 5 passed; 8 change(s); exit 1`.
It writes `out/report.json` (deterministic) and `out/report.html` (offline).

| Option | Effect |
|---|---|
| `--strict` | Warnings and unresolved findings fail too (exit 1). Recommended for CI |
| `--github-annotations` | Prints `::error` / `::warning` workflow commands with file and line |
| `--triage-packet` | Writes `triage.md` for review by a human or a coding agent |

`bootguard inspect FILE --steps` shows how a buildfile was parsed and lists any unsupported lines.

| Exit code | Meaning |
|---|---|
| `0` | No violation, and no declared check is unresolved (strict: also no warnings or unresolved findings) |
| `1` | At least one proven violation (strict: or any warning or unresolved finding). Shown even when unresolved items coexist |
| `2` | Invalid input (unreadable, over 2 MiB, binary, malformed braces, bad policy), or a declared check is unresolved with no proven violation |

## Evidence on genuine QNX SDP 8.0 buildfiles

The genuine inputs are the official, Apache-2.0 QNX Raspberry Pi BSP buildfiles. They are **fetched and SHA-256
verified, not redistributed**; see [fixtures/PROVENANCE.md](fixtures/PROVENANCE.md).

```powershell
py -3 scripts/fetch_reference.py
```

```powershell
py -3 scripts/make_variation.py
```

| Run | Input | Result |
|---|---|---|
| RPi5 BSP vs itself, `--strict` | genuine (`rpi5.build`, 935 lines, 33 startup steps) | **PASS**, exit 0, 10/10 checks |
| RPi4 BSP vs itself, `--strict` | genuine (`rpi4.build`, 829 lines, 46 startup steps) | **PASS**, exit 0, 9/9 checks |
| RPi5 BSP vs a deliberate variation | genuine baseline, locally modified candidate | **FAIL**, exit 1: 4 violations, 1 warning, 2 unresolved |
| Fixture regression | original test fixtures | **FAIL**, exit 1: 3 violations, 2 warnings, 2 unresolved |
| Benign rewrites of both genuine files (BOM, CRLF, comments), `--strict` | genuine | **PASS**, no findings (unit test) |

Both genuine files parse with **0 unsupported lines**. The RPi5 variation makes 6 changes, and BootGuard reported each
one at its exact line:

- **`wdtkick` commented out (BG003).** The file's own comment says it is required when startup uses `-W`.
- **`/dev/console` retargeted from `ser10` to `ser4` (BG002).**
- **`reopen /dev/ser10` moved above the serial driver (BG004).**
- **`devb-sdmmc-bcm2712` removed (BG001).**
- **`spi-dwc` removed while the script still runs it (BG101).** This came from automatic analysis; no policy declared it.
- **`io-sock` given a computed destination (BG001 and BG201).** It is reported as **unresolved**, not passed.

Full commands, outputs and hashes are in [docs/EVIDENCE.md](docs/EVIDENCE.md).

## Policy

```json
{
  "schema": "bootguard-policy/1",
  "name": "My board",
  "required_targets": [{"id": "T1", "path": "/usr/bin/app-supervisor", "why": "boot-critical app"}],
  "required_links":   [{"id": "L1", "path": "/bin/sh", "to": "/bin/ksh"},
                       {"id": "L2", "path": "/dev/console"}],
  "required_steps":   [{"id": "S1", "script": "startup-script", "match": "slogger2"}],
  "ordering":         [{"id": "O1", "script": "startup-script", "before": "waitfor /dev/sd0",
                        "after": "app-supervisor", "severity": "warning"}],
  "auto_checks":      {"BG101": "error", "BG102": "warning", "BG201": "warning", "BG202": "off"}
}
```

- **`severity`:** `error` (the default) or `warning`, set per check.
- **`auto_checks`:** sets each automatic rule to `error`, `warning` or `off`.
- **`required_links` without `to`:** the candidate must keep the baseline's link target.
- **Step matching:** a selector matches a step whose command, after removing `[modifiers]` and leading `VAR=value`,
  equals the selector or starts with it plus a space. Ordering compares first occurrences.
- **Unknown keys:** rejected.

Examples: [fixtures/policy.json](fixtures/policy.json), [fixtures/rpi5-policy.json](fixtures/rpi5-policy.json),
[fixtures/rpi4-policy.json](fixtures/rpi4-policy.json).

## CI integration

Use the reusable action. A complete pull-request workflow is in
[examples/bootguard-workflow.yml](examples/bootguard-workflow.yml).

```yaml
- uses: dayan-ai/bootguard-qnx@v0.1.0
  with:
    baseline: baseline.build          # e.g. `git show origin/main:images/board.build > baseline.build`
    candidate: images/board.build
    policy: .bootguard/policy.json
    strict: "true"
```

The action installs BootGuard, prints GitHub annotations at the exact lines, writes `bootguard-report/`, and sets the
`exit-code` output. This repository's CI self-tests the action and runs the gates on Windows and Ubuntu with Python 3.11
and 3.13.

## Showcase and local interactive analysis

The [showcase](https://dayan-ai.github.io/bootguard-qnx/) is rebuilt by
[pages.yml](.github/workflows/pages.yml) on every push. The workflow fetches the genuine inputs, runs the engine
(`scripts/build_site.py`) and publishes the reports. It has two tabs:

- **Explore examples** shows those **precomputed** reports, labelled with the engine version and commit. You can filter
  by severity, view highlighted source lines and remediation, and download the JSON and HTML reports.
- **Analyze your files** loads the unchanged `bootguard` package into Pyodide and calls the same
  `bootguard.api.analyze_bytes` function as the CLI. Files stay in your browser.

To run it locally:

```powershell
py -3 scripts/build_site.py
```

```powershell
py -3 -m http.server 8000 -d _site
```

Pyodide itself loads from the jsDelivr CDN.

![Startup-order view: baseline vs candidate steps with moved, removed and synchronization points](docs/images/showcase-full.png)

## Architecture

```mermaid
flowchart LR
    B[baseline .build] --> P
    C[candidate .build] --> P
    P["parser.py<br/>safe read: 2 MiB, UTF-8/BOM, CRLF<br/>line-numbered model: entries, links,<br/>bootstrap, [+script] steps, issues"]
    J[policy.json] --> R
    P --> R["rules.py<br/>BG001-BG004 declared checks<br/>pass / fail / unknown + remediation"]
    P --> A["analysis.py<br/>BG101 dependencies, BG102 waitfor/reopen order<br/>BG201 coverage, BG202 duplicates"]
    P --> D["diff.py<br/>semantic changes + startup-order map"]
    R --> X["api.py analyze_bytes<br/>(shared by CLI and browser)"]
    A --> X
    D --> X
    X --> O["report.py<br/>report.json, report.html, console,<br/>GitHub annotations, triage.md"]
    O --> CLI["CLI exit code 0 / 1 / 2"]
    O --> GA["GitHub Action annotations"]
    O --> UI["Showcase UI<br/>(static, or live via Pyodide)"]
```

Safety properties:

- The code is pure standard-library Python.
- Host paths use `pathlib`; image paths use `PurePosixPath`.
- Nothing from a buildfile is executed, there is no shell, and source paths are never resolved on the host.
- Every value in HTML is escaped.
- JSON output has sorted keys and no timestamps. Output is byte-identical across runs, and a unit test checks this.

## Supported buildfile subset

**Supported** (from the QNX SDP 8.0 buildfile documentation):

- `#` comments, including trailing comments with a space before `#`
- sticky and local `[attributes]`, including `+`/`-` booleans
- `target=source`, `target = source`, bare targets and quoted names
- `[type=link]` and `[type=dir]` entries
- inline files `name = {` … `}`, with `\}` escapes
- the `[virtual=…]` bootstrap block
- `[+script]` blocks, with `[modifiers]` and `VAR=value`
- relative targets, placed under `/proc/boot` or under `prefix=`
- `${VAR}` in sources (kept verbatim)

**Reported as unresolved or partial:**

- `[+include]`
- computed destinations
- preprocessor-style lines
- unescaped `}` inside inline content
- duplicates
- any other line

**Rejected (exit 2):** unclosed blocks, stray `}` and unterminated `[`.

## Optional AI hand-off (triage packet)

`--triage-packet` writes `triage.md`. It contains only the non-passing finding IDs, the cited lines, the rule-generated
remediation and links to the QNX docs, with file names reduced to base names. It also gives instructions for a coding
agent: explain only the cited evidence, label hypotheses separately, and never change findings.

BootGuard itself makes **no model calls** and applies no automatic fixes. Its verdict always comes from deterministic
rules.

## Limits

- **Static analysis only.** No `mkifs` run, no image built or inspected (`dumpifs` not used), no hardware boot, no
  QNX runtime. QNX SDK, VM and hardware were not used.
- **BG101/BG102 are inferences.** A filesystem mounted later could still provide a path. Scripts launched from inline
  files (for example `ksh /proc/boot/net_start.sh`) are not followed.
- **Example policies are illustrations,** not QNX recommendations. Your team declares the real ones.

## Repository

```text
bootguard/          parser, rules, analysis, diff, api, report, __main__ (CLI)
fixtures/           original fixtures and example policies, PROVENANCE.md
scripts/            fetch_reference.py (pinned + SHA-256), make_variation.py, build_site.py
site/               showcase UI (renders engine reports; live mode runs the engine via Pyodide)
tests/              unittest suite: parser, rules, analysis, mutations, benign changes, negatives, CLI, genuine inputs
docs/               CODELAB.md, EVIDENCE.md, DEVPOST.md, VIDEO_SCRIPT.md, SUBMISSION_CHECKLIST.md, images/
action.yml          reusable GitHub Action;  examples/  workflow example
```

Run the tests with `py -3 -m unittest discover -s tests -v`. The genuine-input tests run after
`scripts/fetch_reference.py` and `scripts/make_variation.py`.

## License

The BootGuard code and fixtures are Copyright (c) 2026 Muhammad Dayan, released under the MIT license
([LICENSE](LICENSE)). The QNX Raspberry Pi 4/5 BSP buildfiles are Apache-2.0 and belong to their owners. They are
fetched at run time, and excerpts appear in generated reports with attribution. QNX is a trademark of BlackBerry
Limited. BootGuard is an independent hackathon project, not affiliated with or endorsed by QNX or BlackBerry.
