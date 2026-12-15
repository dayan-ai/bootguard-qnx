# Demo video script (target 2:40, hard limit under 3:00)

## Setup before recording

- Run `py -3 scripts/fetch_reference.py` and `py -3 scripts/make_variation.py`.
- Open PowerShell at the repo root with a large font.
- Open `reference/rpi5.build` in an editor.
- Open the showcase: https://dayan-ai.github.io/bootguard-qnx/
- Use English narration or captions. Use no music, or royalty-free music only.

## Script

| Time | On screen | Narration |
|---|---|---|
| 0:00–0:15 | `reference/rpi5.build`: scroll the startup script (lines 15–115), the `wdtkick` comment (36–40) and the `[type=link]` lines. | "This is the official QNX SDP 8.0 Raspberry Pi 5 buildfile. It defines the boot image: bootstrap, startup script, every file and link. One wrong edit, and you only find out after you flash the board." |
| 0:15–0:35 | `bootguard inspect reference/rpi5.build`, then `bootguard compare … rpi5.build vs rpi5.build --policy fixtures/rpi5-policy.json --strict`, then `$LASTEXITCODE` → `0`. | "BootGuard parses all 935 lines with no unsupported syntax. Against our team policy the known-good file passes in strict mode, so CI is green." |
| 0:35–1:05 | Show the edit list in `scripts/make_variation.py`. Run the compare against `rpi5-variation.build`; exit `1`. | "Now six ordinary-looking edits. BootGuard fails the gate with exit code 1 and names every one at its exact line: the commented-out watchdog kicker, the console link moved to another UART, reopen placed before the serial driver, the removed SD driver." |
| 1:05–1:20 | Point at the `BG101 spi-dwc` warning and the two `UNRESOLVED` lines. | "This SPI warning was not in the policy. BootGuard saw that the startup script still runs a binary the image no longer has. And the computed io-sock path is unresolved, because an unknown never counts as a pass." |
| 1:20–1:55 | Showcase, RPi5 example: the verdict tiles, a violation with highlighted baseline and candidate lines and its remediation, the severity filter, then scroll to **Startup order** (struck-out `wdtkick`, moved `reopen`). | "The workstation view shows the evidence side by side, the exact line to restore, and how the startup order changed between baseline and candidate." |
| 1:55–2:15 | **Analyze your files** tab: Load sample files, then Run analysis. Show the "computed live in your browser" status. | "This isn't a mock-up. The same Python engine runs right here in the browser through Pyodide, and your files never leave your machine." |
| 2:15–2:35 | GitHub: the CI run with annotations at file and line, `action.yml`, and the codelab page. | "In CI it is one step: a reusable action with annotations on the pull request. A codelab walks through the whole flow on the genuine BSP." |
| 2:35–2:45 | README "What was and was not tested". | "BootGuard is host-based static analysis for QNX SDP 8.0. mkifs, hardware boot and QNX runtime were not tested; it shortens the feedback loop before the hardware." |

Fallback: if the network is unavailable while recording, use the fixture example (original test files). Say on screen
that these are fixtures.
