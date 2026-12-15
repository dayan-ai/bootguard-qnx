import unittest

from bootguard.parser import parse_text
from bootguard.rules import PolicyError, evaluate, exit_code, parse_policy

BASE = """\
[+script] startup-script = {
    devb-sdmmc-x
    waitfor /dev/sd0
    app-main &
}
[type=link] /bin/sh=/bin/ksh
/bin/ksh=ksh
/usr/bin/app-main=app-main
"""

POLICY = parse_policy({
    "schema": "bootguard-policy/1",
    "required_targets": [{"id": "A", "path": "/usr/bin/app-main"}],
    "required_links": [{"id": "B", "path": "/bin/sh"}],
    "required_steps": [{"id": "D", "match": "devb-sdmmc-x"}],
    "ordering": [{"id": "C", "before": "waitfor /dev/sd0", "after": "app-main"}],
})


def run(candidate_text: str, base_text: str = BASE):
    findings = evaluate(POLICY, parse_text(base_text, "base"), parse_text(candidate_text, "cand"))
    return {f.id: f for f in findings}


class RuleTests(unittest.TestCase):
    def test_unchanged_candidate_passes(self):
        findings = run(BASE)
        self.assertEqual({f.result for f in findings.values()}, {"pass"})
        self.assertEqual(exit_code(tuple(findings.values()), []), 0)

    def test_removed_target_fails_with_baseline_anchor(self):
        f = run(BASE.replace("/usr/bin/app-main=app-main\n", ""))["A"]
        self.assertEqual(f.result, "fail")
        self.assertEqual(f.candidate, ())
        self.assertEqual((f.baseline[0].line, f.baseline[0].text), (8, "/usr/bin/app-main=app-main"))

    def test_retargeted_link_shows_both_paths(self):
        f = run(BASE.replace("/bin/sh=/bin/ksh", "/bin/sh=/bin/bash"))["B"]
        self.assertEqual(f.result, "fail")
        self.assertIn("/bin/ksh", f.detail)
        self.assertIn("/bin/bash", f.detail)

    def test_link_replaced_by_file_fails(self):
        self.assertEqual(run(BASE.replace("[type=link] /bin/sh=/bin/ksh", "/bin/sh=ksh"))["B"].result, "fail")

    def test_ordering_violation_and_missing_step(self):
        swapped = BASE.replace("    waitfor /dev/sd0\n    app-main &\n", "    app-main &\n    waitfor /dev/sd0\n")
        f = run(swapped)["C"]
        self.assertEqual(f.result, "fail")
        self.assertEqual([e.line for e in f.candidate], [4, 3])
        self.assertEqual(run(BASE.replace("    waitfor /dev/sd0\n", ""))["C"].result, "fail")
        self.assertEqual(run(BASE.replace("    devb-sdmmc-x\n", "    # devb-sdmmc-x\n"))["D"].result, "fail")

    def test_computed_destination_makes_absence_unknown(self):
        cand = BASE.replace("/usr/bin/app-main=app-main", "${APP_DIR}/app-main=app-main")
        findings = run(cand)
        self.assertEqual(findings["A"].result, "unknown")
        self.assertEqual(exit_code(tuple(findings.values()), []), 2)

    def test_include_makes_absence_unknown(self):
        cand = BASE.replace("/usr/bin/app-main=app-main", "[+include] extra.build")
        self.assertEqual(run(cand)["A"].result, "unknown")

    def test_duplicate_destination_is_unknown(self):
        self.assertEqual(run(BASE + "/usr/bin/app-main=other\n")["A"].result, "unknown")

    def test_violation_and_unknown_together_exit_1(self):
        cand = BASE.replace("/usr/bin/app-main=app-main", "${APP_DIR}/app-main=app-main").replace("/bin/ksh\n", "/x\n")
        findings = tuple(run(cand).values())
        self.assertEqual({f.result for f in findings} >= {"fail", "unknown"}, True)
        self.assertEqual(exit_code(findings, []), 1)

    def test_pre_existing_violation_is_labelled(self):
        broken = BASE.replace("/usr/bin/app-main=app-main\n", "")
        f = run(broken, base_text=broken)["A"]
        self.assertEqual((f.result, f.baseline_result), ("fail", "fail"))
        self.assertIn("pre-existing", f.detail)

    def test_policy_validation(self):
        bad = [
            [],
            {"schema": "x", "required_targets": [{"id": "A", "path": "/a"}]},
            {"schema": "bootguard-policy/1"},
            {"schema": "bootguard-policy/1", "required_targets": [{"id": "A", "path": "relative"}]},
            {"schema": "bootguard-policy/1", "required_targets": [{"id": "A", "path": "/a", "extra": 1}]},
            {"schema": "bootguard-policy/1", "required_targets": [{"id": "A", "path": "/a"}, {"id": "A", "path": "/b"}]},
            {"schema": "bootguard-policy/1", "typo": []},
        ]
        for obj in bad:
            with self.assertRaises(PolicyError):
                parse_policy(obj)


if __name__ == "__main__":
    unittest.main()
