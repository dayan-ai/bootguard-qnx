# Evidence log

Everything below was run on the host listed here. **QNX SDK/VM not used; static analysis only.** No `mkifs`,
`dumpifs`, IFS image, target board or emulator was involved, and nothing here is a boot test.

## Host

- Windows 11 Pro 10.0.26300, PowerShell
- Python 3.13.6 (`py -3`), standard library only
- BootGuard 0.1.0

## Inputs

| Run | Baseline | Candidate | Kind |
|---|---|---|---|
| R1 | `fixtures/good.build` | `fixtures/regression.build` | Original fixture + original variation |
| R2 | `fixtures/good.build` | `fixtures/good.build` | Original fixture |
| R3 | `reference/rpi5.build` | `reference/rpi5.build` | **Genuine QNX SDP 8.0 RPi5 BSP buildfile** |
| R4 | `reference/rpi5.build` | `reference/rpi5-variation.build` | **Genuine file** vs deliberate local variation |

Genuine file pin: `qnx/bsp_raspberrypi-bcm2712-rpi5` commit `573dda1a1ca387551e5413eeb84db5a4721e5ce3`,
`images/rpi5.build`, SHA-256 `5171f670b64e49f9057dfd96a6b2531e14dee236a43dfdfcbf4bd69e56176b35`.

The variation's SHA-256 is `6a786382033ebe56e5eb8e2bc281901d3b82243d2407347e7f03aadda95f3f5a`. It is produced by
`scripts/make_variation.py`, which applies these edits, each required to match exactly once:

1. Comment out `wdtkick` in the startup script.
2. Retarget `[type=link] /dev/console` from `/dev/ser10` to `/dev/ser4`.
3. Move `reopen /dev/ser10` above the serial driver start.
4. Remove `/sbin/devb-sdmmc-bcm2712`.
5. Change `/sbin/io-sock` into the computed destination `${NET_SBIN}/io-sock`.

Policy SHA-256 values:

- `fixtures/policy.json`: `c2d9913c22db28172beab9b3d7f0ab6ca20ba86a8bdebd88b112183b2b09bfa4`
- `fixtures/rpi5-policy.json`: `c1b233c687752a74c91c793fc86bd2894f1bc0c8a4a4c46bc5bd81d926f3957e`

## Parser coverage on the genuine file

```text
> py -3 -m bootguard inspect reference/rpi5.build
rpi5.build sha256=5171f670...6b35 lines=935 entries=340 links=101 blocks={'bootstrap': 1, 'script': 1, 'inline': 21} script_steps=33 issues=0 errors=0
```

## Unit tests

```text
> py -3 -m unittest discover -s tests -v
Ran 27 tests ... OK            (with reference/ present; 26 + 1 skipped without it)
```

## R1: fixture regression (exit 1)

```text
BootGuard FAIL: 3 fail, 1 unknown, 5 pass; 6 change(s); exit 1; report out/report.html
  FAIL    L2-console /dev/console: Link retargeted: expected -> /dev/ser1 (baseline), found -> /dev/ser2.
          fixtures/regression.build:39: [type=link] /dev/console=/dev/ser2
  FAIL    O1-app-after-sd0 startup-script: 'app-supervisor' after 'waitfor /dev/sd0': Ordering violated: 'app-supervisor' (line 29) runs before 'waitfor /dev/sd0' (line 30).
          fixtures/regression.build:30: waitfor /dev/sd0 10
          fixtures/regression.build:29: app-supervisor -c /etc/app.conf &
  UNKNOWN T2-shell /bin/ksh: Required target /bin/ksh not found explicitly, but computed destination '${SHELL_DIR}/ksh' (line 44) could resolve to it.
          fixtures/good.build:44: /bin/ksh=ksh  [baseline anchor]
  FAIL    T4-sdmmc /sbin/devb-sdmmc-example: Required target /sbin/devb-sdmmc-example is not defined.
          fixtures/good.build:49: /sbin/devb-sdmmc-example=devb-sdmmc-example  [baseline anchor]
```

## R2: fixture good vs good (exit 0)

```text
BootGuard PASS: 0 fail, 0 unknown, 9 pass; 0 change(s); exit 0; report out-good/report.html
```

## R3: genuine RPi5 vs itself (exit 0)

```text
BootGuard PASS: 0 fail, 0 unknown, 10 pass; 0 change(s); exit 0; report out-rpi5-same/report.html
```

## R4: genuine RPi5 vs deliberate variation (exit 1)

```text
BootGuard FAIL: 4 fail, 1 unknown, 5 pass; 6 change(s); exit 1; report out-rpi5/report.html
  FAIL    R-L2-console /dev/console: Link retargeted: expected -> /dev/ser10 (baseline), found -> /dev/ser4.
          reference/rpi5-variation.build:122: [type=link] /dev/console=/dev/ser4
  FAIL    R-O1-console startup-script: 'reopen /dev/ser10' after 'devc-serpl011-rpi5': Ordering violated: 'reopen /dev/ser10' (line 54) runs before 'devc-serpl011-rpi5' (line 56).
          reference/rpi5-variation.build:56: devc-serpl011-rpi5 -b115200 -c44236800 -e -F -u10 -D 0x107d001000^2,153
          reference/rpi5-variation.build:54: reopen /dev/ser10
  FAIL    R-S1-wdtkick startup-script: wdtkick: No step matching 'wdtkick' in 'startup-script' (lines 15-115).
          reference/rpi5.build:40: wdtkick -W0x24:0x5A028E4C -W0x1c:0x5A000020  [baseline anchor]
  FAIL    R-T1-sdmmc /sbin/devb-sdmmc-bcm2712: Required target /sbin/devb-sdmmc-bcm2712 is not defined.
          reference/rpi5.build:150: /sbin/devb-sdmmc-bcm2712=devb-sdmmc-bcm2712  [baseline anchor]
  UNKNOWN R-T5-iosock /sbin/io-sock: Required target /sbin/io-sock not found explicitly, but computed destination '${NET_SBIN}/io-sock' (line 225) could resolve to it.
          reference/rpi5.build:226: /sbin/io-sock=io-sock  [baseline anchor]
```

## Determinism

Running R4 twice into separate folders produced byte-identical `report.json` and `report.html`. This is checked by
`SHA-256` comparison and by the unit test `test_output_is_byte_identical_across_runs`.
