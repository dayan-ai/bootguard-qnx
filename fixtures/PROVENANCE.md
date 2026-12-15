# Input provenance

| File | Origin | License | Kind |
|---|---|---|---|
| `fixtures/good.build` | Authored for BootGuard from the documented QNX SDP 8.0 buildfile syntax. Board, arguments and `app-supervisor` are fictional. | MIT (this repo) | Original test fixture |
| `fixtures/regression.build` | `good.build` with deliberate edits: SD driver entry removed, console link retargeted to `/dev/ser2`, `app-supervisor` moved above `waitfor /dev/sd0`, `/bin/ksh` destination made computed (`${SHELL_DIR}/ksh`), inline `/etc/app.conf` changed. | MIT (this repo) | Original test variation |
| `fixtures/policy.json` | Authored example policy for the fictional board. | MIT (this repo) | Original |
| `fixtures/rpi5-policy.json` | Authored example policy for the real RPi5 buildfile. Its rationale cites lines of that buildfile; it is not endorsed by QNX. | MIT (this repo) | Original |
| `reference/rpi5.build` (not committed) | Genuine QNX SDP 8.0 Raspberry Pi 5 BSP buildfile `images/rpi5.build`, fetched by `scripts/fetch_reference.py`. | Apache-2.0 (upstream repo) | **Genuine reference input** |
| `reference/rpi5-variation.build` (not committed) | Local variation of the genuine file produced by `scripts/make_variation.py` (6 exact, documented edits). | Derived locally, never published | Deliberate test variation |

## Genuine reference pin

- Repository: https://github.com/qnx/bsp_raspberrypi-bcm2712-rpi5 (official QNX organization, license reported by GitHub: Apache-2.0)
- Commit: `573dda1a1ca387551e5413eeb84db5a4721e5ce3` (2026-01-19)
- File: `images/rpi5.build`
- URL: https://raw.githubusercontent.com/qnx/bsp_raspberrypi-bcm2712-rpi5/573dda1a1ca387551e5413eeb84db5a4721e5ce3/images/rpi5.build
- SHA-256: `5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35` (33,769 bytes, 935 lines)

The upstream file is not copied into this repository. Judges can fetch it with `py -3 scripts/fetch_reference.py`,
which refuses to write it unless the SHA-256 matches. No SDK binaries, IFS images or credentials are included.
