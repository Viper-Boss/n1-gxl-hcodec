# N1 · Capping QP on forced IDRs

[Forced IDR cap 34 → 32](HCODEC-FORCE32.md) · P1 peaked at 26.53 ms and missed all 33 deadlines. IDR luma PSNR gained 1.68 dB with zero CMA allocation failures.

[中文](HCODEC-FORCED.zh-CN.md) · [Candidate patch](hcodec-forced/forced-idr.patch) · [Offline reproduction](hcodec-forced/README.md) · [Summary](hcodec-forced/summary.json) · [Frame data](hcodec-forced/live.jsonl.gz) · 2026-12-26

**The first P after a forced IDR (P1) improved at all 33 scheduled positions. All 33 still exceeded 16.67 ms.** Mean P1 fell from 35.43 to 24.55 ms, a 30.7% reduction. Peak P1 fell from 39.05 to 28.64 ms. Forced IDRs were clearer and the browser presented more frames, but receive bitrate and overall latency increased. Keep this experiment opt-in.

![Mean encode time of a forced IDR and the next five frames](hcodec-forced/results.svg)

## One setting changed

The [previous experiment](HCODEC-IDR.md) capped periodic IDRs. Early forced refreshes could still request QP 51. A coarsely quantized reference leaves details for P1 to restore. Both arms loaded the same module with `forced_idr_cap=0` in A and `forced_idr_cap=34` in B. Scheduled IDRs actually requested 51 and 34 respectively. Only planar rate control is affected. The I floor, fresh instance and rebuild protection, and P controller remain intact. No P1 midpoint patch was applied.

Both runs used a Phicomm N1, Linux 6.18.65-ophub, direct UVC 1920×1080 MJPEG 4:2:2 at 60 fps, PSCALE mode 3, two CPU workers with raw output and no extra luma correction, full-range BT.601, reused I420 DMA-BUF imports, HCODEC, a 3 Mbps request, `protect_start=1`, `periodic_idr_cap=34`, GOP 240 and refresh feedback. A then B used live input without fixed replay. P1 JPEGs averaged 306,205 and 309,093 bytes. Only one setting changed. Content, temperature and network feedback could still vary.

The [lab engine](hcodec-forced/schedule.patch) used the existing request path every 90 completed encodes from zero-based index 720 through 3600. All 33 requests per arm executed on the scheduled frame. We checked the refresh flag, keyframe flag and requested QP at kernel core entry. A had four additional forced refreshes and B had one. Their following P1s averaged 34.97 and 24.41 ms. Each arm had two periodic IDRs. Position comparisons below exclude startup, periodic and unscheduled events. Whole-run figures include them. The scheduled refreshes were more frequent than natural playback in the previous experiment, so bitrates across experiments are not directly comparable.

## Timing breakdown

| Position | Mean ms, A → B | Max ms, A → B | Late, A → B | Mean bytes, A → B |
|---|---:|---:|---:|---:|
| IDR | 11.81 → 12.15 | 12.40 → 12.69 | 0 → 0 | 35,044 → 125,079 |
| P1 | 35.43 → 24.55 | 39.05 → 28.64 | 33 → 33 | 282,579 → 201,240 |
| P2 | 14.33 → 14.77 | 17.29 → 19.03 | 1 → 2 | 27,234 → 35,438 |
| P3 | 13.95 → 13.88 | 17.02 → 14.80 | 1 → 0 | 9,097 → 13,424 |
| P4 | 13.98 → 13.69 | 17.17 → 17.25 | 2 → 1 | 5,976 → 7,471 |
| P5 | 13.37 → 13.63 | 14.02 → 15.49 | 0 → 0 | 4,016 → 5,415 |

P1 P95 fell from 36.53 to 25.70 ms. The command-to-IRQ interval fell from 31.72 to 21.84 ms, accounting for 9.88 ms of the 10.88 ms mean saving. **The fastest candidate P1 took 23.72 ms. Even the shortest command-to-IRQ interval took 19.98 ms.** Reducing submission or wakeup overhead alone cannot meet the deadline. CPU-sourced P1s averaged 35.13 → 24.37 ms and VDEC-sourced P1s 35.84 → 24.78 ms.

IDR plus P1 took 47.24 → 36.70 ms, still above the two-frame allowance of 33.33 ms. IDR through P5 took 102.87 → 92.66 ms, emitting 363,945 → 388,068 bytes on average. P2 got slightly slower without a broad shift of overruns to later frames. Both arms had 48/2886 late encodes across indices 720–3605. Whole-run maxima of 65.67 and 31.96 ms were both startup frames outside the forced cap. Do not credit this difference to the patch.

## Browser quality and latency

| Position | Matched per arm | Luma PSNR, dB | Block SSIM | Sample median display latency, ms |
|---|---:|---:|---:|---:|
| IDR | 11 | 23.01 → 36.67 | 0.7887 → 0.9815 | 93.82 → 102.74 |
| P1 | 8 | 47.51 → 48.23 | 0.9977 → 0.9976 | 125.84 → 106.83 |
| P2 | 4 | 49.24 → 50.30 | 0.9982 → 0.9984 | 119.41 → 107.28 |
| P30 | 31 | 49.96 → 50.09 | 0.9982 → 0.9982 | 93.91 → 105.22 |

The reference was raw CPU decode of each corresponding source JPEG. RTP timestamp matching, a maximum 1 ms frame skew and 2,040 blocks of 8×8 luma per frame were used. Sampling rotated through IDR, P1 and P2, plus P30. The two arms yielded 54 and 66 valid samples. Only the 54 positions common to both are shown. Matching controls the offset, not live content. PSNR uses pooled squared error. IDR luma PSNR rose 13.66 dB and edge MAE fell from 46.50 to 8.23. Few matched P1 and P2 samples were available. They cannot establish quality across all later frames or color fidelity.

| Run metrics | A off | B cap 34 |
|---|---:|---:|
| UVC / encoded fps | 59.80 / 59.15 | 59.89 / 59.46 |
| UVC sequence gaps / invalid frames | 4 / 0 | 0 / 0 |
| Pipeline losses / input | 43 / 3839 (1.12%) | 28 / 3834 (0.73%) |
| HCODEC mean / P95 | 13.47 / 14.62 ms | 13.44 / 14.60 ms |
| All frames late / encoded | 84 / 3796 | 81 / 3806 |
| RTP queue drops | 66 | 0 |
| Browser window | 56.85 s | 56.84 s |
| Browser receive / decode / present fps | 58.06 / 58.08 / 57.04 | 59.47 / 59.45 / 59.40 |
| Encode / browser receive | 4.526 / 4.620 Mbps | 4.627 / 4.725 Mbps |
| Display latency median / P95 | 94.12 / 103.48 ms | 105.34 / 109.46 ms |
| Jitter buffer / browser decode | 24.08 / 0.37 ms | 34.37 / 0.37 ms |
| Browser drops / packets lost / freezes | 0 / 0 / 3 | 0 / 0 / 0 |
| Process / system CPU | 127.56% / 42.99% | 129.22% / 43.02% |
| Mean RSS / min free CMA | 48.28 / 0.99 MiB | 47.59 / 0.50 MiB |
| Peak temperature | 57 °C | 57 °C |

Presentation gained 2.36 fps. Receive bitrate rose 2.3% and still exceeded the requested rate. Overall median latency increased 11.22 ms and mean jitter-buffer delay increased 10.29 ms. Lower sampled P1 latency can coexist with higher overall latency. Whole-run differences cannot be attributed solely to the cap. Minimum free CMA reached about 0.50 MiB. Long sessions and concurrent loads remain unverified.

Headless Chrome 159 on Windows received LAN WebRTC. Presentation counters and received bytes use deltas between the first and last valid reports. Independent samples approximately once per second estimated UVC dequeue to expected browser display, with 57 and 58 samples. The shortest of five clock exchanges was used about every ten seconds. Median half round trip was 3.70 ms in both arms. Upstream HDMI, scanout and HID return are excluded. Process CPU counts 100% per core. System CPU spans all cores.

## Restoration

The test took about 134 seconds with no encode errors or new kernel warnings. The original driver and 1080p30 were restored with no probes left. OneKVM 0.2.9 was unchanged, including container start time and restart count. The separate 3390 service remained idle. No candidate was installed persistently and no images were saved.
