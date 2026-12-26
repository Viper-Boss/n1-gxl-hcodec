# Inside HCODEC · P1 timing and one-variable tests

[P1 motion estimation sweep](HCODEC-ME-SWEEP.md) · At 160, camera P1 averaged 15.48 ms from command to IRQ and 18.28 ms per call, still over the 60 fps budget.

[中文](HCODEC-INSIDE.zh-CN.md) · [Why QP 40](HCODEC-QP-SWEEP.md) · [Instrumentation and candidate](hcodec-inside/progress.patch) · [Offline verification](hcodec-inside/README.md) · [Summary](hcodec-inside/summary.json)

**Raising the P1 step-2 motion estimation SAD threshold from 17 to 64 produced the largest saving.** With sampling enabled, mean command-to-IRQ time fell by 7.07 ms and the full call by 6.98 ms on camera input. P1 still exceeded 16.67 ms. Keep this candidate opt-in.

![P1 macroblock progress and frame budget](hcodec-inside/progress.svg)

## Where the 25 ms went

Baseline 9A used QP 40. The 33 scheduled first predicted pictures averaged 28.34 ms per call, including 25.03 ms from command function entry to interrupt. The other 3.31 ms includes submission, scheduling, wakeup and output handling. We did not isolate copy time.

- Pre-command setup averaged 0.071 ms, including 31.2 µs for encoder parameter initialization and 1.05 µs for deblock and reference buffer setup. Post-interrupt picture bookkeeping and swapping the reference indices took 0.72 µs. Software index exchange and hardware reconstruction are distinct.
- On the 120 × 68 padded macroblock grid, split the timeline at the first observed crossings of rows 17, 34 and 51 using the motion compensation position. P1 took **7.86, 6.30, 5.48 and 5.31 ms**. Ordinary P30 took 3.33, 3.21, 3.15 and 2.93 ms. Extra time spans the picture with a stronger effect near the top.
- Across all 2,035 pre-IRQ P1 observations in 9A, inferred MC and IE row indices agreed within one row. VLC and DBLK position read zero. ME status varied but did not furnish an independently verified cycle count. Spatial progress cannot assign exclusive milliseconds to ME, macroblock decisions, reference reads or reconstruction.
- Setup includes probe and timing overhead. The 0.4 ms sampling interval limits boundary precision. The final band includes completion. Analysis excludes post-IRQ samples. The original wait ends before synchronous timer cancellation and marker emission in the worker. A separate sampling-off pair controls for this overhead.

## Fixed failure fixture

The same synthetic Q55 JPEG was predecoded to I420 via VDEC and CPU and alternated for 270 pictures. Force an IDR every nine frames. There are 29 post-start refreshes per run. Times in ms. Late counts full calls over 16.67 ms. Base enables sampling and OFF disables internal sampling. ME1 and ME2 adjust that step's SAD threshold only. MB changes only the 16×16 motion vector weight.

| Run | Setting | P1 mean | Peak | Late | Cmd to IRQ | P1 bytes |
|---|---:|---:|---:|---:|---:|---:|
| 2 | Base | 29.61 | 32.40 | 29 | 27.25 | 14,345 |
| 3 | OFF | 28.66 | 30.12 | 29 | — | 14,345 |
| 4 | ME2 32 | 24.24 | 26.00 | 29 | 22.35 | 14,486 |
| 5 | MB 64 | 30.08 | 34.11 | 29 | 27.26 | 14,508 |
| 6 | ME2 64 | 23.22 | 27.13 | 29 | 20.95 | 14,497 |
| 7 | ME1 16 | 29.84 | 32.34 | 29 | 27.24 | 14,282 |
| 8 | Base | 29.56 | 34.01 | 29 | 27.26 | 14,343 |

The two baseline command-to-IRQ means differed by about 0.01 ms. Full calls with sampling averaged roughly 0.9 ms longer than run3, including run variation. Step 2 improved at 32 and further at 64 versus 17. Step 1 at 16 versus 4 and 16×16 weight at 64 versus 128 showed little change. Fixed and camera P1s operate at different rate-control points. Their absolute times are not interchangeable.

## Camera protocol and controls

Phicomm N1 S905D, ARM64 Linux 6.18.65-ophub, USB 1080p60 MJPEG 4:2:2, VDEC PSCALE 3 and two raw CPU workers, no luma correction, reused DMA-BUF, 3 Mbps target, GOP 240. Startup protection 38, periodic cap 34, forced floor 40 except 44 in 9B. P1 QP transition and JPEG classification off, bounded same-frame retry retained. Independent WebRTC to Windows Chrome 159 bypassed OneKVM.

Each arm ran for about 64 seconds with 33 scheduled refreshes from frame 720 through 3600 every 90 frames. Pair A and B by run number. Live content changed naturally. OFF removes internal progress sampling while retaining the command and IRQ probes. Times are in ms.

| Arm | Setting | P1 mean / peak | Late | P1 cmd to IRQ | P1 bands | P2 cmd to IRQ | P30 cmd to IRQ |
|---|---:|---:|---:|---:|---:|---:|---:|
| 9A | QP 40 | 28.34 / 37.18 | 33 | 25.03 | 7.86 / 6.30 / 5.48 / 5.31 | 13.65 | 12.69 |
| 9B | QP 44 | 30.79 / 33.46 | 33 | 27.51 | 8.01 / 6.50 / 5.51 / 7.44 | 13.41 | 12.69 |
| 10A | QP 40 | 28.06 / 34.93 | 33 | 24.82 | 7.86 / 6.07 / 5.59 / 5.23 | 13.47 | 12.66 |
| 10B | ME2 64 | 21.08 / 26.21 | 33 | 17.75 | 4.75 / 4.68 / 4.30 / 3.96 | 13.44 | 12.82 |
| 11A | QP 40 | 28.90 / 31.54 | 33 | 25.80 | 8.01 / 5.95 / 5.66 / 6.11 | 13.47 | 12.64 |
| 11B | MB 64 | 28.64 / 31.86 | 33 | 25.63 | 7.89 / 5.88 / 5.43 / 6.37 | 13.36 | 12.55 |
| 12A | ME2 64 OFF | 20.76 / 25.18 | 33 | 17.70 | — | 13.32 | — |
| 12B | Base OFF | 28.33 / 29.78 | 33 | 25.32 | — | 13.41 | — |

- **9A / 9B, reference picture.** Change only the forced IDR floor from 40 to 44. IDR luma PSNR fell from 31.68 to 28.21 dB and P1 command to IRQ rose from 25.03 to 27.51 ms. Reference quality and residuals can both change. Reconstruction time cannot be isolated by this control. We kept normal in-loop filtering and reference pictures.
- **10A / 10B, motion estimation.** Change only the low 12 bits of `ME_SAD_ENOUGH_23`. P1 command to IRQ fell from 24.82 to 17.75 ms. All four bands improved. P2 remained around 13.45 ms. The first five predicted pictures totaled 85.17→77.21 ms. This sensitivity includes downstream changes. It cannot identify 7.07 ms of exclusive search time.
- **11A / 11B, macroblock mode.** Change only the 16×16 motion vector weight. Command to IRQ moved from 25.80 to 25.63 ms and full call from 28.90 to 28.64 ms. This small difference cannot generalize to other mode decisions.
- **12A / 12B, reverse check.** Sampling off, candidate first and baseline second. In baseline→candidate order, step 2 at 64 reduced the full P1 call from 28.33 to 20.76 ms, about 26.7%. Peak fell from 29.78 to 25.18 ms. Command to IRQ fell from 25.32 to 17.70 ms, with a minimum of 17.48 ms. The full call needs about 4.10 ms more savings on average. The first five pictures totaled 84.54→77.08 ms, without the obvious delay shift seen in the earlier QP experiment.

## Browser and quality

| Arm | Setting | Encoded / presented fps | Encoded / received Mbps | Delay P50 / P95 ms | Drops | Freezes | CPU |
|---|---:|---:|---:|---:|---:|---:|---:|
| 9A | QP 40 | 59.57 / 58.68 | 4.49 / 4.58 | 104.68 / 117.85 | 0.67% | 1 | 129.6% |
| 9B | QP 44 | 59.67 / 58.77 | 4.23 / 4.33 | 97.91 / 112.88 | 0.54% | 1 | 126.9% |
| 10A | QP 40 | 59.74 / 58.99 | 4.27 / 4.35 | 102.31 / 113.77 | 0.42% | 1 | 128.7% |
| 10B | ME2 64 | 59.55 / 55.59 | 4.21 / 4.25 | 93.67 / 105.06 | 0.71% | 1 | 127.2% |
| 11A | QP 40 | 59.57 / 59.33 | 4.13 / 4.24 | 100.35 / 115.02 | 0.67% | 0 | 126.8% |
| 11B | MB 64 | 59.64 / 58.93 | 4.49 / 4.58 | 100.36 / 112.99 | 0.60% | 1 | 128.2% |
| 12A | ME2 64 OFF | 59.49 / 59.28 | 4.26 / 4.36 | 98.03 / 109.06 | 0.83% | 0 | 127.2% |
| 12B | Base OFF | 59.57 / 59.24 | 4.43 / 4.51 | 98.32 / 112.75 | 0.69% | 0 | 127.1% |

Encoded and presented rates use encoder counts and Chrome presentedFrames respectively. Delay spans dequeue to expected presentation, excluding source and display scanout. Drops refer to capture through encoding. Freezes use Chrome counters. CPU combines capture and engine at 100% per core.

| Arm | Setting | IDR | P1 | P2 | P30 | Overall SSIM | P1 probe QP | P1 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 9A | QP 40 | 31.68 (11) | 48.43 (11) | 47.19 (7) | 49.53 (31) | 0.99158 | 18.00 | 219.8 |
| 9B | QP 44 | 28.21 (11) | 47.89 (9) | 49.66 (7) | 50.28 (32) | 0.98362 | 18.06 | 235.1 |
| 10A | QP 40 | 31.82 (11) | 47.85 (11) | 48.29 (9) | 50.27 (32) | 0.99222 | 18.06 | 213.6 |
| 10B | ME2 64 | 32.03 (11) | 48.32 (6) | 47.98 (9) | 50.24 (29) | 0.99072 | 18.24 | 210.1 |
| 11A | QP 40 | 31.86 (11) | 47.60 (10) | 49.56 (10) | 50.51 (33) | 0.99208 | 17.73 | 210.3 |
| 11B | MB 64 | 32.04 (11) | 49.11 (10) | 49.58 (9) | 50.95 (32) | 0.99149 | 17.12 | 218.6 |
| 12A | ME2 64 OFF | 32.18 (11) | 48.58 (10) | 49.07 (8) | 50.88 (33) | 0.99201 | 17.73 | 215.0 |
| 12B | Base OFF | 32.20 (11) | 48.80 (11) | 49.79 (7) | 50.86 (33) | 0.99170 | 17.24 | 224.3 |

Per-position browser luma PSNR in dB uses aligned CPU decodes of the same JPEG. Parentheses show sample counts. SSIM covers all matched samples. Just six P1 samples in 10B cannot establish a quality gain. 10B decoded 59.16 fps and presented 55.59 fps, with one freeze of about 397 ms. 12A decoded 59.42 fps and presented 59.28 fps. The dip did not repeat. Order and inputs varied, so sampling or ME cannot be identified as the cause. With sampling off, the candidate had about 0.22 dB lower P1 PSNR, 0.15 Mbps lower received bitrate and less than 1 ms difference in median delay.

## Safety and limits

Runs 0 and 1 inherited a four-probe limit that omitted the fifth marker. The numeric traces are retained but excluded. The corrected harness checks the complete list and frame association. One ordinary P picture in 12B, index 956, lacked a hardware probe pairing. Keep measured bytes and call time in rate control and timing, leaving hardware splits and QP missing. All 264 scheduled P1s had valid probes and missed 16.67 ms. All 198 scheduled P1 trajectories in the six sampled arms passed checks.

The eight camera arms encoded 30,576 pictures with 277 forced refreshes, no retries, terminal errors or CMA allocation failures. USB sequence gaps totaled two. Chrome reported zero packet losses and dropped frames. Every arm pair restored stock meson_vdec and 1080p30 and removed the temporary encoder and probes. OneKVM 0.2.9 was unchanged and did not restart. No pictures, bitstreams, credentials or module binaries are distributed.

A follow-up could sweep step-2 thresholds around 64 on a repeatable input and compare finer row progression. The remaining 17.70 ms cannot be assigned to individual overlapping units with these observations. Keep normal reconstruction and production settings.
