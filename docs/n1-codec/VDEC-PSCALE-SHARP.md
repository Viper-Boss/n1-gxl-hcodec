# Text sharpness and VDEC PSCALE on the N1 hybrid path

[中文](VDEC-PSCALE-SHARP.zh-CN.md) · [Original review, PR #1](https://github.com/Viper-Boss/n1-gxl-hcodec/pull/1) · [Kernel patch](vdec-pscale-sharp-luma.patch) · [Historical replay](vdec-pscale-tests/reference.json) · [30-minute run](ADAPTIVE-60.md)

**Off by default. No hardware run.** This builds on LYJ-R's review at `fb36d8b` against `ea3fae1`. The follow-up adds parameter validation, comparison with the original register writes, a disposable build check and a replay of historical measurements. The N1 was unreachable. OneKVM, the console service, installed drivers, firmware, DTB and boot settings remain unchanged. No speed or quality gain has been measured with this override.

## Why investigate the decoder

Hybrid mode interleaves VDEC and CPU frames. VDEC produced softer edges on the same text. The encoder may spend work on differences between decoders even when the scene is static. Matching CPU luma to the softer path costs CPU time and detail. Preserving detail on the VDEC side would justify testing without CPU correction.

```mermaid
flowchart LR
  J["Same MJPEG"] --> V["VDEC · PSCALE 0 or 3"]
  J --> C["CPU · libyuv"]
  V --> Y["Compare Y, U, V and text edges"]
  C --> Y
  Y --> T["If quality passes, alternate sources"]
  T --> H["HCODEC submission and completion wait"]
```

The MJPEG driver writes 33 coefficient pairs to PSCALE. The first two coefficient words are `0x20402000`. Reading the bytes from high to low and dividing by 128 gives 0.25, 0.5, 0.25 and 0. The step registers receive `0x10000`. This does not establish which phase the firmware selects at unity scale or how the axes and chroma channels share the table.

The [previous experiment](ARCHITECTURE.md) retained a Gram matrix for 135,324 interior samples of a synthetic Q55 JPEG. We predicted stock VDEC luma with fixed weights, with and without fitting a single constant offset. The replay neither refits the taps nor simulates the new driver.

| CPU prediction of stock VDEC luma | RMSE | RMSE with offset |
| --- | ---: | ---: |
| Center sample | 14.412 | 14.404 |
| Horizontal three taps | 0.652 | **0.477** |
| Vertical three taps | 13.412 | 13.388 |

The horizontal model adds 0.445 luma levels. This single-image result supports testing the table. It cannot identify the responsible hardware block. Separate historical capture intervals measured 23.243 ms per encode without CPU correction and 13.855 ms with fixed correction, a 40.4% reduction. Desktop CPU luma PSNR fell from 38.48 to 30.21 dB. Adaptive correction used 3.36 ms of thread time per CPU frame. None of these deltas predicts the benefit of the new override.

## Slow intervals in the 30-minute recording

Difference consecutive host counters, exclude the first point and intervals shorter than three seconds, group by output fps and weight each timer by its own frame count. Wait includes CAPTURE polling, CAPTURE dequeue and input dequeue. Total includes other work too.

| Output fps group | Seconds | Encoded fps | Submit ms | Wait ms | Total ms | Ready drops |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Below 45 | 230.096 | 40.66 | 0.213 | 24.029 | 24.436 | 4,404 |
| 45 to below 55 | 15.070 | 51.23 | 0.186 | 18.493 | 18.808 | 133 |
| At least 55 | 1558.350 | 59.74 | 0.162 | 12.750 | 13.021 | 364 |

Slow frames took 11.41 ms longer on average. Wait increased by 11.28 ms and submission by 0.05 ms. Mean JPEG size was 285,820 bytes in the slow group and 204,933 bytes in the fast group. There were no simultaneous per-frame kernel probes. Scene complexity, decoder differences, motion estimation and scheduling remain confounded. Compare single and alternating sources with identical scenes and align submission, IRQ and dequeue events. Keep shared input, prefetch, rate control and memory layout constant.

## Candidate boundaries

Only `codec_mjpeg.c` changes. The parameter `mjpeg_pscale_filter` keeps permissions `0400`. The original start check came after register writes and firmware loading in `vdec_1_resume()`. A `module_param_cb` setter now rejects invalid arguments before module initialization and leaves the previous value intact on failure. The start guard remains. Select the value at module load. There is no live sysfs toggle.

| Mode | First two | Remaining 31 | Intended use |
| --- | --- | --- | --- |
| 0 default | Stock | Stock | Control |
| 3 | `0x017e0100` | Stock | First trial, largest tap 126, chroma still at risk |
| 1 | `0x00800000` | Stock | Lab only, signed interpretation of 128 unknown |
| 2 | `0x00800000` | Same override | Whole-table diagnostic, affects fractional phases, excluded from first trial |

## Reproduce

Use Git, Python 3 and a C compiler on Linux. ARM64 emulation also needs a static cross toolchain and QEMU. The final command requires an unpatched [ophub VDEC directory](https://github.com/ophub/linux-6.18.y/tree/2d02d0ce29a1672d9326f865dd9be8006cd03e91/drivers/staging/media/meson/vdec), prepared headers, a matching compiler, readelf and modinfo.

```sh
d=docs/n1-codec/vdec-pscale-tests
python3 "$d/verify_pscale_patch.py"
python3 "$d/verify_pscale_patch.py" --arm64
python3 -B "$d/test_replay.py"
python3 "$d/replay.py" | diff -u "$d/reference.json" -
python3 "$d/check_build.py" "$VDEC_SRC" "$KDIR" --cross "$CROSS_COMPILE"
```

- Native and QEMU tests passed. Comparing with the original start function, modes 0, 1, 2 and 3 changed 0, 2, 33 and 2 register values respectively. Checks cover eight bad arguments, five invalid canvas counts, three invalid start values, CRLF checkouts, actual patch reversal and four injected faults. Numeric conversion, registers and canvas setup use stubs.
- Target `6.18.65-ophub` headers and symbol table were unavailable locally. The default check rejected a different kernel. An explicit `--api-only` run used [ophub 6.18.69](https://github.com/ophub/kernel/releases/download/kernel_stable/deb-6.18.69.tar.gz) in WSL. Archive SHA-256 was `b7f79cb05d0855eae77bcf598fc35edf5c495fd92600714cd93ac191b7f5e8b2`. The inner headers checksum passed. The package's AArch64 fixdep and modpost ran under QEMU.
- Base, PSCALE and PSCALE plus recycle wake passed compilation and MODPOST. Both patch orders yielded identical sources. Module name, dependencies and vermagic matched across the three variants. Cross GCC 15.2 differed from the kernel's Arm GNU 15.3.Rel2. BTF was skipped without vmlinux. No binaries are distributed. Never load the adjacent release build on the target N1.

## Hardware acceptance sequence

1. Verify device identity, architecture, running kernel, headers, configuration, symbols, firmware, module hashes, ABI, temperature, idle state and restoration path. Rebuild using the matching toolchain. Stop if unavailable, busy or mismatched.
2. Within one bounded synthetic trial, reload the same candidate with **0 → 3 → 0**, stock recycling and identical 1080p 4:2:2 desktop and colored texture inputs. Keep the CPU reference uncorrected. Leave the capture card and OneKVM alone. Record Y/U/V error, bias, color edges, luma response and kernel warnings. Require reproducible controls. Abort on anomalies, timeout, color shifts or new warnings. Remove the candidate and verify the original driver is back. Mode 0 restores only the table.
3. After the image checks pass, separately test alternating inputs. Hold either the CPU correction or the filter fixed to isolate their effects. Report HCODEC mean, P95, fraction below 16.67 ms, CPU, CMA, drops and bitrate. Verify browser presentation and latency last. Keep the 1080p30 hardware path. Sustained hybrid 1080p60 remains an experimental goal.
