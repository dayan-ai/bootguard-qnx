"""Fetch genuine QNX SDP 8.0 BSP buildfiles at pinned commits and verify their SHA-256.

The files are NOT redistributed in this repository. They are downloaded from the official,
Apache-2.0 licensed QNX repositories into ./reference/ (git-ignored). Standard library only.

Usage (from the repository root):  py -3 scripts/fetch_reference.py
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

REFERENCES = [
    {   # official Raspberry Pi 5 BSP, Apache-2.0
        "name": "rpi5.build",
        "url": "https://raw.githubusercontent.com/qnx/bsp_raspberrypi-bcm2712-rpi5/"
               "573dda1a1ca387551e5413eeb84db5a4721e5ce3/images/rpi5.build",
        "sha256": "5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35",
    },
    {   # official Raspberry Pi 4 BSP, Apache-2.0
        "name": "rpi4.build",
        "url": "https://raw.githubusercontent.com/qnx/bsp_raspberrypi-bcm2711-rpi4/"
               "0e193945ce81c39845ebaec915d6b538bc5a8461/images/rpi4.build",
        "sha256": "933b999fcd8918defcadc4751cf8b18fc97b825774235a56501f260dbbff9c33",
    },
]
MAX_BYTES = 2 * 1024 * 1024
DEST_DIR = Path(__file__).resolve().parent.parent / "reference"


def fetch(ref: dict) -> bool:
    with urllib.request.urlopen(ref["url"], timeout=30) as response:  # fixed https URL, no user input
        data = response.read(MAX_BYTES + 1)
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > MAX_BYTES or digest != ref["sha256"]:
        print(f"ERROR {ref['name']}: SHA-256 mismatch or oversized download (got {digest})")
        return False
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    (DEST_DIR / ref["name"]).write_bytes(data)
    print(f"OK reference/{ref['name']} sha256={digest} ({len(data)} bytes) from {ref['url']}")
    return True


def main() -> int:
    results = [fetch(ref) for ref in REFERENCES]
    return 0 if all(results) else 2


if __name__ == "__main__":
    sys.exit(main())
