# N1 · Lowering the forced IDR QP cap from 34 to 32

[P1 motion estimation, macroblock and Skip trials](HCODEC-ME.md) · Combined mean 22.36 → 19.63 ms, still over 16.67 ms. Experimental switches default off.

[中文](HCODEC-FORCE32.zh-CN.md) · [Driver patch](hcodec-forced/forced-idr.patch) · [Trial patch](hcodec-force32/force32-lab.patch) · [Reproduction](hcodec-force32/README.md) · [Summary](hcodec-force32/summary.json) · [Frame data](hcodec-force32/live.jsonl.gz) · 2026-12-26

**The 16.67 ms deadline remains out of reach.** At 32, the first P after a scheduled forced IDR (P1) averaged 25.19 ms. The fastest took 23.29 ms. All 33 missed the deadline. Compared with 34 in this run, peak time fell from 32.81 to 26.53 ms while the mean improved by only 1.00 ms. Forced IDRs were clearer. Presentation rate did not improve and latency P95 rose. Keep 32 as an experimental quality option with defaults unchanged.

![Mean time for the forced refresh and five following frames](hcodec-force32/results.svg)

## Single variable and sampling

We reused the [previous driver and lab engine](HCODEC-FORCED.md). Both `forced_idr_cap=34` in A and `forced_idr_cap=32` in B were already supported by the identical driver binary. Core entry probes confirmed requested QP 34 and 32 on every scheduled IDR. Both arms retained periodic cap 34, startup protection, GOP 240, on-demand refresh, a 3 Mbps request and I420 DMA-BUF import reuse. The Phicomm N1 ran ARM64 Linux 6.18.65-ophub. Direct UVC capture used 1920×1080 MJPEG 4:2:2 at 60 fps. Mode 3 VDEC and two CPU workers decoded distinct source frames with no extra luma correction. Full-range BT.601 and HCODEC hardware encoding were used.

A then B ran for roughly 64 seconds each with mean JPEG sizes of 322,981 and 322,982 bytes. Live content was not locked. Each arm requested a forced refresh every 90 successful encodes from index 720 to 3600. All 33 executed on the requested frame. Each arm also had one unscheduled forced refresh (indices 321 and 453) and two periodic refreshes. Position statistics use the 33 scheduled events only. Whole-run figures retain the other events. Arrows read 34 → 32.

## Encode spikes

| Position | Mean ms | Max ms | Late | Mean bytes |
|---|---:|---:|---:|---:|
| IDR | 12.57 → 12.69 | 15.66 → 13.48 | 0 → 0 | 136,083 → 152,342 |
| P1 | 26.19 → 25.19 | 32.81 → 26.53 | 33 → 33 | 211,758 → 188,285 |
| P2 | 14.92 → 14.66 | 17.95 → 16.43 | 2 → 0 | 35,774 → 35,019 |
| P3 | 14.21 → 13.99 | 20.15 → 15.37 | 1 → 0 | 12,028 → 11,219 |
| P4 | 13.79 → 13.84 | 15.59 → 15.74 | 0 → 0 | 6,867 → 6,860 |
| P5 | 13.83 → 13.65 | 17.25 → 16.76 | 1 → 1 | 4,439 → 2,928 |

- P1 P95 fell from 31.35 to 26.27 ms. Counts above 27 ms fell from five to zero. Only 18/33 pairs were faster, with median paired savings of 0.12 ms. The 19.1% peak improvement in this run largely reflects fewer slow outliers.
- Command to IRQ averaged 22.71 → 22.54 ms with medians of 22.41 → 22.95 ms. At 32 even the shortest interval took **21.28 ms**. All 33 exceeded budget in hardware alone. CPU-sourced P1 averaged 25.56 → 24.33 ms (18 → 11 frames), VDEC-sourced 26.95 → 25.62 ms (15 → 22 frames). The source mix varied.
- IDR plus P1 took 38.76 → 37.88 ms, still over 33.33 ms for two frames. IDR through P5 took 95.51 → 94.02 ms and 406,949 → 396,652 bytes. P2 through P5 missed four deadlines in A and one in B. Whole-run maxima of 67.45 and 36.29 ms were startup frames outside the forced cap.

## Quality and browser playback

| Position | Pairs | Luma PSNR, dB | Block SSIM | Sample median display latency, ms |
|---|---:|---:|---:|---:|
| IDR | 11 | 35.91 → 37.60 | 0.9813 → 0.9832 | 103.14 → 101.86 |
| P1 | 11 | 47.08 → 46.41 | 0.9975 → 0.9970 | 112.18 → 109.88 |
| P2 | 11 | 48.52 → 48.77 | 0.9979 → 0.9979 | 105.04 → 103.05 |
| P30 | 33 | 49.54 → 49.36 | 0.9981 → 0.9980 | 102.74 → 101.45 |

Each arm yielded 66 luma samples matched by encode position. The reference was CPU decode of the same source JPEG. RTP timestamps aligned browser output with at most 1 ms frame skew. Each sample covered 2,040 blocks of 8×8 luma. PSNR uses pooled squared error. IDR gained 1.68 dB and edge MAE fell from 8.66 to 6.46. P1 lost 0.67 dB. This does not establish an overall quality gain. Color was not evaluated.

| Run metrics | A · 34 | B · 32 |
|---|---:|---:|
| Capture / encode fps | 59.59 / 59.05 | 59.64 / 59.00 |
| UVC sequence gaps / invalid | 4 / 0 | 1 / 0 |
| Pipeline losses / input | 36 / 3813 (0.94%) | 43 / 3873 (1.11%) |
| HCODEC mean / P95 | 13.52 / 14.65 ms | 13.49 / 14.50 ms |
| Late / encoded | 86 / 3777 | 79 / 3830 |
| Browser window | 56.97 s | 56.82 s |
| Browser receive / decode / present fps | 59.10 / 59.05 / 58.95 | 58.99 / 58.96 / 58.82 |
| Encode / receive bitrate | 4.730 / 4.850 Mbps | 4.708 / 4.844 Mbps |
| Display latency median / P95 | 104.97 / 108.81 ms | 101.71 / 113.68 ms |
| Jitter buffer / browser decode | 34.05 / 0.31 ms | 32.56 / 0.39 ms |
| RTP queue drops / network packets lost | 0 / 0 | 0 / 0 |
| Browser drops / freezes | 0 / 0 | 1 / 1 |
| Process / system CPU | 132.14% / 43.96% | 131.86% / 43.91% |
| Mean RSS / peak temperature | 48.60 MiB / 56 °C | 48.29 MiB / 57 °C |

Receive bitrate barely changed and exceeded the request. Median delay fell 3.26 ms while P95 rose 4.87 ms. In B the browser report at 4.26 seconds already included one drop and a 292 ms freeze. The first scheduled sample at frame 720 returned at 4.66 seconds. Source timestamps from the first playback keyframe 453 to 720 spanned 4.51 seconds. The data do not link this freeze to scheduled refreshes. Whole-run statistics retain it.

LAN WebRTC fed headless Chrome 159 on Windows. Presentation and bitrate use counter deltas between valid reports. Independent samples roughly once per second estimated UVC dequeue to expected display, with 58 and 57 observations. The shortest of five clock exchanges was used roughly every ten seconds. Median half round trips were 3.50 and 3.45 ms, comparable to the median change. Upstream HDMI, scanout and HID return are excluded. Process CPU counts 100% per core. System CPU spans all cores.

## CMA and restoration

| System CMA and stability | A · 34 | B · 32 |
|---|---:|---:|
| Samples at about 4 Hz | 244 | 248 |
| Free before load / after unload | 17.51 / 52.00 MiB | 52.85 / 50.95 MiB |
| Median free after 5 s | 1.86 MiB | 1.94 MiB |
| Min free / peak non-free | 1.80 / 254.20 MiB | 1.94 / 254.06 MiB |
| Samples below 1 MiB free | 0 | 0 |
| Successful / failed allocations | 35 / 0 | 35 / 0 |
| Encode errors / new warnings | 0 / 0 | 0 / 0 |

Both arms sampled system-wide free pages and allocation counts for a 256 MiB CMA pool. Non-free pages include other users and movable pages. They do not measure exclusive driver usage. Sampling every 250 ms can miss shorter dips. Cumulative kernel counters track allocation failures separately. Starting headroom differed, so the 0.14 MiB difference in minima cannot establish a saving. Free headroom was small and this short test does not establish long-term stability.

The complete test took 133.77 seconds. Stock driver and 1080p30 were restored, with no probes left. OneKVM 0.2.9 was unchanged, including container start time and restart count. The separate 3390 service remained idle. No candidate was installed persistently and no images were saved.
