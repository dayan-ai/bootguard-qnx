import json
import unittest

from bootguard.api import analyze_bytes

BASE = """\
[virtual=aarch64le,raw] boot = {
    startup-x -v
    PATH=/proc/boot:/bin:/sbin procnto-smp-instr -v
}
[+script] startup-script = {
    slogger2
    devb-sd blk cache=1m
    waitfor /dev/sd0
    sh -c "app-main -c /etc/app.conf"
    reopen /dev/ser1
    [+session] ksh &
}
/bin/slogger2=slogger2
/sbin/devb-sd=devb-sd
/bin/app-main=app-main
/bin/ksh=ksh
/etc/app.conf = {
x=1
}
"""
POLICY = {"schema": "bootguard-policy/1", "required_targets": [{"id": "T", "path": "/bin/ksh"}]}


def analyze(candidate: str, policy: dict | None = None, strict: bool = False) -> dict:
    return analyze_bytes(BASE.encode(), candidate.encode(), json.dumps(policy or POLICY).encode(), strict=strict)


def ids(report: dict, category: str | None = None) -> set[str]:
    return {f["id"] for f in report["findings"] if category is None or f["category"] == category}


class DependencyTests(unittest.TestCase):
    def test_removed_program_found_via_search_path(self):
        report = analyze(BASE.replace("/bin/slogger2=slogger2\n", ""))
        self.assertIn("BG101:/bin/slogger2", ids(report, "warning"))
        self.assertEqual(report["result"]["exit_code"], 0)

    def test_program_inside_sh_c_and_absolute_path_argument(self):
        report = analyze(BASE.replace("/bin/app-main=app-main\n", "").replace("/etc/app.conf = {\nx=1\n}\n", ""))
        self.assertTrue({"BG101:/bin/app-main", "BG101:/etc/app.conf"} <= ids(report, "warning"))

    def test_builtins_and_never_provided_programs_are_ignored(self):
        cand = BASE.replace("    slogger2\n", "    slogger2\n    display_msg hello\n    unknown-tool\n")
        self.assertEqual(ids(analyze(cand)), {"T"})

    def test_computed_destination_makes_dependency_unresolved(self):
        report = analyze(BASE.replace("/bin/slogger2=slogger2", "${BIN}/slogger2=slogger2"))
        self.assertIn("BG101:/bin/slogger2", ids(report, "unresolved"))

    def test_auto_check_levels(self):
        cand = BASE.replace("/bin/slogger2=slogger2\n", "")
        off = analyze(cand, {**POLICY, "auto_checks": {"BG101": "off"}})
        self.assertNotIn("BG101:/bin/slogger2", ids(off))
        error = analyze(cand, {**POLICY, "auto_checks": {"BG101": "error"}})
        self.assertIn("BG101:/bin/slogger2", ids(error, "violation"))
        self.assertEqual(error["result"]["exit_code"], 1)


class BarrierTests(unittest.TestCase):
    def test_step_moved_above_waitfor_is_flagged(self):
        cand = BASE.replace('    waitfor /dev/sd0\n    sh -c "app-main -c /etc/app.conf"\n',
                            '    sh -c "app-main -c /etc/app.conf"\n    waitfor /dev/sd0\n')
        report = analyze(cand)
        finding = next(f for f in report["findings"] if f["rule_id"] == "BG102")
        self.assertEqual(finding["category"], "warning")
        self.assertIn("waitfor /dev/sd0", finding["detail"])
        self.assertEqual([e["line"] for e in finding["candidate"]], [8, 9])

    def test_removed_barrier_is_reported_once(self):
        report = analyze(BASE.replace("    waitfor /dev/sd0\n", ""))
        barrier = [f for f in report["findings"] if f["rule_id"] == "BG102"]
        self.assertEqual([f["id"] for f in barrier], ["BG102:startup-script:removed:waitfor /dev/sd0"])
        self.assertEqual(barrier[0]["baseline"][0]["line"], 8)

    def test_moving_a_step_later_is_not_flagged(self):
        cand = BASE.replace("    slogger2\n", "").replace("    [+session] ksh &\n", "    [+session] ksh &\n    slogger2\n")
        self.assertFalse(any(f["rule_id"] == "BG102" for f in analyze(cand)["findings"]))

    def test_declared_ordering_failure_suppresses_duplicate_auto_finding(self):
        policy = {**POLICY, "ordering": [{"id": "O", "before": "waitfor /dev/sd0", "after": "sh -c"}]}
        report = analyze(BASE.replace("    waitfor /dev/sd0\n", ""), policy)
        self.assertEqual(ids(report, "violation"), {"O"})
        self.assertFalse(any(f["rule_id"] == "BG102" for f in report["findings"]))


class CoverageTests(unittest.TestCase):
    def test_new_include_and_duplicate_are_reported(self):
        cand = BASE + "[+include] extra.build\n/bin/ksh=ksh2\n"
        report = analyze(cand)
        self.assertTrue(any(i.startswith("BG201:include") for i in ids(report, "unresolved")))
        self.assertTrue(any(i.startswith("BG202:") for i in ids(report, "warning")))
        self.assertEqual(report["result"]["exit_code"], 2)  # T is unresolved (duplicate), no violation

    def test_strict_fails_on_warnings_and_unresolved(self):
        cand = BASE.replace("/bin/slogger2=slogger2\n", "")
        self.assertEqual(analyze(cand)["result"]["exit_code"], 0)
        self.assertEqual(analyze(cand, strict=True)["result"]["exit_code"], 1)

    def test_baseline_issues_are_not_reported_as_new(self):
        base_with_gap = BASE + "${X}/tool=tool\n"
        report = analyze_bytes(base_with_gap.encode(), base_with_gap.encode(), json.dumps(POLICY).encode())
        self.assertEqual(ids(report), {"T"})


if __name__ == "__main__":
    unittest.main()
