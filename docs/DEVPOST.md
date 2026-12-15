# Devpost submission draft: BootGuard for QNX 8.0

**Title:** BootGuard for QNX 8.0

**Category:** Developer Tooling & Host Tools

**Tagline:** Catch QNX boot-image configuration regressions before you flash.

## Elevator pitch

BootGuard compares `mkifs` buildfiles on Windows, explains policy failures at the source line, and gives CI a
deterministic pass/fail signal.

## Inspiration

A QNX boot image is defined by a buildfile: the bootstrap, the startup script, and every file and link that goes into
the image. A small edit can break boot, for example:

- dropping a driver line
- retargeting `/dev/console`
- moving a service above the `waitfor` it depends on

The edit looks harmless in a text diff, and it is usually found only after flashing hardware or booting a VM. We wanted
that feedback on the developer's host, before any hardware is involved.

## What it does

- Parses QNX SDP 8.0 `mkifs` buildfiles into a line-numbered model: bootstrap block, `[+script]` startup steps, file
  mappings, `[type=link]` aliases and inline files.
- Compares a known-good baseline with a candidate under an explicit JSON policy:
  - **A:** required target removed
  - **B:** required link removed or retargeted, with both paths shown
  - **C:** startup-step ordering violated
  - **D:** required startup step removed
- Shows the exact line behind each finding. For removals, the anchor is the baseline line.
- Reports **unknown** instead of guessing, and an unknown never passes a required check. This covers `[+include]`,
  computed destinations like `${DIR}/ksh`, duplicate destinations and unsupported lines.
- Writes a deterministic `report.json`, an offline `report.html` and a one-line console summary.
- Exits `0` (pass), `1` (proven violation) or `2` (invalid input or unresolved required check), so it plugs into CI.
- Optional `--triage-packet`: a reviewed Markdown packet with only the finding IDs, cited lines and QNX doc links. You
  can hand it to your existing coding agent, with instructions to explain the evidence and keep hypotheses separate.
  BootGuard itself makes no model calls.

## How we built it

- Python 3.11+ standard library only: `argparse`, `pathlib`, `dataclasses`, `json`, `html.escape` and `unittest`. There
  are no dependencies, servers or API keys.
- Host paths use `pathlib`; image paths use `PurePosixPath`. Nothing from a buildfile is executed, and source paths are
  never resolved on the host.
- The parser follows the QNX SDP 8.0 buildfile documentation:
  - inline files end at a `}` on its own line, and a literal `}` must be written as `\}`
  - trailing `#` comments need a preceding space
  - bracketed attributes are sticky when alone on a line
- Inputs are treated as untrusted:
  - 2 MiB limit
  - UTF-8 with or without BOM
  - CRLF or LF
  - NUL bytes rejected
  - every value escaped in HTML
- Tested on Windows against the **official QNX SDP 8.0 Raspberry Pi 5 BSP buildfile**. It is pinned by commit and
  SHA-256 and fetched at run time, not redistributed.

## Results (Windows 11, Python 3.13.6)

- The genuine RPi5 buildfile parses completely: 935 lines, 340 entries, 101 links, 33 startup-script steps,
  **0 unsupported lines**.
- Genuine file vs itself: exit 0, with 10 of 10 policy checks passing.
- Genuine file vs a deliberate local variation: exit 1. BootGuard caught:
  - a commented-out `wdtkick` (which the buildfile's own comment says is required when startup gets `-W`)
  - a retargeted console link
  - `reopen /dev/ser10` moved above the serial driver
  - a removed SD driver
  - one honest **unknown** for a computed `io-sock` destination
- 27 unit tests, byte-identical output across runs, and CI on Windows and Ubuntu.

## Challenges

The main challenge was being precise about what static analysis can prove:

- **When absence is not proven:** if a required path is missing but a computed destination or an include could
  provide it, BootGuard says so rather than failing or passing.
- **Braces:** separating real block braces from `${VAR}` references.

## What we learned

The QNX buildfile format is compact but expressive: sticky attributes, inline files, bootstrap and script blocks all
share one file. A tool that respects that structure gives much better feedback than a plain text diff.

## What's next

- Compare static findings with a real `mkifs` + `dumpifs` listing when the SDP is installed.
- Policy templates per BSP.
- A GitHub Action wrapper.
- Follow scripts launched from inline files.

## Honest scope

Static analysis only. QNX SDK, VM and hardware were not used. A pass is not a boot guarantee or safety evidence.
Example policies are illustrations, not QNX recommendations. The project is not affiliated with QNX or BlackBerry.

## Built with

Python, unittest, GitHub Actions, QNX SDP 8.0 documentation, the official QNX Raspberry Pi 5 BSP (Apache-2.0).
