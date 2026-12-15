# Submission checklist: BootGuard for QNX 8.0

Deadline: Tuesday Dec 15, 2026 14:00 EST (Wednesday Dec 16 00:00 PKT). Target finish: 23:00 PKT.

## Links (verify each one while signed out or in a private window)

| Item | URL | Status |
|---|---|---|
| Public repository (MIT license detected) | https://github.com/dayan-ai/bootguard-qnx | ☐ |
| Live showcase (GitHub Pages) | https://dayan-ai.github.io/bootguard-qnx/ | ☐ |
| Codelab (bonus category) | https://github.com/dayan-ai/bootguard-qnx/blob/main/docs/CODELAB.md | ☐ |
| Release v0.1.0 + SHA256SUMS | https://github.com/dayan-ai/bootguard-qnx/releases/tag/v0.1.0 | ☐ |
| CI green on Windows + Ubuntu | https://github.com/dayan-ai/bootguard-qnx/actions | ☐ |
| Demo video, public on YouTube, under 3:00 | https://youtu.be/JnREco86mGk | ☐ |

## Devpost form

- ☐ Title "BootGuard for QNX 8.0". Category: **Developer Tooling & Host Tools** (one category only).
- ☐ The description is pasted from [DEVPOST.md](DEVPOST.md), in English.
- ☐ The QNX 8.0 target artifact is stated: QNX SDP 8.0 `mkifs` buildfiles, with the official RPi4/RPi5 BSP buildfiles
  as genuine inputs.
- ☐ Host and toolchain are stated: Windows 11, Python 3.11+ standard library. No QNX SDK, VM or hardware.
- ☐ The disclosure is included: mkifs, physical hardware boot and QNX runtime execution were not tested.
- ☐ The repository, showcase, codelab and video links are filled in.
- ☐ Screenshots are uploaded from `docs/images/` (genuine captures of the showcase and report).
- ☐ The bonus codelab field holds the CODELAB.md URL; leave it blank if the field is not applicable.
- ☐ Each required checkbox and rule acknowledgement is read and ticked by you personally.
- ☐ **Submitted** status is visible on the "My projects" page before the deadline.

## Final technical re-check (5 minutes)

```powershell
py -3 -m unittest discover -s tests -v
```

```powershell
py -3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5
```

Expected: 46 tests OK. The compare exits `1` with 4 violations, 1 warning and 2 unresolved.

## Not claimed

- Full `mkifs` compatibility, verified bootability or safety certification.
- Measured time savings or benchmark results.
- Endorsement by QNX or BlackBerry.
