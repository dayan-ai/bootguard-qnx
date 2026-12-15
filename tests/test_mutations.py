"""Independent single mutations, benign changes and negative cases against the fixtures and genuine inputs."""
import unittest
from pathlib import Path

from bootguard.api import analyze_bytes

ROOT = Path(__file__).resolve().parent.parent
GOOD = (ROOT / "fixtures" / "good.build").read_text(encoding="utf-8")
POLICY = (ROOT / "fixtures" / "policy.json").read_bytes()
REFERENCE = ROOT / "reference"


def run(candidate: str, baseline: str = GOOD, policy: bytes = POLICY, strict: bool = False) -> dict:
    return analyze_bytes(baseline.encode(), candidate.encode(), policy, strict=strict)


def non_passing(report: dict) -> dict[str, str]:
    return {f["id"]: f["category"] for f in report["findings"] if f["category"] != "pass"}


def mutate(old: str, new: str) -> str:
    assert GOOD.count(old) == 1, old
    return GOOD.replace(old, new)


# (name, old, new, expected non-passing findings {id: category}, expected exit)
MUTATIONS = [
    ("remove boot-critical app", "[perms=0755] /usr/bin/app-supervisor=${PROJECT_ROOT}/bin/app-supervisor\n", "",
     {"T1-app": "violation"}, 1),
    ("remove loader", "ldqnx-64.so.2=ldqnx-64.so.2\n", "", {"T3-loader": "violation"}, 1),
    ("retarget sh link", "[type=link] /bin/sh=/bin/ksh", "[type=link] /bin/sh=/bin/bash", {"L1-sh": "violation"}, 1),
    ("link becomes a file", "[type=link] /dev/console=/dev/ser1", "/dev/console=ser1", {"L2-console": "violation"}, 1),
    ("comment out logger step", "    slogger2\n    pipe\n", "    # slogger2\n    pipe\n", {"S1-slogger": "violation"}, 1),
    ("drop waitfor sd0", "    waitfor /dev/sd0 10\n", "", {"O1-app-after-sd0": "violation"}, 1),
    ("console reopen before driver", "    devc-ser8250 -e -b115200 0x10000000,33\n    waitfor /dev/ser1\n    reopen /dev/ser1\n",
     "    reopen /dev/ser1\n    devc-ser8250 -e -b115200 0x10000000,33\n    waitfor /dev/ser1\n",
     {"O2-console": "violation"}, 1),
    ("remove pipe binary (inferred dependency)", "/sbin/pipe=pipe\n", "", {"BG101:/sbin/pipe": "warning"}, 0),
    ("computed app destination", "/usr/bin/app-supervisor=", "${APP_DIR}/app-supervisor=",
     {"T1-app": "unresolved", "BG201:unresolved-target:50": "unresolved"}, 2),
]

BENIGN = [
    ("comments and blank lines", lambda t: t.replace("## Console\n", "## Console (serial)\n\n# extra note\n")),
    ("whitespace and trailing comment", lambda t: t.replace("/bin/ksh=ksh", "  /bin/ksh=ksh   # shell")),
    ("CRLF line endings and BOM", lambda t: "﻿" + t.replace("\n", "\r\n")),
    ("reorder file entries", lambda t: t.replace("/bin/waitfor=waitfor\n/bin/slogger2=slogger2\n",
                                                 "/bin/slogger2=slogger2\n/bin/waitfor=waitfor\n")),
    ("add an unrelated file", lambda t: t + "/usr/bin/extra-tool=extra-tool\n"),
]


class MutationTests(unittest.TestCase):
    def test_each_mutation_triggers_only_its_rule(self):
        for name, old, new, expected, code in MUTATIONS:
            with self.subTest(name):
                report = run(mutate(old, new))
                self.assertEqual(non_passing(report), expected)
                self.assertEqual(report["result"]["exit_code"], code)

    def test_benign_changes_pass_strict(self):
        for name, change in BENIGN:
            with self.subTest(name):
                report = run(change(GOOD), strict=True)
                self.assertEqual(non_passing(report), {})
                self.assertEqual(report["result"]["exit_code"], 0)


class NegativeTests(unittest.TestCase):
    def test_invalid_inputs_exit_2_without_findings(self):
        cases = {
            "unclosed block": (GOOD.replace("watchdog=on\n}\n", "watchdog=on\n"), POLICY),
            "binary candidate": ("a\x00b", POLICY),
            "policy without checks": (GOOD, b'{"schema": "bootguard-policy/1"}'),
            "policy bad severity": (GOOD, b'{"schema": "bootguard-policy/1", "required_targets": '
                                          b'[{"id": "A", "path": "/a", "severity": "fatal"}]}'),
            "policy unknown auto rule": (GOOD, b'{"schema": "bootguard-policy/1", "auto_checks": {"BG999": "off"}, '
                                               b'"required_targets": [{"id": "A", "path": "/a"}]}'),
        }
        for name, (candidate, policy) in cases.items():
            with self.subTest(name):
                report = run(candidate, policy=policy)
                self.assertEqual(report["result"]["exit_code"], 2)
                self.assertEqual(report["result"]["status"], "INVALID")
                self.assertEqual(report["findings"], [])

    def test_missing_script_block_is_a_violation(self):
        cand = GOOD[:GOOD.index("[+script]")] + GOOD[GOOD.index("[uid=0 gid=0]"):]
        report = run(cand)
        self.assertEqual(non_passing(report)["S1-slogger"], "violation")


@unittest.skipUnless((REFERENCE / "rpi5.build").is_file() and (REFERENCE / "rpi4.build").is_file(),
                     "run scripts/fetch_reference.py first")
class GenuineInputTests(unittest.TestCase):
    def test_genuine_files_parse_fully_and_benign_reformatting_passes_strict(self):
        for name, policy in (("rpi5.build", "rpi5-policy.json"), ("rpi4.build", "rpi4-policy.json")):
            with self.subTest(name):
                text = (REFERENCE / name).read_text(encoding="utf-8")
                policy_bytes = (ROOT / "fixtures" / policy).read_bytes()
                same = analyze_bytes(text.encode(), text.encode(), policy_bytes, strict=True)
                self.assertEqual(same["inputs"]["baseline"]["issues"], [])
                self.assertEqual(same["result"]["exit_code"], 0)
                benign = "﻿" + text.replace("\n", "\r\n").replace("\r\n\r\n", "\r\n\r\n## reviewed\r\n\r\n", 1)
                report = analyze_bytes(text.encode(), benign.encode(), policy_bytes, strict=True)
                self.assertEqual(non_passing(report), {})


if __name__ == "__main__":
    unittest.main()
