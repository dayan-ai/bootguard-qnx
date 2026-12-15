"""Fetch the genuine QNX SDP 8.0 Raspberry Pi 5 BSP buildfile at a pinned commit and verify its SHA-256.

The file is NOT redistributed in this repository. It is downloaded from the official,
Apache-2.0 licensed repository https://github.com/qnx/bsp_raspberrypi-bcm2712-rpi5
into ./reference/ (git-ignored). Standard library only.

Usage (from the repository root):  py -3 scripts/fetch_reference.py
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

COMMIT = "573dda1a1ca387551e5413eeb84db5a4721e5ce3"
URL = f"https://raw.githubusercontent.com/qnx/bsp_raspberrypi-bcm2712-rpi5/{COMMIT}/images/rpi5.build"
SHA256 = "5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35"
MAX_BYTES = 2 * 1024 * 1024
DEST = Path(__file__).resolve().parent.parent / "reference" / "rpi5.build"


def main() -> int:
    with urllib.request.urlopen(URL, timeout=30) as response:  # fixed https URL, no user input
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        print("ERROR: download larger than expected; aborting")
        return 2
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        print(f"ERROR: SHA-256 mismatch: expected {SHA256}, got {digest}")
        return 2
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_bytes(data)
    print(f"OK {DEST.relative_to(DEST.parent.parent).as_posix()} sha256={digest} ({len(data)} bytes)")
    print(f"source {URL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
