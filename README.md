# BootGuard for QNX 8.0

**Catch QNX boot-image configuration regressions before you flash.** BootGuard compares a known-good QNX SDP 8.0
`mkifs` buildfile with a proposed one on a Windows host. It checks a declared policy, shows the exact source line behind
every finding, and gives CI a deterministic exit code.

- **Category:** Developer Tooling & Host Tools (Windows host tool, Python 3.11+ standard library only)
- **Target artifact:** QNX SDP 8.0 `mkifs` buildfiles. Verified on the official Raspberry Pi 5 BSP buildfile.
- **Scope:** Static analysis only. The QNX SDK, a VM and hardware were not used. **No boot guarantee.**

## What it checks

| Rule | Policy key | Fails when (in the candidate) |
|---|---|---|
| A | `required_targets` | A required target path (e.g. a boot-critical app or driver) is no longer in the image |
| B | `required_links` | A required `[type=link]` alias is removed, retargeted, or replaced by a regular file. Both paths are shown |
| C | `ordering` | A named `[+script]` step no longer runs after its designated step (e.g. an app before `waitfor /dev/sd0`) |
| D | `required_steps` | A required startup-script step is removed or commented out |

Every finding has an ID, a result (`pass` / `fail` / `unknown`), a severity, and the file and line. For a removal, the
anchor is the baseline line. Each finding also shows the before and after text and a next check. BootGuard also lists
informational **semantic changes**: targets added, removed or changed, script steps added, removed or moved, and inline
file edits.

**Unknown is never a pass.** BootGuard reports `unknown` instead of guessing when the candidate has:

- `[+include]`
- a computed destination such as `${DIR}/ksh`
- a duplicate destination
- a link to a computed value
- an unsupported line that mentions the path

| Exit code | Meaning |
|---|---|
| `0` | All declared policy checks passed |
| `1` | At least one proven violation (also when unknowns coexist; both are shown) |
| `2` | Invalid input (unreadable, over 2 MiB, malformed braces, bad policy), or an unknown required check with no proven violation |

## Quick start (Windows, PowerShell, from the repo root)

```powershell
py -3 -m unittest discover -s tests -v
```

```powershell
py -3 -m bootguard compare --baseline fixtures/good.build --candidate fixtures/regression.build --policy fixtures/policy.json --out out
```

```powershell
$LASTEXITCODE
```

```powershell
start out\report.html
```

Expected: exit `1` with 3 failures and 1 unknown. Running good vs good exits `0`:

```powershell
py -3 -m bootguard compare --baseline fixtures/good.build --candidate fixtures/good.build --policy fixtures/policy.json --out out-good
```

There is nothing to install: no packages, no network calls (except the optional reference fetch), no telemetry.

## Real QNX 8.0 input (evidence run)

The genuine buildfile is **fetched, not redistributed**. It is pinned to the official BSP commit and its SHA-256 is
checked (see [fixtures/PROVENANCE.md](fixtures/PROVENANCE.md)).

```powershell
py -3 scripts/fetch_reference.py
```

```powershell
py -3 scripts/make_variation.py
```

```powershell
py -3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5.build --policy fixtures/rpi5-policy.json --out out-rpi5-same
```

```powershell
py -3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5
```

Recorded results ([docs/EVIDENCE.md](docs/EVIDENCE.md)):

- The unmodified file exits `0`, with 10 of 10 checks passing.
- The variation exits `1`, with 4 failures and 1 unknown:
  - the `wdtkick` step is commented out
  - `/dev/console` is retargeted to `/dev/ser4`
  - `reopen /dev/ser10` now runs before the serial driver
  - `devb-sdmmc-bcm2712` is removed
  - `io-sock` has a computed destination (the unknown)

`py -3 -m bootguard inspect reference/rpi5.build` shows the parser coverage: 935 lines, 340 entries, 101 links,
1 bootstrap block, 1 startup script (33 steps), 21 inline files, **0 unsupported lines**.

## Policy format

```json
{
  "schema": "bootguard-policy/1",
  "name": "My board",
  "required_targets": [{"id": "T1", "path": "/usr/bin/app-supervisor", "why": "boot-critical app"}],
  "required_links":   [{"id": "L1", "path": "/bin/sh", "to": "/bin/ksh"},
                       {"id": "L2", "path": "/dev/console"}],
  "required_steps":   [{"id": "S1", "script": "startup-script", "match": "slogger2"}],
  "ordering":         [{"id": "O1", "script": "startup-script", "before": "waitfor /dev/sd0", "after": "app-supervisor"}]
}
```

- **`required_links` without `to`:** the candidate must match the baseline's link target.
- **Step matching:** a `match`, `before` or `after` value matches a step whose command, after `[modifiers]` and leading
  `VAR=value` settings are removed, equals the value or starts with it plus a space.
- **Ordering:** compares the first match of each step.
- **Unknown keys:** rejected.

## Architecture

```mermaid
flowchart LR
    B[baseline .build] --> P[parser.py<br/>line-numbered model:<br/>entries, links, bootstrap,<br/>startup-script steps, issues]
    C[candidate .build] --> P
    J[policy.json] --> R
    P --> R[rules.py<br/>A targets, B links,<br/>C ordering, D steps<br/>pass / fail / unknown]
    P --> D[diff.py<br/>semantic changes<br/>informational]
    R --> O[report.py]
    D --> O
    O --> X[console summary<br/>+ exit code 0/1/2]
    O --> JS[report.json<br/>deterministic]
    O --> H[report.html<br/>offline, escaped]
    O --> T[triage.md<br/>optional]
```

| Module | Role |
|---|---|
| `bootguard/parser.py` | Safe reading (2 MiB limit, UTF-8 with or without BOM, CRLF or LF, no NUL bytes) and a line-numbered model. Host paths are handled with `pathlib`; target image paths with `PurePosixPath` |
| `bootguard/rules.py` | Policy schema validation and checks A to D, each evaluated on both baseline and candidate |
| `bootguard/diff.py` | Informational semantic diff |
| `bootguard/report.py` | JSON (sorted keys, no timestamps), self-contained HTML (every value escaped with `html.escape`), console output and triage packet |

Nothing from a buildfile is ever executed. There is no shell, and source paths are never resolved on the host.

## Supported buildfile subset

**Supported** (per the QNX SDP 8.0 buildfile docs):

- full-line `#` comments, and trailing comments with a space before `#`
- sticky `[attr]` lines and local `[attr]` prefixes, including `+`/`-` booleans
- `target=source`, `target = source`, bare `target`, and quoted names
- `[type=link]` and `[type=dir]` entries
- inline files `name = {` … `}`
- the `[virtual=…]` bootstrap block
- `[+script]` blocks, with `[modifier]` and `VAR=value` handling
- relative targets, placed under `/proc/boot` or under a `prefix=` attribute
- `${VAR}` in sources (kept verbatim, never expanded)

**Reported as unknown or partial:**

- `[+include]`
- computed destinations
- preprocessor-style `#if`/`#include` lines
- unescaped `}` inside inline content
- duplicate destinations
- any line outside the subset

**Rejected (exit 2):**

- unclosed blocks
- stray `}`
- unterminated `[`

This is not a full `mkifs` parser and does not validate an image.

## Optional: triage packet for a coding agent

`--triage-packet` also writes `out/triage.md`. It contains only the non-passing findings, the cited lines and QNX doc
links. File names are reduced to base names. It includes instructions for an assistant: explain only the cited
evidence, label hypotheses separately, and never change findings.

BootGuard makes no model calls and has no auto-fix. You review the packet and decide whether to share it. The verdict
always comes from the deterministic rules, not from AI.

## Limits

- Static analysis only. It does not prove that the image builds or boots, and it is not safety or certification
  evidence.
- It does not check whether a command exists on external filesystems, or follow scripts launched from inline files
  (e.g. `ksh /proc/boot/net_start.sh`).
- Policies are declared by your team. The example policies are illustrations, not QNX recommendations.
- QNX SDK/VM not used; static analysis only. A later optional step can compare findings with a real `mkifs` +
  `dumpifs` listing.

## Repository

```text
bootguard/            __init__, __main__ (CLI), parser, rules, diff, report
fixtures/             original fixtures + policies, PROVENANCE.md
scripts/              fetch_reference.py (pinned + SHA-256), make_variation.py
tests/                unittest suite (parser, rules, CLI, real-input test when fetched)
docs/                 EVIDENCE.md, DEVPOST.md, VIDEO_SCRIPT.md
.github/workflows/    CI: Windows + Ubuntu, Python 3.11 and 3.13
```

## License

The original BootGuard code and fixtures are Copyright (c) 2026 Muhammad Dayan and released under the MIT license
([LICENSE](LICENSE)). The QNX Raspberry Pi 5
BSP buildfile is Apache-2.0 and belongs to its owners; it is fetched at run time, not included. QNX is a trademark of
BlackBerry Limited. BootGuard is an independent hackathon project, not affiliated with or endorsed by QNX or BlackBerry.
