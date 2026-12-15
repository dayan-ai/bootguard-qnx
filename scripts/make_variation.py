"""Create a deliberate local variation of the fetched RPi5 buildfile for the BootGuard evidence run.

Each edit must match exactly once or the script aborts, so the variation is reproducible.
Output: reference/rpi5-variation.build (git-ignored, never published).

Usage (from the repository root, after fetch_reference.py):  py -3 scripts/make_variation.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent.parent / "reference"
SOURCE = REFERENCE / "rpi5.build"
DEST = REFERENCE / "rpi5-variation.build"

SERIAL_MSG = '    display_msg "Starting serial driver (/dev/ser10)"\n'
REOPEN = "    reopen /dev/ser10\n"

# (description, old text, new text) applied in order
EDITS = [
    ("comment out the watchdog kicker in the startup script",
     "    wdtkick -W0x24:0x5A028E4C -W0x1c:0x5A000020\n",
     "    # wdtkick -W0x24:0x5A028E4C -W0x1c:0x5A000020\n"),
    ("retarget the console link from ser10 to ser4",
     "[type=link] /dev/console=/dev/ser10\n",
     "[type=link] /dev/console=/dev/ser4\n"),
    ("remove 'reopen /dev/ser10' from its original place", REOPEN, ""),
    ("re-insert 'reopen /dev/ser10' before the serial driver starts", SERIAL_MSG, REOPEN + SERIAL_MSG),
    ("remove the SD/eMMC block driver from the image",
     "/sbin/devb-sdmmc-bcm2712=devb-sdmmc-bcm2712\n", ""),
    ("remove the SPI driver binary that the startup script still runs",
     "/sbin/spi-dwc=spi-dwc\n", ""),
    ("make the io-sock destination computed (unresolvable statically)",
     "/sbin/io-sock=io-sock\n", "${NET_SBIN}/io-sock=io-sock\n"),
]


def main() -> int:
    if not SOURCE.is_file():
        print("ERROR: run scripts/fetch_reference.py first")
        return 2
    text = SOURCE.read_text(encoding="utf-8").replace("\r\n", "\n")
    for description, old, new in EDITS:
        count = text.count(old)
        if count != 1:
            print(f"ERROR: edit '{description}' matched {count} times; expected exactly 1")
            return 2
        text = text.replace(old, new)
        print(f"applied: {description}")
    DEST.write_text(text, encoding="utf-8", newline="\n")
    print(f"OK wrote reference/{DEST.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
