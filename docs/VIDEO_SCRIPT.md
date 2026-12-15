# Demo video script (target 2:20, hard limit under 3:00)

Setup before recording:

- PowerShell at the repo root, font size enlarged.
- Run `py -3 scripts/fetch_reference.py` and `py -3 scripts/make_variation.py` once.
- Open `reference/rpi5.build` in an editor.
- Use English narration, or English captions. No music, or only royalty-free music.

| Time | On screen | Narration |
|---|---|---|
| 0:00–0:20 | `reference/rpi5.build` in the editor; scroll to the startup script (lines 15–115) and the `[type=link]` lines. | "This is the official QNX SDP 8.0 Raspberry Pi 5 buildfile. It defines the boot image: bootstrap, startup script, every file and link. One wrong edit here, and you only find out after you flash the board. BootGuard catches it on your Windows host first." |
| 0:20–0:50 | Run `py -3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5.build --policy fixtures/rpi5-policy.json --out out-rpi5-same`, then `$LASTEXITCODE` → `0`. Briefly show `fixtures/rpi5-policy.json`. | "BootGuard checks a policy your team declares: required files, required links, required startup steps and their order. On the known-good buildfile, all 10 checks pass and the exit code is 0, so CI goes green." |
| 0:50–1:25 | Show the edits in `scripts/make_variation.py` (or a side-by-side diff). Run `py -3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5`, then `$LASTEXITCODE` → `1`. | "Now a realistic change: the watchdog kicker is commented out, the console link points at the wrong UART, reopen moved above the serial driver, and the SD driver was dropped. Exit code 1. Every failure names the exact line, and for removals, the baseline line it came from." |
| 1:25–1:50 | `start out-rpi5\report.html`: banner, provenance with SHA-256, a FAIL card with baseline and candidate lines, then the UNKNOWN card for `${NET_SBIN}/io-sock`. | "The offline report shows the input hashes, the evidence and the next check. And when BootGuard can't prove something, like this computed io-sock path, it says unknown. Unknown never counts as a pass." |
| 1:50–2:20 | Run good vs good on the fixtures, which exits `0`. Scroll the README's Quick start and Limits sections, and the CI workflow. | "Undo the change and it's green again. It's pure Python standard library, with tests and CI on Windows. This is static analysis only: no QNX SDK or VM was used, and a pass is not a boot guarantee. It's a faster feedback loop before the hardware." |

Fallback: if the reference fetch is unavailable while recording, use `fixtures/good.build` and
`fixtures/regression.build`. Say on screen that these are original test fixtures. The fixture run exits 1 with 3
failures and 1 unknown (`${SHELL_DIR}/ksh`).
