import tempfile
import unittest
from pathlib import Path

from bootguard.parser import MAX_INPUT_BYTES, InputError, load_buildfile, parse_text

SAMPLE = """\
# comment
[virtual=aarch64le,raw] boot = {
    startup-x -v
    PATH=/proc/boot procnto-smp-instr -v
}
[+script] startup-script = {
    SYSNAME=nto
    # commented-out-step
    [+session] ksh &
    waitfor   /dev/sd0
}
[uid=0 gid=0]
[type=link] /bin/sh=/bin/ksh
[type=link] /etc/ssh = /dev/shmem
/bin/ksh=ksh    # trailing comment
libc.so
[perms=0644] /etc/hosts = {
127.0.0.1 localhost
}
"""


class ParserTests(unittest.TestCase):
    def test_mappings_links_and_relative_targets(self):
        doc = parse_text(SAMPLE, "s.build")
        by_target = {e.target: e for e in doc.entries}
        self.assertEqual(by_target["/bin/sh"].kind, "link")
        self.assertEqual(by_target["/bin/sh"].source, "/bin/ksh")
        self.assertEqual(by_target["/etc/ssh"].source, "/dev/shmem")
        self.assertEqual(by_target["/bin/ksh"].source, "ksh")
        self.assertIn("/proc/boot/libc.so", by_target)
        self.assertIsNone(by_target["/proc/boot/libc.so"].source)
        self.assertEqual(by_target["/etc/hosts"].kind, "inline")
        self.assertEqual(doc.errors, ())
        self.assertEqual(doc.issues, ())

    def test_bootstrap_and_startup_script_are_separate_blocks(self):
        doc = parse_text(SAMPLE, "s.build")
        kinds = {b.name: b.kind for b in doc.blocks}
        self.assertEqual(kinds["boot"], "bootstrap")
        self.assertEqual(kinds["startup-script"], "script")
        script = next(b for b in doc.blocks if b.kind == "script")
        commands = [(s.kind, s.command) for s in script.steps]
        self.assertEqual(commands, [("env", "SYSNAME=nto"), ("command", "ksh &"), ("command", "waitfor /dev/sd0")])
        self.assertEqual(script.steps[-1].line, 10)
        boot = next(b for b in doc.blocks if b.kind == "bootstrap")
        self.assertEqual(boot.steps[1].command, "procnto-smp-instr -v")
        self.assertNotIn("/proc/boot/startup-script", {e.target for e in doc.entries})

    def test_crlf_bom_and_spacing_give_same_model(self):
        plain = parse_text(SAMPLE, "a")
        variant = parse_text("\ufeff" + SAMPLE.replace("\n", "\r\n").replace("/bin/ksh=ksh", "\t/bin/ksh=ksh  "), "a")
        self.assertEqual([(e.target, e.source, e.line) for e in plain.entries],
                         [(e.target, e.source, e.line) for e in variant.entries])
        self.assertEqual(plain.blocks[1].steps[2].command, variant.blocks[1].steps[2].command)

    def test_absolute_targets_are_preserved_and_prefix_applies_to_relative(self):
        doc = parse_text("[prefix=/opt/app] tool=tool\n/usr//bin/x=x\n", "p")
        self.assertEqual([e.target for e in doc.entries], ["/opt/app/tool", "/usr/bin/x"])

    def test_malformed_braces_are_errors(self):
        self.assertEqual(parse_text("/etc/x = {\nabc\n", "m").errors[0].code, "unclosed-block")
        self.assertEqual(parse_text("}\n", "m").errors[0].code, "stray-close-brace")
        self.assertEqual(parse_text("[uid=0 /bin/x=x\n", "m").errors[0].code, "bad-attribute")

    def test_variables_are_not_block_braces(self):
        doc = parse_text("/etc/env = {\nPATH=${QNX_TARGET}/bin\n}\n/bin/y=${QNX_TARGET}/y\n", "v")
        self.assertEqual(doc.errors, ())
        self.assertEqual(doc.issues, ())
        self.assertEqual(doc.blocks[0].end_line, 3)

    def test_unescaped_brace_inside_block_is_flagged(self):
        doc = parse_text("/etc/f = {\necho }\nok \\}\n}\n", "b")
        self.assertEqual([(i.line, i.code) for i in doc.issues], [(2, "unescaped-brace")])

    def test_unresolved_include_and_conditional_are_recorded(self):
        text = "[+include] ${BSP}/extra.build\n#ifdef DEBUG\n${DIR}/tool=tool\nfoo bar baz\n"
        codes = [i.code for i in parse_text(text, "u").issues]
        self.assertEqual(codes, ["include", "preprocessor", "unresolved-target", "unsupported-line"])

    def test_duplicate_destinations_are_flagged(self):
        doc = parse_text("/bin/sh=ksh\n[type=link] /bin/sh=/bin/ksh\n", "d")
        self.assertEqual([(i.line, i.code) for i in doc.issues], [(2, "duplicate-destination")])

    def test_load_rejects_oversized_binary_and_bad_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = {"big": b"a" * (MAX_INPUT_BYTES + 1), "bin": b"a\x00b", "enc": b"\xff\xfe\xfa"}
            for name, data in cases.items():
                path = Path(tmp, name)
                path.write_bytes(data)
                with self.assertRaises(InputError):
                    load_buildfile(path, name)
            with self.assertRaises(InputError):
                load_buildfile(Path(tmp, "missing"), "missing")


if __name__ == "__main__":
    unittest.main()
