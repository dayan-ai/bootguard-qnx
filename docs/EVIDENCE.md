# Evidence log

All runs below were executed by BootGuard 0.1.0 on the host listed here.

> **Not tested:** `mkifs`, `dumpifs`, physical hardware boot and QNX runtime execution. The QNX SDK, a VM and a board
> were not used. Everything here is host-based static analysis of buildfile text.

## Host

- Windows 11 Pro 10.0.26300, PowerShell 5.1
- Python 3.13.6 (`py -3`), standard library only
- CI: GitHub Actions `windows-latest` and `ubuntu-latest`, Python 3.11 and 3.13 ([ci.yml](../.github/workflows/ci.yml))

## Inputs

| File | Kind | SHA-256 |
|---|---|---|
| `reference/rpi5.build` | **Genuine** QNX SDP 8.0 RPi5 BSP, `qnx/bsp_raspberrypi-bcm2712-rpi5@573dda1a`, Apache-2.0 | `5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35` |
| `reference/rpi4.build` | **Genuine** QNX SDP 8.0 RPi4 BSP, `qnx/bsp_raspberrypi-bcm2711-rpi4@0e193945`, Apache-2.0 | `933b999fcd8918defcadc4751cf8b18fc97b825774235a56501f260dbbff9c33` |
| `reference/rpi5-variation.build` | Deliberate local variation (`scripts/make_variation.py`, 6 changes) | `ff2aba6693efb7531b42496e992e69ee62802e746ca133d87e417d575569a354` |
| `fixtures/good.build`, `regression.build` | Original test fixtures (MIT) | shown in each report |
| `fixtures/policy.json` | Original policy | `c2d9913c22db28172beab9b3d7f0ab6ca20ba86a8bdebd88b112183b2b09bfa4` |
| `fixtures/rpi5-policy.json` | Original policy for the RPi5 file | `c1b233c687752a74c91c793fc86bd2894f1bc0c8a4a4c46bc5bd81d926f3957e` |
| `fixtures/rpi4-policy.json` | Original policy for the RPi4 file | `33eca1a107561cdb9d531bcfb84f192b245e73089aa3ebd29b5798004d145bf9` |

## Parser coverage on genuine files

```text
reference/rpi5.build lines=935 entries=340 links=101 blocks={'bootstrap': 1, 'script': 1, 'inline': 21} script_steps=33 issues=0 errors=0
reference/rpi4.build lines=829 entries=317 links=101 blocks={'bootstrap': 1, 'script': 1, 'inline': 12} script_steps=46 issues=0 errors=0
```

## Runs

| Run | Command (`bootguard compare …`) | Result |
|---|---|---|
| R1 | `--baseline fixtures/good.build --candidate fixtures/regression.build --policy fixtures/policy.json` | FAIL, exit 1: 3 violations, 2 warnings, 2 unresolved, 5 passed, 8 changes |
| R2 | `--baseline fixtures/good.build --candidate fixtures/good.build --policy fixtures/policy.json --strict` | PASS, exit 0: 9 passed |
| R3 | `--baseline reference/rpi5.build --candidate reference/rpi5.build --policy fixtures/rpi5-policy.json --strict` | **PASS, exit 0: 10 passed** |
| R4 | `--baseline reference/rpi5.build --candidate reference/rpi5-variation.build --policy fixtures/rpi5-policy.json` | **FAIL, exit 1: 4 violations, 1 warning, 2 unresolved, 5 passed, 7 changes** |
| R5 | `--baseline reference/rpi4.build --candidate reference/rpi4.build --policy fixtures/rpi4-policy.json --strict` | **PASS, exit 0: 9 passed** |
| R6 | R4 with `wdtkick` un-commented in the candidate | FAIL, exit 1: 3 violations, 1 warning, 2 unresolved, 6 passed |

### R4 console output (genuine RPi5 vs deliberate variation)

```text
BootGuard FAIL: 4 violation(s), 1 warning(s), 2 unresolved, 5 passed; 7 change(s); exit 1; report out-r4/report.html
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

### R1 console output (fixtures)

```text
BootGuard FAIL: 3 violation(s), 2 warning(s), 2 unresolved, 5 passed; 8 change(s); exit 1; report out-r1/report.html
  VIOLATION  BG001 T4-sdmmc: Required target /sbin/devb-sdmmc-example is not defined.
  VIOLATION  BG002 L2-console: Link retargeted: expected -> /dev/ser1 (baseline), found -> /dev/ser2.
  VIOLATION  BG004 O1-app-after-sd0: Ordering violated: 'app-supervisor' (line 30) runs before 'waitfor /dev/sd0' (line 31).
  WARNING    BG101 BG101:/bin/slogger2: Startup step 'slogger2' (candidate line 19) uses /bin/slogger2, which the baseline image provides (baseline line 46) but the candidate image no longer defines.
  WARNING    BG102 BG102:startup-script:ksh &: In the baseline, 'ksh &' (line 32) ran after reopen /dev/ser1, waitfor /dev/sd0. In the candidate it runs at line 25, but 'reopen /dev/ser1' now comes later (candidate line 26); 'waitfor /dev/sd0' now comes later (candidate line 31).
  UNRESOLVED BG001 T2-shell: Required target /bin/ksh not found explicitly, but computed destination '${SHELL_DIR}/ksh' (line 43) could resolve to it.
  UNRESOLVED BG201 BG201:unresolved-target:43: New in the candidate: computed destination '${SHELL_DIR}/ksh'.
```

(The evidence lines under each finding are omitted here; they are in the full output and in `report.json`.)

## Tests

`py -3 -m unittest discover -s tests -v` runs **46 tests, all passing** on Windows with the references present. Without
them, the genuine-input tests are skipped. The suite covers:

- **Parser:** spacing, CRLF, BOM, mappings and links, bootstrap vs startup script, malformed braces, `${VAR}` vs block
  braces, unescaped braces, includes and preprocessor lines, duplicates, and the input limits.
- **Declared rules BG001–BG004:** removal anchors, link retargeting, a link replaced by a file, ordering, unknown
  handling, pre-existing violations, and policy schema validation.
- **Automatic analysis BG101/BG102/BG201/BG202:** PATH resolution, `sh -c`, builtins, removed synchronization points
  (reported once), deduplication against declared checks, `auto_checks` levels, and strict mode.
- **Independent single mutations:** each mutation triggers exactly its expected rule.
- **Benign changes:** comments, whitespace, CRLF/BOM, entry reordering and added files all pass in strict mode,
  including on both genuine files.
- **Negative inputs:** each exits 2 with no findings.
- **CLI:** exit codes, byte-identical outputs across runs, HTML injection escaping, GitHub annotations, and the RPi4
  and RPi5 genuine-input runs.

## Determinism

Repeated runs into separate folders produce byte-identical `report.json`, `report.html` and `triage.md`. A unit test
(`test_output_is_byte_identical_across_runs`) checks this. Reports contain no timestamps or host paths.

## Clean installation

The wheel and sdist were built with `python -m build` and installed into a fresh virtual environment. The installed
`bootguard` command was then run from outside the repository:

```text
BootGuard 0.1.0
regression exit=1      (fixtures, installed console script)
rpi5 strict exit=0     (genuine RPi5 vs itself, installed console script)
```

The release checksums are in `SHA256SUMS.txt` on the [v0.1.0 release](https://github.com/dayan-ai/bootguard-qnx/releases/tag/v0.1.0).

## In-browser engine

The showcase's **Analyze your files** tab was exercised locally. It loads the `bootguard` package into Pyodide
v314.0.8, and running the sample fixtures gave `FAIL, exit code 1`, which matches R1.
