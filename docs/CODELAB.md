# Preventing QNX Boot Configuration Regressions with Semantic Analysis and CI

A hands-on codelab for QNX SDP 8.0. **Duration:** about 30 minutes.
**Cost:** $0. **Needs:** Windows or Linux with Python 3.11+ and git.
**Does not need:** the QNX SDK, a VM or a board.

## What you will build

A pull-request gate for a QNX boot image. It catches a broken buildfile **before** anyone runs `mkifs`, flashes an SD
card or boots a board:

- a removed driver
- a retargeted console link
- a commented-out watchdog kicker
- a service that now starts before the device it needs

You will use the **official QNX SDP 8.0 Raspberry Pi 5 BSP buildfile** as the known-good baseline, deliberate local
modifications as the regression, and BootGuard as the analyzer.

## What you will learn

1. How a QNX buildfile describes a boot image: bootstrap block, `[+script]` startup script, file mappings, links and
   inline files.
2. How to express boot requirements as a reviewable policy.
3. How to read semantic findings: violations, warnings, unresolved checks and ordinary changes.
4. How to wire the check into GitHub Actions with line-level annotations.
5. What static analysis can and cannot prove.

> **Honest scope.** Everything in this codelab is static analysis on the host. `mkifs`, physical hardware boot and
> QNX runtime execution are **not** part of it. A passing gate is not a boot guarantee.

---

## Step 1: Get BootGuard (2 min)

```powershell
git clone https://github.com/dayan-ai/bootguard-qnx
```

```powershell
cd bootguard-qnx
```

```powershell
py -3 -m pip install .
```

```powershell
bootguard --version
```

Expected: `BootGuard 0.1.0`. On Linux use `python3` instead of `py -3`.

You can also skip installing and use `py -3 -m bootguard` from the repository root.

## Step 2: Fetch the genuine QNX 8.0 buildfile (2 min)

```powershell
py -3 scripts/fetch_reference.py
```

Expected (hashes must match):

```text
OK reference/rpi5.build sha256=5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35 (33769 bytes) from https://raw.githubusercontent.com/qnx/bsp_raspberrypi-bcm2712-rpi5/573dda1a…/images/rpi5.build
OK reference/rpi4.build sha256=933b999fcd8918defcadc4751cf8b18fc97b825774235a56501f260dbbff9c33 (30404 bytes) from https://raw.githubusercontent.com/qnx/bsp_raspberrypi-bcm2711-rpi4/0e193945…/images/rpi4.build
```

PowerShell or Bash can verify the downloaded bytes directly:

```powershell
Get-FileHash reference/rpi5.build -Algorithm SHA256
Get-FileHash reference/rpi4.build -Algorithm SHA256
```

```bash
sha256sum reference/rpi5.build reference/rpi4.build
```

These files come from the official `qnx` GitHub organization under Apache-2.0. The script pins a commit and refuses to
write a file whose SHA-256 differs, so everyone in this codelab analyzes byte-identical input.

Open `reference/rpi5.build` and find these parts:

| Lines | What it is |
|---|---|
| 10–13 | `[virtual=aarch64le,raw] boot = {` … the **bootstrap**: `startup-bcm2712-rpi5 … -W 5000` and `procnto-smp-instr` |
| 15–115 | `[+script] startup-script = {` … the **startup script**: the commands that start drivers and services, in order |
| 36–40 | The comment says that when startup gets `-W`, the `wdtkick` utility **must** run, followed by `wdtkick …` |
| 54–55 | `display_msg "Starting serial driver (/dev/ser10)"` and `devc-serpl011-rpi5 …` |
| 112 | `reopen /dev/ser10`, which redirects the console to the serial device the driver created |
| 120–124 | `[type=link]` aliases such as `/bin/sh=/bin/ksh` and `/dev/console=/dev/ser10` |
| 130+ | file mappings such as `/sbin/devb-sdmmc-bcm2712=devb-sdmmc-bcm2712` (image path = host source) |

## Step 3: Check that BootGuard understands the whole file (2 min)

```powershell
bootguard inspect reference/rpi5.build --steps
```

Linux:

```bash
python3 -m bootguard inspect reference/rpi5.build --steps
```

Expected first line:

```text
reference/rpi5.build sha256=5171f670… lines=935 entries=340 links=101 blocks={'bootstrap': 1, 'script': 1, 'inline': 21} script_steps=33 issues=0 errors=0
```

`issues=0` means every line is in the supported syntax subset. If your own buildfile reports issues, BootGuard still
works. Any check that those lines could affect is reported as **unresolved**, never as passed.

## Step 4: Write down what must not break (5 min)

Open `fixtures/rpi5-policy.json`. Each entry is a requirement your team can review like code:

| Check | Rule | Requirement | Why (from the buildfile) |
|---|---|---|---|
| `R-T1-sdmmc` | BG001 | `/sbin/devb-sdmmc-bcm2712` stays in the image | the script starts it and waits for `/dev/sd0` |
| `R-T2-serial` | BG001 | `/sbin/devc-serpl011-rpi5` stays | console serial driver |
| `R-L1-sh` | BG002 | `/bin/sh` links to `/bin/ksh` | shell alias |
| `R-L2-console` | BG002 | `/dev/console` keeps its baseline target | console on the debug UART |
| `R-S1-wdtkick` | BG003 | a `wdtkick` step exists | lines 36–40: required with `-W 5000` |
| `R-O1-console` | BG004 | `reopen /dev/ser10` runs after `devc-serpl011-rpi5` | `reopen` needs the device |
| `R-O2-pipe` | BG004 | `ksh -c` runs after `pipe` | the comment at line 22 |

On top of your policy, BootGuard runs **automatic** checks:

- **BG101:** a step uses a program or path the image no longer has.
- **BG102:** a step lost its place after a `waitfor`/`reopen` synchronization point.
- **BG201:** something can't be analyzed statically.
- **BG202:** a duplicate destination.

Tune them with `"auto_checks": {"BG101": "error"}` or turn them `"off"`. Any declared check can take
`"severity": "warning"`.

## Step 5: Prove the baseline is clean (2 min)

```powershell
bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5.build --policy fixtures/rpi5-policy.json --out out-baseline --strict
$LASTEXITCODE
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

Linux:

```bash
python3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5.build --policy fixtures/rpi5-policy.json --out out-baseline --strict
code=$?
echo "exit=$code"
test "$code" -eq 0
```

Run the exit-code command immediately after the comparison; later commands can replace its value.

Expected: `BootGuard PASS (strict): 0 violation(s), 0 warning(s), 0 unresolved, 10 passed; 0 change(s); exit 0`.

Always run this first. A policy that fails on the known-good file is a policy bug, not a regression.

## Step 6: Introduce realistic regressions (3 min)

```powershell
py -3 scripts/make_variation.py
```

This writes `reference/rpi5-variation.build` with six deliberate changes. Each edit must match exactly once, so your
file is identical to everyone else's (SHA-256 `ff2aba66…a354`). The changes:

1. Comment out `wdtkick` (line 40).
2. Point `/dev/console` at `/dev/ser4`.
3. Move `reopen /dev/ser10` above the serial driver.
4. Remove `/sbin/devb-sdmmc-bcm2712`.
5. Remove `/sbin/spi-dwc` while the script still runs it.
6. Change `/sbin/io-sock` into `${NET_SBIN}/io-sock`.

Notice how ordinary each edit looks in a plain text diff.

Confirm that this reproducible variation, not the genuine baseline, is the file you are testing:

```powershell
Get-FileHash reference/rpi5.build -Algorithm SHA256
Get-FileHash reference/rpi5-variation.build -Algorithm SHA256
```

```bash
sha256sum reference/rpi5.build reference/rpi5-variation.build
```

## Step 7: Run the gate (3 min)

```powershell
bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5
$LASTEXITCODE
if ($LASTEXITCODE -ne 1) { exit $LASTEXITCODE }
```

Linux:

```bash
python3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5
code=$?
echo "exit=$code"
test "$code" -eq 1
```

Expected output (exit code 1):

```text
BootGuard FAIL: 4 violation(s), 1 warning(s), 2 unresolved, 5 passed; 7 change(s); exit 1; report out-rpi5/report.html
  VIOLATION  BG001 R-T1-sdmmc: Required target /sbin/devb-sdmmc-bcm2712 is not defined.
             reference/rpi5.build:150: /sbin/devb-sdmmc-bcm2712=devb-sdmmc-bcm2712  [baseline anchor]
  VIOLATION  BG002 R-L2-console: Link retargeted: expected -> /dev/ser10 (baseline), found -> /dev/ser4.
             reference/rpi5-variation.build:122: [type=link] /dev/console=/dev/ser4
  VIOLATION  BG003 R-S1-wdtkick: No step matching 'wdtkick' in 'startup-script' (lines 15-115).
             reference/rpi5.build:40: wdtkick -W0x24:0x5A028E4C -W0x1c:0x5A000020  [baseline anchor]
  VIOLATION  BG004 R-O1-console: Ordering violated: 'reopen /dev/ser10' (line 54) runs before 'devc-serpl011-rpi5' (line 56).
             reference/rpi5-variation.build:56: devc-serpl011-rpi5 -b115200 -c44236800 -e -F -u10 -D 0x107d001000^2,153
             reference/rpi5-variation.build:54: reopen /dev/ser10
  WARNING    BG101 BG101:/sbin/spi-dwc: Startup step 'spi-dwc -c /etc/system/config/spi/spi.conf' (candidate line 66) uses /sbin/spi-dwc, which the baseline image provides (baseline line 430) but the candidate image no longer defines.
             reference/rpi5-variation.build:66: spi-dwc -c /etc/system/config/spi/spi.conf
  UNRESOLVED BG001 R-T5-iosock: Required target /sbin/io-sock not found explicitly, but computed destination '${NET_SBIN}/io-sock' (line 225) could resolve to it.
             reference/rpi5.build:226: /sbin/io-sock=io-sock  [baseline anchor]
  UNRESOLVED BG201 BG201:unresolved-target:225: New in the candidate: computed destination '${NET_SBIN}/io-sock'.
             reference/rpi5-variation.build:225: ${NET_SBIN}/io-sock=io-sock
```

Read it:

- **Removals point at the baseline line** (`[baseline anchor]`), because the candidate has no line to show.
- **The SPI finding needed no policy.** BG101 saw that `spi-dwc` still runs at line 66 but is no longer in the image.
  It is a *warning* because a filesystem mounted later could still provide it.
- **`io-sock` is unresolved, not passed.** The destination now depends on a variable that BootGuard does not expand.
  An unknown can never satisfy a required check.

Review the evidence before moving on:

- Why does the RPi5 own comment at lines 36–40 make `wdtkick` a policy requirement rather than an arbitrary preference?
- Which two lines establish that `/dev/ser10` is created by the serial driver, and why must `reopen` follow it?
- Which finding is a policy fact (BG001–BG004), which is automatic inference (BG101), and which is uncertainty
  (BG201)? An unresolved finding is not a passed requirement.

## Step 8: Read the report (3 min)

Open `out-rpi5/report.html`. Every finding shows:

- the baseline and candidate source with the cited line highlighted
- a **remediation** that quotes the exact line to restore, for example: Restore baseline line 150:
  `/sbin/devb-sdmmc-bcm2712=devb-sdmmc-bcm2712`
- a way to verify the fix

`out-rpi5/report.json` holds the same data, machine-readable, with sorted keys and no timestamps. Rerun the command
and compare the files: they are byte-identical.

For the interactive view, open the [showcase](https://dayan-ai.github.io/bootguard-qnx/?ex=rpi5-variation). Filter by
severity and scroll to **Startup order**. The removed `wdtkick` is struck out, and the moved `reopen /dev/ser10` is
linked across the two columns. Synchronization points are highlighted.

The live **Analyze your files** tab loads Pyodide from a CDN on first use. If that network dependency is unavailable,
continue with the CLI and offline HTML/JSON reports below. The hosted tab has not changed the parser or the
deterministic gate; these files are analyzed locally, with no buildfile upload by the page. The CDN runtime is third-party
code, however: do not analyze confidential buildfiles in the hosted tab unless you trust the CDN and have reviewed the
runtime integrity policy. Use the local CLI or an integrity-controlled local showcase deployment for confidential inputs.

## Step 9: Repair the regression and verify a clean strict pass (5 min)

This step has two checkpoints:

1. Fix and verify one finding as a learning exercise.
2. Restore the complete genuine baseline, so the strict gate finishes green.

In `reference/rpi5-variation.build`, remove the `# ` in front of `wdtkick` on line 40 and save. Rerun the Step 7
command, writing this learning checkpoint to a separate report directory so the later full variation does not make
it stale:

```powershell
bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-wdtkick
$LASTEXITCODE
if ($LASTEXITCODE -ne 1) { exit $LASTEXITCODE }
```

Linux:

```bash
python3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-wdtkick
code=$?
echo "exit=$code"
test "$code" -eq 1
```

Expected:

```text
BootGuard FAIL: 3 violation(s), 1 warning(s), 2 unresolved, 6 passed; 6 change(s); exit 1
```

The `R-S1-wdtkick` violation is gone, and its check moved to *passed*. Rerun `py -3 scripts/make_variation.py` to
restore the full variation.

After restoring the full variation, rerun the gate into `out-rpi5` again so that report describes the candidate that is
still on disk:

```powershell
py -3 scripts/make_variation.py
bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5
$LASTEXITCODE
if ($LASTEXITCODE -ne 1) { exit $LASTEXITCODE }
```

```bash
python3 scripts/make_variation.py
python3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5
code=$?
echo "exit=$code"
test "$code" -eq 1
```

Now complete the repair. Because this codelab intentionally generated the six changes from the genuine baseline, the
full repair is to replace the candidate with an exact copy of the verified baseline:

PowerShell:

```powershell
Copy-Item reference/rpi5.build reference/rpi5-repaired.build
bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-repaired.build --policy fixtures/rpi5-policy.json --out out-repaired --strict
$LASTEXITCODE
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

Linux:

```bash
cp reference/rpi5.build reference/rpi5-repaired.build
python3 -m bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-repaired.build --policy fixtures/rpi5-policy.json --out out-repaired --strict
code=$?
echo "exit=$code"
test "$code" -eq 0
```

Expected:

```text
BootGuard PASS (strict): 0 violation(s), 0 warning(s), 0 unresolved, 10 passed; 0 change(s); exit 0
```

Confirm the repair is byte-identical to the fetched genuine baseline:

```powershell
Get-FileHash reference/rpi5.build -Algorithm SHA256
Get-FileHash reference/rpi5-repaired.build -Algorithm SHA256
```

```bash
sha256sum reference/rpi5.build reference/rpi5-repaired.build
```

Both lines must report `5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35`. The repair proves the
break-detect-repair-verify loop; it does not prove that `mkifs` can build the image or that a hardware target will boot.

## Step 10: Make it a CI gate (5 min)

Exit codes are designed for CI: `0` pass, `1` proven violation, `2` invalid input or an unresolved declared check.
`--strict` also fails on warnings and unresolved findings, so nothing uncertain merges silently.

Add `.github/workflows/bootguard.yml` to your BSP repository. A complete version is in
[examples/bootguard-workflow.yml](../examples/bootguard-workflow.yml).

```yaml
- name: Extract the baseline buildfile from the target branch
  env:
    BASE_REF: ${{ github.base_ref }}
  run: git show "origin/${BASE_REF}:images/rpi5.build" > baseline.build
- uses: dayan-ai/bootguard-qnx@v0.1.0
  with:
    baseline: baseline.build
    candidate: images/rpi5.build
    policy: .bootguard/policy.json
    strict: "true"
```

The action prints GitHub annotations, so each finding appears on the changed line of the pull request. For example:
`::error file=images/rpi5.build,line=122,title=BootGuard BG002 violation…`

The BootGuard repository runs the same gate on the genuine files in its own CI, on Windows and Ubuntu.

CI reproduction checkpoint:

- The step that compares the genuine RPi5 baseline with itself is green and asserts exit `0`.
- The step that compares the baseline with `rpi5-variation.build` is expected to fail; the workflow is green only
  because it explicitly asserts exit `1`.
- The action self-test similarly checks that a passing strict run returns exit `0` and a regression fixture returns
  exit `1`.
- The repaired strict-pass case is verified by the codelab locally, but the current CI workflow does not create or
  compare that repaired copy. It remains a documentation reproduction step rather than an additional CI assertion.

## Step 11: Optional AI hand-off

```powershell
bootguard compare --baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json --out out-rpi5 --triage-packet
```

`out-rpi5/triage.md` contains only the finding IDs, the cited lines, the rule-generated remediation and QNX doc links,
with host paths reduced to file names. Review it, then paste it into your coding assistant. The packet tells the
assistant to explain the cited evidence only and to keep hypotheses separate. BootGuard itself never calls a model.

## Limitations (read before relying on it)

- **Static only.** No `mkifs`, no `dumpifs`, no hardware boot and no QNX runtime. A pass means your declared checks
  hold on the supported syntax.
- **Scope of the inferences.** BG101 and BG102 do not follow scripts launched from inline files, such as
  `ksh /proc/boot/net_start.sh`, and cannot see filesystems mounted later.
- **No include or variable resolution.** `[+include]` and `${VAR}` in destinations are reported as unresolved. They are
  never guessed.
- **A subset of mkifs syntax.** Use `bootguard inspect` to see coverage for your file.

## Where to go next

- Write the policy for your own board, and start with `--strict` on a known-good file.
- When the SDP is available, add a nightly job that builds the image with `mkifs` and compares `dumpifs` output with
  BootGuard's findings.
- Read the QNX docs on [buildfile structure](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/buildfile_structure.html)
  and the [startup script](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html).

*BootGuard is an independent project, not affiliated with or endorsed by QNX or BlackBerry. The RPi4/RPi5 BSP
buildfiles are Apache-2.0 and are fetched, not redistributed.*
