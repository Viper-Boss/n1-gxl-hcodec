# N1 · HCODEC dequeue, kernel scheduling and RTP writes under load

[ME 320 on ordinary P pictures](HCODEC-ALLP320.md) · Timing, text sharpness and Chrome presentation on identical replay input.

[中文](HCODEC-TAIL320.zh-CN.md) · [Earlier threshold and scheduling study](HCODEC-ME-SCHED.md) · [Patches and checks](hcodec-tail320/README.md) · [Summary](hcodec-tail320/summary.json)

**The 16.67 ms deadline was not sustained.** Combining all three changes hit 15/16, mean P1 15.94, peak 17.46. Chrome presented 37.33 fps. Other P pictures spent about 26.6 ms in hardware, the main limit on 60 fps here. Larger RTP payloads reduced average write cost but queue spikes remained.

![P1, other predicted pictures and Chrome presentation](hcodec-tail320/tail.svg)

## Controlling the input

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. Hardware VDEC in PSCALE mode 3 plus two CPU workers, no luma correction, DMA-BUF input. Only the first predicted picture after a keyframe gets ME step-2 threshold 320. CAPTURE uses vmalloc. RTP queue capacity stays at eight frames without injected pauses. All four CPUs remain available to the userspace encoder at SCHED_OTHER, nice 0. Target 3 Mbps, GOP 240, forced refresh guard 40, one retry at 44 only for a known stall, P1 QP transition disabled.

Each arm starts from the same frame and loops 12 synthetic 1920×1080 JPEG 4:2:2 images from RAM at 60 fps. Dense small text, fine edges and a moving bar chart average about 305 KB per picture. We check file hashes, total bytes and individual frame sizes. Distinct sizes identify the 12 pictures at encoder input. The decoder sees the same sequence. Overload changes which frames reach the encoder, their decode paths and QP. Timing each arm independently allows a few loops of difference at shutdown. These results cover real N1 hardware and Windows Chrome under this workload. No UVC stream was opened.

The instrumented pilot fed 3,841 frames and encoded 2,410. Only 19 scheduled P1s completed, below the original requirement of 33. The guard stopped and restored stock. [Pilot counters](hcodec-tail320/run0.jsonl.gz) are separate. The formal comparison uses the first 16 scheduled P1s, following forced refreshes every 90 pictures at indices 720 through 2070. The actual refresh schedule stayed unchanged. All pictures count toward throughput, bandwidth and stability. Arms ran about 64 s each. A and B identify order, Base is the control. Times are in ms.

## Full call and hardware

| Arm | P1 mean / median / peak | Hits | P1 HW mean / peak | Other P HW / call mean | Mean QP P1 / other P | Mean P1–5 total |
|---|---:|---:|---:|---:|---:|---:|
| 1A Base | 15.91 / 15.84 / 17.34 | 15/16 | 15.24 / 15.56 | 26.62 / 27.12 | 48.75 / 49.63 | 131.83 |
| 1B DQ | 16.26 / 15.90 / 18.29 | 13/16 | 15.32 / 15.63 | 26.65 / 27.17 | 50.38 / 50.84 | 132.06 |
| 2A WQ | 16.03 / 15.85 / 18.95 | 15/16 | 15.32 / 15.72 | 26.63 / 27.14 | 49.69 / 50.42 | 132.82 |
| 2B Base | 16.11 / 16.00 / 19.63 | 15/16 | 15.30 / 15.70 | 26.55 / 27.06 | 49.69 / 50.42 | 134.26 |
| 3A Base | 16.06 / 15.97 / 18.45 | 15/16 | 15.32 / 15.84 | 26.50 / 26.99 | 49.50 / 50.28 | 131.11 |
| 3B RTP | 15.92 / 15.81 / 18.32 | 15/16 | 15.28 / 15.57 | 26.61 / 27.12 | 49.69 / 50.42 | 132.42 |
| 4A All | 15.94 / 15.91 / 17.46 | 15/16 | 15.28 / 15.73 | 26.58 / 27.09 | 48.62 / 49.61 | 132.41 |
| 4B Base | 16.24 / 15.94 / 19.88 | 14/16 | 15.41 / 15.82 | 26.72 / 27.25 | 49.69 / 50.38 | 132.68 |

The full call spans userspace preparation through packet copy and requeue. We compare unrounded calls with 1/60 s. Hardware time spans command function entry to IRQ entry. Other P pictures exclude keyframes and P1s in the 720–2075 window. At 16 scheduled P1s per arm, nearest-rank P95 equals the peak.

Across 128 scheduled P1s the longest hardware span was 15.835. Full calls hit 117 deadlines. Nine of 11 misses had user wake-to-run above 1 ms. The other two showed time inside the outer dequeue interval and before submission. From 4B to 4A the mean fell 0.30 and the peak fell 2.41. Two late pictures became one with a wake delay of 1.490. Each comparison ran once and cannot establish a sustained improvement.

All 10,592 other P pictures in the window missed the budget. Hardware means ranged from 26.50 to 26.72, full calls from 26.99 to 27.25. Even a zero-cost dequeue would leave this workload below 60 fps. A future isolated experiment could examine ordinary P motion search and early exit thresholds while tracking QP and text detail. These settings stayed unchanged here.

## DQBUF and workers

| Arm | Dispatch median / peak | Worker runnable / IRQ-return peaks | Wake-to-run peak | DQ pre / inner / post medians | DQ median / peak | Inner switches |
|---|---:|---:|---:|---:|---:|---:|
| 1A Base | 0.050 / 0.142 | 0.799 / 0.930 | 1.083 | 0.020 / 0.006 / 0.013 | 0.040 / 0.064 | 0 |
| 1B DQ | 0.055 / 0.163 | 0.357 / 0.325 | 1.978 | 0.019 / 0.006 / 0.012 | 0.040 / 0.054 | 0 |
| 2A WQ | 0.052 / 0.164 | 0.127 / 0.160 | 2.835 | 0.018 / 0.006 / 0.013 | 0.038 / 0.127 | 0 |
| 2B Base | 0.047 / 0.089 | 0.169 / 0.274 | 0.254 | 0.019 / 0.007 / 0.013 | 0.039 / 3.720 | 0 |
| 3A Base | 0.058 / 0.109 | 0.143 / 0.212 | 2.439 | 0.020 / 0.007 / 0.013 | 0.040 / 0.072 | 0 |
| 3B RTP | 0.052 / 0.157 | 0.109 / 0.143 | 2.462 | 0.019 / 0.006 / 0.011 | 0.036 / 0.096 | 0 |
| 4A All | 0.055 / 0.097 | 0.147 / 0.230 | 1.490 | 0.019 / 0.007 / 0.015 | 0.041 / 0.079 | 0 |
| 4B Base | 0.060 / 0.128 | 0.121 / 0.175 | 3.579 | 0.019 / 0.006 / 0.012 | 0.037 / 0.088 | 0 |

Dispatch spans queueing to work function entry. Worker runnable time is the sched_info run-delay increment from work entry to near encode completion. It can overlap IRQ-to-return time. Wake-to-run tracks the userspace encoder on buffer return. DQ spans time before the driver wrapper, the v4l2_m2m_ioctl_dqbuf call and the remaining interval through the userspace timestamp. Outer intervals include syscall handling, measurement and any switch-outs. Column maxima can come from different frames.

- 1A → 1B skipped only the first speculative nonblocking dequeue. Poll still has a deadline and EAGAIN handling. Both had median successful dequeue 0.040. In 1B picture 1981 already took 2.088 before QBUF.
- 2B → 2A changed only the encoding work item to system_highpri_wq. System priority and IRQs stayed untouched. Both met 15/16 deadlines. In 2A picture 1531 waited 2.835 after wake while dispatch took 0.048.
- **2B picture 1441 reproduced a DQ tail.** A 19.632 call contained a 3.720 dequeue. Pre, inner and post times were 0.018, 0.007 and 3.696. The scheduler recorded 3.644 off CPU during the last interval, 98% of dequeue time. These records cannot identify which task occupied the CPU or retrospectively establish the cause of the earlier 2.513 spike.

## RTP writes

| Arm | IDR KiB / packets | IDR pack / write / thread CPU | Peak IDR write / slowest packet overall | P1 write / thread CPU | Queue P95 / peak | ≥4 ms / successful packets |
|---|---:|---:|---:|---:|---:|---:|
| 1A Base | 125.11 / 112.94 | 1.31 / 18.96 / 18.06 | 24.20 / 5.71 | 2.87 / 2.73 | 0.80 / 17.96 | 11/16626 |
| 1B DQ | 124.84 / 112.75 | 1.42 / 22.35 / 20.62 | 36.88 / 4.17 | 2.01 / 1.93 | 1.06 / 24.98 | 1/16873 |
| 2A WQ | 124.93 / 112.81 | 1.32 / 19.39 / 18.17 | 37.85 / 6.92 | 2.02 / 1.98 | 0.85 / 25.69 | 6/16662 |
| 2B Base | 125.31 / 113.19 | 1.34 / 22.28 / 19.41 | 47.56 / 5.80 | 2.19 / 2.05 | 1.38 / 31.28 | 5/16771 |
| 3A Base | 125.04 / 112.94 | 1.50 / 21.14 / 19.25 | 35.78 / 10.03 | 2.23 / 2.17 | 1.08 / 22.25 | 5/16617 |
| 3B RTP | 124.99 / 96.19 | 1.53 / 15.24 / 14.38 | 22.77 / 7.57 | 1.69 / 1.46 | 0.89 / 70.39 | 10/14391 |
| 4A All | 124.89 / 96.19 | 1.39 / 16.67 / 16.12 | 23.76 / 5.44 | 2.79 / 2.66 | 0.92 / 10.13 | 1/14599 |
| 4B Base | 124.74 / 112.62 | 1.51 / 24.22 / 20.68 | 73.06 / 10.47 | 2.23 / 2.14 | 1.36 / 60.64 | 7/16938 |

IDR figures cover the 16 planned refreshes. We measured packetization, wall time across write_rtp calls and sender thread CPU time. Thread time includes other async work on this runtime. Wall time also includes scheduling delay. Their difference cannot isolate network blocking. Packet intervals end at successful writes. Slowest packet and queue statistics cover the full session. Sending runs on a separate thread.

3A → 3B raised only the RTP payload limit from 1150 to 1350 bytes. Scheduled IDRs around 125 KiB fell from 112.94 to 96.19 packets each. Mean writes fell from 21.14 to 15.24, about 28%, and thread CPU from 19.25 to 14.38. Chrome presentation increased only 0.12 fps. Evaluate larger payloads only on a verified LAN path.

The longest queue delay was 70.395 at picture 698 in 3B. The preceding 199,280-byte keyframe outside the scheduled P1 window took 85.600 to write 149 packets with 48.671 of thread CPU and four intervals of at least 4 ms. Picture 1080 in 4B spent 73.063 writing and 33.518 on thread CPU, leaving its P1 waiting 60.638. Bursts of writes delayed following pictures without filling the queue. Further tracing would need to distinguish runtime waits, scheduling and socket writability.

## Viewer, bandwidth and quality

| Arm | Encoded / decoded / presented fps | Out / in Mbps | Delay P50 / P95 | Drops | Ready drops | CPU | Min free CMA MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1A Base | 37.70 / 37.27 / 37.29 | 2.49 / 2.43 | 137.22 / 142.70 | 37.18% | 1410 | 116.8% | 2.34 |
| 1B DQ | 37.60 / 37.18 / 37.18 | 2.52 / 2.49 | 134.25 / 139.48 | 37.34% | 1401 | 117.4% | 2.37 |
| 2A WQ | 37.81 / 37.36 / 37.36 | 2.49 / 2.44 | 132.17 / 145.78 | 36.99% | 1403 | 116.6% | 2.41 |
| 2B Base | 37.79 / 37.32 / 37.34 | 2.48 / 2.44 | 137.30 / 147.60 | 37.03% | 1410 | 116.5% | 2.45 |
| 3A Base | 37.81 / 37.38 / 37.40 | 2.50 / 2.45 | 137.88 / 145.19 | 37.01% | 1410 | 116.5% | 2.48 |
| 3B RTP | 37.91 / 37.52 / 37.52 | 2.52 / 2.48 | 131.79 / 152.19 | 36.84% | 1378 | 116.5% | 2.48 |
| 4A All | 37.77 / 37.37 / 37.33 | 2.50 / 2.43 | 133.31 / 143.99 | 37.07% | 1435 | 116.1% | 2.56 |
| 4B Base | 37.56 / 37.09 / 37.07 | 2.52 / 2.45 | 136.02 / 164.85 | 37.42% | 1445 | 116.7% | 2.50 |

| Arm | IDR | P1 | P2 | P30 | Overall PSNR | SSIM | Edge ratio |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1A Base | 29.07 (6) | 26.04 (5) | 26.16 (5) | 25.52 (16) | 26.19 | 0.95327 | 0.804 |
| 1B DQ | 29.07 (6) | 25.52 (5) | 25.86 (5) | 25.72 (16) | 26.17 | 0.95055 | 0.793 |
| 2A WQ | 29.07 (6) | 25.82 (5) | 26.08 (5) | 25.85 (16) | 26.33 | 0.95285 | 0.800 |
| 2B Base | 29.06 (6) | 25.94 (5) | 25.79 (5) | 25.74 (16) | 26.24 | 0.95130 | 0.799 |
| 3A Base | 29.07 (6) | 26.01 (5) | 25.83 (5) | 25.82 (16) | 26.30 | 0.95213 | 0.800 |
| 3B RTP | 29.05 (6) | 25.86 (5) | 25.73 (5) | 25.70 (16) | 26.19 | 0.95104 | 0.797 |
| 4A All | 29.06 (6) | 26.00 (5) | 25.95 (5) | 25.92 (16) | 26.38 | 0.95315 | 0.803 |
| 4B Base | 29.06 (6) | 25.84 (5) | 25.99 (5) | 25.77 (16) | 26.27 | 0.95209 | 0.796 |

Rates use N1 encoder counters, Chrome decode counters and presentedFrames. Estimated delay starts before writing a replay frame to the pipe and ends at expected presentation, excluding USB, source and display scanout. Drops span replay input to encoder output. CPU combines replay and engine with 100% per core. Free CMA was sampled at 4 Hz. Receiver luma samples use CPU decoding of the same JPEG as reference with at most 1 ms of matching skew. PSNR in dB includes sample counts in parentheses. P30 is the 30th predicted picture. An edge ratio below one indicates weaker sampled edges than the reference.

From 4B to 4A, presentation went from 37.07 to 37.33 fps and median delay from 136.02 to 133.31. Median clock alignment half round trip was around 3.2, so the delay difference is inconclusive. Overall luma PSNR went from 26.27 to 26.38 dB, SSIM from 0.95209 to 0.95315 and the edge ratio stayed near 0.80. Mean ordinary P QP near 50 and weaker edges warrant attention to text quality. The study has 256 matched quality samples in total.

## Stability and restoration

The four completed pairs fed 30,737 frames and encoded 19,330. Drops included 11,292 after decode readiness, 98 in decoding and 17 in scheduling. Across 162 forced refreshes there were zero encoding errors, retries, CMA failures, RTP queue drops, receiver packet losses or freezes. Peak temperature was 58 °C, combined peak RSS 63.73 MiB and minimum free CMA 2.34 MiB. These are short trials.

All five attempts restored stock meson_vdec and unloaded the test encoder. Capture remained MJPEG 1080p30. OneKVM 0.2.9 was healthy with unchanged start time and zero restarts. Temporary files were removed after digest checks and no probes remained. The changes are confined to the experimental branch.
