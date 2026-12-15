"""Build the static showcase into _site/ with genuine reports produced by the BootGuard engine.

Precomputed examples are generated here by bootguard.api.analyze_bytes (the same function the CLI
uses). The bootguard package itself is copied to _site/engine/ so that the "Analyze your files" tab
runs the identical engine in the browser through Pyodide.

Usage (from the repository root, after fetch_reference.py and make_variation.py):
    py -3 scripts/build_site.py
    py -3 -m http.server 8000 -d _site
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bootguard import __version__  # noqa: E402
from bootguard.api import analyze_bytes  # noqa: E402
from bootguard.report import render_html, to_json  # noqa: E402

OUT = ROOT / "_site"
EXAMPLES = [
    {"id": "rpi5-variation", "title": "RPi5 BSP: genuine vs deliberate variation",
     "subtitle": "official QNX SDP 8.0 buildfile, 6 deliberate changes",
     "baseline": "reference/rpi5.build", "candidate": "reference/rpi5-variation.build",
     "policy": "fixtures/rpi5-policy.json",
     "provenance": "Baseline: genuine QNX SDP 8.0 Raspberry Pi 5 BSP buildfile (Apache-2.0, commit 573dda1a). "
                   "Candidate: the same file with deliberate edits from scripts/make_variation.py."},
    {"id": "fixture-regression", "title": "Fixture: example board regression",
     "subtitle": "original BootGuard test fixtures",
     "baseline": "fixtures/good.build", "candidate": "fixtures/regression.build", "policy": "fixtures/policy.json",
     "provenance": "Original BootGuard test fixtures (MIT); the board and application are fictional."},
    {"id": "rpi4-unchanged", "title": "RPi4 BSP: genuine, unchanged (strict)",
     "subtitle": "official QNX SDP 8.0 buildfile, no edits", "strict": True,
     "baseline": "reference/rpi4.build", "candidate": "reference/rpi4.build", "policy": "fixtures/rpi4-policy.json",
     "provenance": "Genuine QNX SDP 8.0 Raspberry Pi 4 BSP buildfile (Apache-2.0, commit 0e193945) compared "
                   "with itself in strict mode."},
]
SAMPLES = ("good.build", "regression.build", "policy.json")


def current_commit() -> str:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip() or "unknown"


def build_example(example: dict) -> dict:
    rel = (example["baseline"], example["candidate"], example["policy"])
    paths = [ROOT / p for p in rel]
    missing = [p for p, path in zip(rel, paths) if not path.is_file()]
    if missing:
        raise SystemExit(f"missing inputs for {example['id']}: {missing}; run fetch_reference.py and make_variation.py")
    strict = example.get("strict", False)
    report = analyze_bytes(*(p.read_bytes() for p in paths), names=rel, strict=strict)
    target = OUT / "data" / example["id"]
    target.mkdir(parents=True)
    for name, text in (("report.json", to_json(report)), ("report.html", render_html(report))):
        with (target / name).open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    command = (f"bootguard compare --baseline {rel[0]} --candidate {rel[1]} --policy {rel[2]} --out out"
               + (" --strict" if strict else ""))
    print(f"{example['id']}: {report['result']['status']} exit {report['result']['exit_code']}")
    return {key: example[key] for key in ("id", "title", "subtitle", "provenance")} | {
        "command": command, "exit_code": report["result"]["exit_code"]}


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "site", OUT)
    meta = {"engine_version": __version__, "commit": current_commit(),
            "examples": [build_example(example) for example in EXAMPLES]}
    engine_dir = OUT / "engine" / "bootguard"
    engine_dir.mkdir(parents=True)
    files = sorted(p.name for p in (ROOT / "bootguard").glob("*.py"))
    for name in files:
        shutil.copyfile(ROOT / "bootguard" / name, engine_dir / name)
    (OUT / "engine" / "manifest.json").write_text(json.dumps({"files": files}, indent=2) + "\n", encoding="utf-8")
    (OUT / "samples").mkdir()
    for name in SAMPLES:
        shutil.copyfile(ROOT / "fixtures" / name, OUT / "samples" / name)
    (OUT / "examples.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"OK built {OUT.relative_to(ROOT).as_posix()}/ (engine {__version__}, commit {meta['commit'][:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
