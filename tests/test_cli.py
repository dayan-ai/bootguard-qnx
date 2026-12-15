import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from bootguard.__main__ import main

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
REFERENCE = ROOT / "reference"


def compare(baseline: Path, candidate: Path, policy: Path, out: Path, *extra: str) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = main(["compare", "--baseline", str(baseline), "--candidate", str(candidate),
                     "--policy", str(policy), "--out", str(out), *extra])
    return code, buffer.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_good_vs_good_exits_0(self):
        code, text = compare(FIXTURES / "good.build", FIXTURES / "good.build", FIXTURES / "policy.json", self.out)
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("BootGuard PASS"))
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["result"]["counts"], {"violation": 0, "warning": 0, "unresolved": 0, "pass": 9})
        self.assertEqual(report["changes"], [])

    def test_regression_exits_1_and_reports_exact_lines(self):
        code, text = compare(FIXTURES / "good.build", FIXTURES / "regression.build", FIXTURES / "policy.json",
                             self.out, "--triage-packet")
        self.assertEqual(code, 1, text)
        report = json.loads((self.out / "report.json").read_text("utf-8"))
        results = {f["id"]: f["category"] for f in report["findings"]}
        self.assertEqual(results["T4-sdmmc"], "violation")
        self.assertEqual(results["L2-console"], "violation")
        self.assertEqual(results["O1-app-after-sd0"], "violation")
        self.assertEqual(results["T2-shell"], "unresolved")
        self.assertEqual(results["BG101:/bin/slogger2"], "warning")
        self.assertEqual(results["BG102:startup-script:ksh &"], "warning")
        self.assertIn("[type=link] /dev/console=/dev/ser2", text)
        self.assertTrue((self.out / "triage.md").is_file())
        script = next(b for b in report["startup"] if b["name"] == "startup-script")
        self.assertIn("moved", {row["status"] for row in script["candidate"]})

    def test_strict_mode_and_annotations(self):
        bad = self.out / "only-warning.build"
        text = (FIXTURES / "good.build").read_text("utf-8").replace("/bin/slogger2=slogger2\n", "")
        bad.write_text(text, encoding="utf-8")
        code, _ = compare(FIXTURES / "good.build", bad, FIXTURES / "policy.json", self.out / "a")
        self.assertEqual(code, 0)
        code, text = compare(FIXTURES / "good.build", bad, FIXTURES / "policy.json", self.out / "b", "--strict",
                             "--github-annotations")
        self.assertEqual(code, 1)
        self.assertIn("::warning file=", text)
        self.assertIn("BG101", text)

    def test_output_is_byte_identical_across_runs(self):
        args = (FIXTURES / "good.build", FIXTURES / "regression.build", FIXTURES / "policy.json")
        compare(*args, self.out / "a", "--triage-packet")
        compare(*args, self.out / "b", "--triage-packet")
        for name in ("report.json", "report.html", "triage.md"):
            self.assertEqual((self.out / "a" / name).read_bytes(), (self.out / "b" / name).read_bytes(), name)

    def test_html_escapes_untrusted_buildfile_text(self):
        evil = self.out / "evil.build"
        text = (FIXTURES / "good.build").read_text("utf-8").replace(
            "[type=link] /dev/console=/dev/ser1", "[type=link] /dev/console=<script>alert(1)</script>")
        evil.write_text(text, encoding="utf-8")
        code, _ = compare(FIXTURES / "good.build", evil, FIXTURES / "policy.json", self.out)
        self.assertEqual(code, 1)
        html = (self.out / "report.html").read_text("utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_invalid_inputs_exit_2(self):
        broken = self.out / "broken.build"
        broken.write_text("/etc/x = {\nno close\n", encoding="utf-8")
        code, text = compare(FIXTURES / "good.build", broken, FIXTURES / "policy.json", self.out)
        self.assertEqual(code, 2, text)
        self.assertIn("never closed", text)
        code, _ = compare(FIXTURES / "good.build", FIXTURES / "good.build", self.out / "nope.json", self.out)
        self.assertEqual(code, 2)

    @unittest.skipUnless((REFERENCE / "rpi5.build").is_file(), "run scripts/fetch_reference.py first")
    def test_real_rpi5_reference(self):
        policy = FIXTURES / "rpi5-policy.json"
        code, text = compare(REFERENCE / "rpi5.build", REFERENCE / "rpi5.build", policy, self.out / "same")
        self.assertEqual(code, 0, text)
        variation = REFERENCE / "rpi5-variation.build"
        if variation.is_file():
            code, text = compare(REFERENCE / "rpi5.build", variation, policy, self.out / "var")
            self.assertEqual(code, 1, text)
            report = json.loads((self.out / "var" / "report.json").read_text("utf-8"))
            self.assertEqual(report["result"]["counts"], {"violation": 4, "warning": 1, "unresolved": 2, "pass": 5})

    @unittest.skipUnless((REFERENCE / "rpi4.build").is_file(), "run scripts/fetch_reference.py first")
    def test_real_rpi4_reference(self):
        code, text = compare(REFERENCE / "rpi4.build", REFERENCE / "rpi4.build", FIXTURES / "rpi4-policy.json",
                             self.out / "rpi4")
        self.assertEqual(code, 0, text)


if __name__ == "__main__":
    unittest.main()
