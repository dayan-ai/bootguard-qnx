# Input provenance

| File | Origin | License | Kind |
|---|---|---|---|
| `fixtures/good.build` | Authored for BootGuard from the documented QNX SDP 8.0 buildfile syntax. Board, arguments and `app-supervisor` are fictional. | MIT (this repo) | Original test fixture |
| `fixtures/regression.build` | `good.build` with deliberate edits (listed below). | MIT (this repo) | Original test variation |
| `fixtures/policy.json` | Example policy for the fictional board. | MIT (this repo) | Original |
| `fixtures/rpi5-policy.json`, `fixtures/rpi4-policy.json` | Example policies for the real RPi5 and RPi4 buildfiles. The rationale cites lines of those files; QNX has not endorsed them. | MIT (this repo) | Original |
| `reference/rpi5.build` (not committed) | Genuine QNX SDP 8.0 Raspberry Pi 5 BSP `images/rpi5.build`, fetched by `scripts/fetch_reference.py`. | Apache-2.0 (upstream) | **Genuine reference input** |
| `reference/rpi4.build` (not committed) | Genuine QNX SDP 8.0 Raspberry Pi 4 BSP `images/rpi4.build`, fetched by `scripts/fetch_reference.py`. | Apache-2.0 (upstream) | **Genuine reference input** |
| `reference/rpi5-variation.build` (not committed) | Local variation of the genuine RPi5 file, produced by `scripts/make_variation.py`. | Derived locally | Deliberate test variation |

The `regression.build` edits:

1. Removed the SD driver entry.
2. Retargeted the console link to `/dev/ser2`.
3. Moved `app-supervisor` above `waitfor /dev/sd0`.
4. Moved the session shell above `reopen /dev/ser1`.
5. Removed `/bin/slogger2`.
6. Made the `/bin/ksh` destination computed (`${SHELL_DIR}/ksh`).
7. Changed the inline `/etc/app.conf`.

The `rpi5-variation.build` changes, each applied as an exact single-match edit:

1. `wdtkick` commented out.
2. `/dev/console` points at `/dev/ser4`.
3. `reopen /dev/ser10` moved above the serial driver.
4. `/sbin/devb-sdmmc-bcm2712` removed.
5. `/sbin/spi-dwc` removed.
6. `/sbin/io-sock` changed to `${NET_SBIN}/io-sock`.

## Genuine reference pins

| File | Repository | Commit | SHA-256 |
|---|---|---|---|
| `images/rpi5.build` | https://github.com/qnx/bsp_raspberrypi-bcm2712-rpi5 | `573dda1a1ca387551e5413eeb84db5a4721e5ce3` (2026-01-19) | `5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35` |
| `images/rpi4.build` | https://github.com/qnx/bsp_raspberrypi-bcm2711-rpi4 | `0e193945ce81c39845ebaec915d6b538bc5a8461` (2026-01-16) | `933b999fcd8918defcadc4751cf8b18fc97b825774235a56501f260dbbff9c33` |

Both repositories belong to the official `qnx` GitHub organization, and GitHub reports their license as Apache-2.0.

The upstream files are **not committed** to this repository. `scripts/fetch_reference.py` downloads them and refuses to
write a file whose SHA-256 differs.

The generated showcase reports (GitHub Pages) contain short excerpts of these files, about ±3 lines around each cited
line plus the startup-script command list. Those excerpts are attributed to the upstream BSPs under Apache-2.0, and the
footer marks the variation as a deliberate local modification.

No SDK binaries, IFS images or credentials are included anywhere.
