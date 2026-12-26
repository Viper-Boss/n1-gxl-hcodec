# N1 HCODEC · Can the first P after a forced refresh meet the 60 fps deadline?

[Forced IDR timeouts and optional guard](HCODEC-EIO.md) · Two live failures stalled at state 5. QP 44 passed the reproducer with quality and playback trade-offs. Off by default.

[中文](HCODEC-ME.zh-CN.md) · [Candidate patch](hcodec-me/p1-me-mb-skip.patch) · [Reproduction and evidence](hcodec-me/README.md) · [Previous QP 32 trial](HCODEC-FORCE32.md)

**The 16.67 ms target was missed by all 132 candidate P1s in the four complete live comparisons.** The step-2 ME threshold is the most promising. Fixed input reproduced about 1.95 ms of hardware savings. The other two changes alone showed no clear benefit. Combining all three reduced live P1 time by 2.73 ms (12.2%) with little change in browser presentation rate or latency. Keep the switches off by default and investigate forced refresh failures first.

![Live P1 means and P95](hcodec-me/results.svg)

## What GXL exposes

The [new patch](hcodec-me/p1-me-mb-skip.patch) follows the [forced IDR control](hcodec-forced/forced-idr.patch). All switches default off and are read-only after module load. The same binary runs the all-off baseline and its candidate. Writes change only on planar three-plane YUV420 non-IDR frames with `frame_number == 1`. This includes the first P after startup, periodic and forced IDRs. The main comparisons isolate scheduled forced refreshes. The `p1_writes` counter checks eligible setups. It cannot measure search iterations, partition distribution or skip rates.

| Option | GXL write | Hypothesis |
|---|---|---|
| `p1_me` | `ME_SAD_ENOUGH_23` (0x1f51), low 12 bits 17 → 32 | Raising the step-2 sum of absolute differences threshold may let ME finish earlier |
| `p1_mb` | `ADV_MV_CTL1` (0x1f6a), 16×16 MV weight 128 → 64 | Change the cost of large partitions while preserving automatic mode choice |
| `p1_skip` | `V3_L2_SKIP_WEIGHT` (0x1f72), upper SAD threshold 592 → 768, weight stays 3 | Test the impact of the level-2 skip decision |

Tracing `InitEncodeWeight`, `avc_prot_init` and `avc_instance_submit` in [encoder.c](../../venc-h264/encoder.c) showed that initialization overwrites some ME settings. Legacy ME F-skip fields are zeroed on GXL. V3 applies, while V5 SIMPLE_MB requires TXL or later. The patch therefore changes the final register writes. Macroblock selection and skip runs stay automatic. Command to IRQ spans the entire hardware operation and cannot isolate cycles spent in ME.

The [compatibility layer](../../venc-h264/compat.c) requests firmware through the kernel. The FULL path selects `meson/venc/gxl_h264_enc.bin`. Installed and staged images matched at 24,576 bytes with SHA-256 `edc596f81d0ff334595ed84172c5cce92769d0572999f1f735c0ef6269a909f6`. The [read-only audit](hcodec-me/firmware_audit.py) counted 2,441 nonzero little-endian words out of 6,144, with no low-16 literal matches for the three addresses. This cannot establish whether microcode accesses or overwrites those registers. The repository supplies a binary retrieval script. No verifiable microcode source or separate tuning interface was found. Firmware was unchanged and is excluded.

## Live method

Phicomm N1, ARM64 Linux 6.18.65-ophub. Arm GNU 15.3.Rel2 and MODPOST passed with existing missing-prototype warnings. Direct 1920×1080 60 fps MJPEG 4:2:2 capture fed VDEC PSCALE mode 3 and two CPU workers decoding distinct original frames without luma correction. HCODEC reused I420 DMA-BUF imports, full-range BT.601, 3 Mbps requested, GOP 240, startup protection at QP 38, periodic cap 34 and forced cap 32.

Each row compares a fresh all-off baseline → candidate in that order, about one minute per arm. A scheduled IDR every 90 encoded frames from index 720 to 3600 gave 33 events per complete arm with QP 32 confirmed at core entry. Whole-run statistics retain extra refreshes. Deadlines use exactly 1/60 s. Live content can differ at equal indices. Row labels link to numeric summaries.

## P1 spikes

| Test | Mean ms | P95 ms | Max ms | Min ms | Late / 33 | Mean cmd–IRQ ms | HW late / 33 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [ME](hcodec-me/me.json) | 22.28 → 18.60 | 24.86 → 19.94 | 25.60 → 20.49 | 16.67 → 17.29 | 33 → 33 | 20.72 → 16.72 | 32 → 22 |
| [MB](hcodec-me/mb.json) | 22.77 → 23.11 | 23.62 → 23.74 | 23.81 → 24.88 | 20.66 → 20.71 | 33 → 33 | 20.66 → 20.96 | 33 → 33 |
| [Skip](hcodec-me/skip.json) | 22.75 → 22.61 | 24.46 → 25.41 | 27.14 → 25.49 | 21.55 → 20.59 | 33 → 33 | 20.42 → 20.49 | 33 → 33 |
| [Joint](hcodec-me/joint.json) | 22.36 → 19.63 | 23.99 → 21.53 | 26.81 → 21.67 | 18.95 → 18.91 | 33 → 33 | 20.03 → 17.09 | 32 → 33 |

| Test | P1 JPEG B | P1 H.264 B | P1 QP | IDR ms | P2 ms | IDR through P5 ms |
|---|---:|---:|---:|---:|---:|---:|
| [ME](hcodec-me/me.json) | 207495 → 274508 | 94375 → 124015 | 18.03 → 20.24 | 10.76 → 11.76 | 14.19 → 15.33 | 88.51 → 88.26 |
| [MB](hcodec-me/mb.json) | 276907 → 274622 | 151897 → 149653 | 18.24 → 18.18 | 11.91 → 11.64 | 14.48 → 14.52 | 89.88 → 90.14 |
| [Skip](hcodec-me/skip.json) | 282410 → 266151 | 159920 → 122848 | 17.76 → 20.03 | 11.69 → 11.55 | 14.36 → 14.64 | 89.46 → 90.92 |
| [Joint](hcodec-me/joint.json) | 274877 → 296458 | 155503 → 168581 | 17.39 → 17.97 | 11.51 → 12.04 | 14.49 → 14.46 | 89.08 → 87.18 |

The shortest ME baseline frame took 16.67228 ms, just over budget despite rounding. In the combined pair 31/33 P1s improved, yet the shortest candidate command-to-IRQ interval alone was 16.826 ms. Hardware accounted for 17.09 ms of the 19.63 ms mean, leaving another 2.54 ms outside it. Both hardware and submission/return time need attention.

A post hoc filter on P1 JPEG size within 5% of the baseline left 0, 33, 4 and 16 pairs for ME, MB, Skip and combined respectively. Requiring the same P1 decode source left six combined pairs, all faster with mean savings of 2.98 ms. This small subset cannot establish pixel equivalence. Differences across separate trials cannot establish additive gains.

## Luma quality and playback

| Test | P1 samples | IDR dB | P1 dB | P1 SSIM | P1 edge MAE | P2 dB | P30 dB |
|---|---:|---:|---:|---:|---:|---:|---:|
| [ME](hcodec-me/me.json) | 10 → 10 | 41.93 → 38.61 | 51.19 → 45.08 | 0.9987 → 0.9960 | 1.88 → 2.78 | 51.17 → 45.26 | 50.87 → 47.25 |
| [MB](hcodec-me/mb.json) | 11 → 11 | 38.76 → 38.75 | 48.49 → 48.78 | 0.9971 → 0.9974 | 1.94 → 1.75 | 49.01 → 48.69 | 50.72 → 50.45 |
| [Skip](hcodec-me/skip.json) | 11 → 11 | 38.53 → 38.66 | 49.03 → 47.45 | 0.9978 → 0.9969 | 1.76 → 2.14 | 49.58 → 45.60 | 50.85 → 48.27 |
| [Joint](hcodec-me/joint.json) | 11 → 11 | 39.08 → 38.29 | 49.15 → 48.32 | 0.9978 → 0.9976 | 1.88 → 1.87 | 49.61 → 48.77 | 51.51 → 50.54 |

Each reference was a CPU decode of the same JPEG. Browser output was aligned by RTP timestamp within 1 ms. Only common indices were compared. Samples covered 2,040 blocks of 8×8 luma with PSNR from pooled squared error. Lower edge MAE is better. Color was not evaluated. Combined P1 PSNR fell 0.83 dB with similar edge MAE. In the ME pair even the untouched IDRs differed substantially in quality. The full P1 change cannot be attributed to the threshold.

| Test | Encode fps | Presented fps | H.264 Mbps | Browser Mbps | P50 ms | P95 ms | Dropped | Freezes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [ME](hcodec-me/me.json) | 59.55 → 59.51 | 59.45 → 59.41 | 3.97 → 4.53 | 4.07 → 4.60 | 97.06 → 104.84 | 105.17 → 126.09 | 0 → 0 | 0 → 0 |
| [MB](hcodec-me/mb.json) | 59.58 → 59.75 | 59.51 → 59.72 | 3.93 → 3.91 | 3.98 → 4.02 | 101.29 → 98.25 | 111.03 → 105.64 | 0 → 0 | 0 → 0 |
| [Skip](hcodec-me/skip.json) | 59.75 → 59.64 | 59.73 → 59.54 | 4.14 → 4.14 | 4.20 → 4.22 | 101.98 → 96.56 | 112.02 → 105.73 | 0 → 0 | 0 → 0 |
| [Joint](hcodec-me/joint.json) | 59.73 → 59.60 | 59.60 → 59.45 | 4.04 → 4.14 | 4.12 → 4.19 | 99.95 → 101.09 | 107.22 → 106.94 | 0 → 0 | 0 → 0 |

Headless Chrome 159 on Windows received LAN WebRTC. Presentation rate and receive bitrate use browser counter deltas. Latency from UVC dequeue to expected display was sampled roughly once a second with round-trip clock alignment and several milliseconds of uncertainty. Upstream HDMI, physical scanout and HID return are excluded. The combined P95 shift of 0.28 ms is below measurement resolution. The browser reported no drops or freezes. Some frames were lost between capture and encoding.

## Fixed input control

Mean P1 JPEG size changed by about 32% in the live ME pair. None of its 33 same-index pairs matched within 5% by size. The same N1 therefore also encoded a predecoded synthetic desktop with strict alternation of VDEC and uncorrected CPU frames, VDEC IDR then CPU P1. Each arm used 234 frames with refreshes every 18 frames. After dropping startup, the 12 P1 QPs matched across all arms in order. This separate control has a shorter cadence and no live camera or viewer.

| Arm | P1 mean ms | P1 min ms | Median cmd–IRQ ms | Mean P1 bytes | Stream bytes |
|---|---:|---:|---:|---:|---:|
| Control A | 21.15 | 19.90 | 18.636 | 67,425 | 2,717,029 |
| ME | 19.89 | 18.33 | 16.688 | 67,477 | 2,718,631 |
| MB | 21.81 | 20.02 | 18.640 | 67,559 | 2,719,184 |
| Skip | 21.82 | 19.83 | 18.663 | 67,425 | 2,717,045 |
| Joint | 19.12 | 18.34 | 16.676 | 67,555 | 2,719,578 |
| Control B | 21.33 | 20.05 | 18.642 | 67,425 | 2,717,029 |

The two control streams had identical full SHA-256 digests. ME alone shortened median hardware time by about 1.95 ms. Combining all three saved only another 0.013 ms on that metric, too small to establish a further gain in this short run. Neither MB nor Skip alone reproduced the ME improvement. Combined output grew by 2,549 bytes (0.094%). A different bitstream alone does not establish a quality change. All 72 P1s exceeded budget.

## Stability and rollback

| Test | Encoded | UVC gaps | Pipeline loss % | System CPU % | Peak RSS MiB | Min free CMA MiB | Max °C | Encode errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [ME](hcodec-me/me.json) | 3868 → 3926 | 0 → 0 | 0.54 → 0.81 | 39.58 → 42.06 | 45.45 → 50.89 | 0.39 → 0.63 | 54 → 56 | 0 → 0 |
| [MB](hcodec-me/mb.json) | 3810 → 3946 | 0 → 0 | 0.70 → 0.40 | 43.72 → 40.86 | 49.56 → 49.20 | 9.27 → 9.33 | 57 → 58 | 0 → 0 |
| [Skip](hcodec-me/skip.json) | 3824 → 3880 | 0 → 0 | 0.39 → 0.61 | 43.32 → 40.16 | 52.21 → 49.38 | 10.22 → 10.21 | 58 → 59 | 0 → 0 |
| [Joint](hcodec-me/joint.json) | 3826 → 3749 | 0 → 0 | 0.44 → 0.61 | 42.54 → 42.41 | 50.48 → 52.84 | 10.29 → 10.23 | 59 → 60 | 0 → 0 |

Completed live pairs recorded zero encode errors, new warnings or CMA allocation failures. System-wide free CMA in a 256 MiB pool was sampled roughly every 250 ms. The ME baseline reached 0.39 MiB free. Other users affect this figure, so exclusive driver use and memory savings cannot be inferred.

Three additional attempts tripped the safety guard and are excluded from performance comparisons.

- The initial MB attempt hit a UVC video URB resubmission warning (-1) at the post-capture checkpoint without observed USB re-enumeration.
- The first Skip candidate at index 2070 and the first combined run's all-off baseline at 1620 both logged `-EIO`, an encoder rebuild and a missed scheduled IDR. The P1 gate does not apply directly to those IDR requests. The baseline failure prevents attribution to Skip. The [core](../../venc-h264/encoder.c) can return the same error for a completion status mismatch, empty output or buffer overflow. The records cannot distinguish them. Capture hardware status and output length on the next failure before further tuning.

Every exit restored stock meson_vdec and 1080p30 with no probes left. OneKVM 0.2.9 container start time and restart count were unchanged. The independent 3390 service stayed idle. No candidate was installed persistently and no live images were saved. These short runs cannot establish long-term stability.
