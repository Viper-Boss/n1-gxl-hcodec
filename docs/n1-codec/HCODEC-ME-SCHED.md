# N1 · Higher ME step-2 thresholds and encoder scheduling

[ME 320 under load](HCODEC-TAIL320.md) · Dequeue, worker and RTP timing with separate P1 and ordinary P results.

[中文](HCODEC-ME-SCHED.zh-CN.md) · [Previous copy and queue study](HCODEC-EGRESS.md) · [Patches and verification](hcodec-me-sched/README.md) · [Summary](hcodec-me-sched/summary.json)

**Both 256 at default scheduling and 320 with CPU 1 and nice −5 met the deadline on 33/33 P1 calls in their respective arms.** Peaks were 16.54 and 16.37 ms. These short runs cannot establish a sustained hard deadline. We would keep 320 at default scheduling as the next baseline. Across three runs it hit 98/99 with a mean of 14.83 ms, P95 of 16.09 ms and peak of 16.94 ms. Patches remain on the experimental branch.

![P1 full-call means, P95 and on-time counts](hcodec-me-sched/me-sched.svg)

## Controls

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub, USB 1080p60 MJPEG 4:2:2. VDEC PSCALE mode 3 plus two CPU workers, raw decode without luma correction, DMA-BUF input, vmalloc CAPTURE and an eight-frame RTP queue. No injected pauses. Independent WebRTC to Windows Chrome bypassed OneKVM.

Same instrumented engine, target 3 Mbps, GOP 240, startup QP 38, periodic cap 34, protected forced IDR QP 40. One retry at 44 only for the known stall. P1 QP transition and macroblock sampling off. Each arm ran about 65 seconds. Compare the first P picture following each planned refresh every 90 frames from index 720 through 3600, 33 per arm. Extra receiver requests are excluded from that set. Times in ms. A call is on time if its unrounded duration is at most 1/60 s.

## ME thresholds

| Arm | Config | In / out KiB | HW | P1 mean / median / P95 / peak | On time | P1–5 total |
|---|---:|---:|---:|---:|---:|---:|
| 0A | 160 Auto | 285.08 / 203.23 | 15.15 | 15.99 / 15.91 / 16.55 / 16.66 | 33 | 71.41 |
| 0B | 192 Auto | 244.44 / 160.85 | 14.75 | 15.66 / 15.51 / 17.00 / 17.40 | 31 | 71.36 |
| 1A | 224 Auto | 245.08 / 162.29 | 14.61 | 15.45 / 15.31 / 16.45 / 17.18 | 32 | 69.90 |
| 1B | 256 Auto | 244.03 / 170.74 | 14.32 | 15.17 / 14.96 / 16.46 / 16.54 | 33 | 68.87 |
| 2A | 320 Auto | 257.68 / 187.52 | 14.07 | 14.94 / 14.89 / 15.51 / 16.94 | 32 | 69.70 |
| 2B | 160 Auto | 257.74 / 178.68 | 15.32 | 16.22 / 16.08 / 17.03 / 19.19 | 26 | 70.58 |
| 3A | 320 Auto | 260.50 / 195.16 | 13.98 | 14.83 / 14.74 / 15.37 / 16.65 | 33 | 68.71 |
| 3B | 320 CPU1 | 251.97 / 182.70 | 13.72 | 14.63 / 14.45 / 16.04 / 17.44 | 32 | 69.40 |
| 4A | 320 Auto -5 | 256.48 / 188.36 | 13.76 | 14.65 / 14.51 / 15.96 / 17.12 | 32 | 68.70 |
| 4B | 320 Auto | 256.16 / 188.47 | 13.74 | 14.73 / 14.47 / 16.16 / 16.39 | 33 | 69.06 |
| 6A | 320 Auto -5 | 254.53 / 175.38 | 13.80 | 14.67 / 14.55 / 15.74 / 17.74 | 32 | 68.57 |
| 6B | 320 CPU1 -5 | 267.68 / 185.67 | 13.95 | 14.76 / 14.65 / 15.88 / 16.37 | 33 | 69.63 |

- 0A–2B used ordinary scheduling. Sweep 160, 192, 224, 256 and 320, then repeat 160. Only the P1 step-2 SAD threshold in the final register write changes. Hardware time spans command function entry to IRQ entry. The full call includes submission, driver wait, buffer return, packet copy and requeue. Sizes are mean P1 JPEG input and H.264 output.
- At 224 and 256 the mean input sizes differed by about 1 KiB. At 256 all 33 met budget, averaging 15.17 with a peak of 16.54. At 224 the only late picture, index 2071, waited 1.03 for CPU time after wake. At 192 the two late pictures spent 1.96 and 1.56 from IRQ to core function return, while the user thread waited only 0.020 and 0.009 after wake.
- 2A and 2B differed by about 64 bytes of average JPEG input. Compared with 2B, 320 reduced mean call from 16.22 to 14.94, hardware time from 15.32 to 14.07 and peak from 19.19 to 16.94. The only late picture at 320, index 901, waited 1.68 after wake. We chose 320 for the scheduling experiment for its lowest mean and P95 in the sweep, with a wakeup spike still visible.
- Input was live. The two 160 arms had 33 and 26 on-time calls. Mean input was about 285 KiB at the first 160 and 244 KiB at 192. The previous heavier 160 run averaged about 338 KiB. Similar size cannot guarantee matched content, motion or actual QP. The differences between arms include input changes.

## CPU affinity and normal priority

| Arm | Config | CPU change | Pairs | Wake to run median / mean / P95 / peak | IRQ-return mean / P95 / peak | Outside HW | P2 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0A | 160 Auto | 24.1% | 33 | 0.035 / 0.038 / 0.094 / 0.099 | 0.113 / 0.152 / 0.386 | 0.84 | 14.28 |
| 0B | 192 Auto | 24.0% | 33 | 0.033 / 0.065 / 0.398 / 0.441 | 0.205 / 1.563 / 1.958 | 0.91 | 14.45 |
| 1A | 224 Auto | 24.6% | 33 | 0.031 / 0.060 / 0.081 / 1.026 | 0.113 / 0.169 / 0.473 | 0.84 | 14.10 |
| 1B | 256 Auto | 23.8% | 33 | 0.035 / 0.092 / 0.863 / 1.007 | 0.110 / 0.191 / 0.342 | 0.85 | 13.97 |
| 2A | 320 Auto | 24.1% | 33 | 0.034 / 0.089 / 0.300 / 1.678 | 0.111 / 0.230 / 0.320 | 0.87 | 13.84 |
| 2B | 160 Auto | 23.7% | 33 | 0.033 / 0.028 / 0.048 / 0.061 | 0.193 / 0.146 / 3.260 | 0.90 | 14.01 |
| 3A | 320 Auto | 24.5% | 33 | 0.034 / 0.076 / 0.075 / 1.431 | 0.098 / 0.151 / 0.186 | 0.85 | 13.79 |
| 3B | 320 CPU1 | 0.0% | 33 | 0.034 / 0.247 / 2.485 / 2.830 | 0.091 / 0.119 / 0.200 | 0.91 | 13.94 |
| 4A | 320 Auto -5 | 24.8% | 33 | 0.035 / 0.040 / 0.061 / 0.241 | 0.198 / 0.767 / 2.641 | 0.89 | 13.78 |
| 4B | 320 Auto | 24.1% | 33 | 0.034 / 0.073 / 0.503 / 0.846 | 0.185 / 0.794 / 1.865 | 0.99 | 14.07 |
| 6A | 320 Auto -5 | 24.0% | 33 | 0.031 / 0.029 / 0.058 / 0.080 | 0.137 / 0.158 / 1.556 | 0.86 | 13.77 |
| 6B | 320 CPU1 -5 | 0.0% | 33 | 0.035 / 0.140 / 1.206 / 1.617 | 0.097 / 0.162 / 0.165 | 0.81 | 13.91 |

Auto permits CPUs 0–3. CPU1 binds the userspace encoder worker to logical CPU 1. At preflight the VDEC, USB and network interrupts were concentrated on 0, 2 and 3 respectively. IRQ placement, kernel workers, CPU decoders and the RTP thread stayed untouched. All runs use SCHED_OTHER with nice 0 or −5. CPU change is the fraction of consecutive switch-ins on different CPUs. Wake-to-run measures the first wakeup and switch-in near buffer return. IRQ to return is a separate interval that includes any kernel worker delay.

- 3A → 3B changed affinity only. CPU changes fell from 24.5% to zero but wake-to-run P95 rose from 0.075 to 2.485. Picture 1171 came from the CPU decoder and waited 2.83 after wake for a total of 17.44. Pinning removes the option to run on another idle CPU.
- 4A → 4B removed the nice boost only. With nice −5, wake-to-run P95 fell from 0.503 to 0.061 and the mean call shortened by just 0.08. The late call at index 2251 in 4A took 17.12, including 2.64 between IRQ and driver return and only 0.010 waiting for the userspace worker. Raising that worker's priority cannot directly control kernel completion.
- 6A → 6B held nice −5 and added pinning. Peak fell from 17.74 to 16.37 and hits rose from 32 to 33. Mean rose from 14.67 to 14.76 and wake-to-run P95 from 0.058 to 1.206. In 6A, VDEC picture 2071 spent 2.513 in CAPTURE DQBUF against a median of 0.030 and P95 of 0.042. That span includes any preemption inside the call. This trace cannot separate the two.
- Pool identical settings by raw duration and take the sorted observation at rank ⌈0.95 × count⌉ for P95. At default scheduling, 160 hit 59/66 with mean 16.10 and P95 16.80. At 320 the figures were 98/99, mean 14.83 and P95 16.09. Boost alone at 320 hit 64/66 with mean 14.66, P95 15.74 and peak 17.74. The combination ran once with only about 0.29 ms of peak headroom. Repeat counts varied and run order was fixed.


## Viewer, quality and bandwidth

| Arm | Encoded / decoded / presented fps | Encoded / received Mbps | Delay P50 / P95 ms | Drops | CPU | Min free CMA MiB |
|---|---:|---:|---:|---:|---:|---:|
| 0A | 59.61 / 59.64 / 59.60 | 4.21 / 4.24 | 96.70 / 103.89 | 0.65% | 127.6% | 0.46 |
| 0B | 59.70 / 59.63 / 59.58 | 4.16 / 4.27 | 96.78 / 107.34 | 0.45% | 122.9% | 0.88 |
| 1A | 59.72 / 59.69 / 59.64 | 3.96 / 4.02 | 94.36 / 101.31 | 0.49% | 122.5% | 1.25 |
| 1B | 59.46 / 59.37 / 59.32 | 4.04 / 4.13 | 98.50 / 108.04 | 0.85% | 122.4% | 1.27 |
| 2A | 59.62 / 59.59 / 59.52 | 4.14 / 4.21 | 95.51 / 107.37 | 0.57% | 123.5% | 1.29 |
| 2B | 59.59 / 59.57 / 59.50 | 4.06 / 4.10 | 99.39 / 106.95 | 0.63% | 124.0% | 1.35 |
| 3A | 59.66 / 59.74 / 59.68 | 4.15 / 4.23 | 97.14 / 112.61 | 0.58% | 124.2% | 1.43 |
| 3B | 59.73 / 59.65 / 59.62 | 4.05 / 4.12 | 97.65 / 103.17 | 0.44% | 121.2% | 1.39 |
| 4A | 59.70 / 59.63 / 59.58 | 4.09 / 4.16 | 94.74 / 103.06 | 0.50% | 124.5% | 1.62 |
| 4B | 59.54 / 59.54 / 59.49 | 4.02 / 4.11 | 94.77 / 102.22 | 0.74% | 123.5% | 1.61 |
| 6A | 59.59 / 59.52 / 59.52 | 3.93 / 3.99 | 97.01 / 107.64 | 0.67% | 123.9% | 1.91 |
| 6B | 59.71 / 59.72 / 59.63 | 4.17 / 4.23 | 96.52 / 101.48 | 0.47% | 124.1% | 1.90 |

| Arm | IDR | P1 | P2 | P30 | Overall SSIM | P1 QP |
|---|---:|---:|---:|---:|---:|---:|
| 0A | 32.04 (11) | 47.57 (11) | 48.69 (11) | 49.85 (33) | 0.99383 | 18.27 |
| 0B | 32.64 (11) | 44.68 (11) | 50.97 (10) | 48.22 (33) | 0.99307 | 18.52 |
| 1A | 32.84 (11) | 48.72 (11) | 49.41 (11) | 50.56 (33) | 0.99307 | 18.39 |
| 1B | 33.08 (11) | 50.09 (11) | 49.99 (11) | 51.30 (33) | 0.99288 | 17.67 |
| 2A | 32.45 (11) | 49.51 (11) | 48.73 (10) | 50.84 (33) | 0.99229 | 17.61 |
| 2B | 32.35 (11) | 48.48 (11) | 48.95 (11) | 50.88 (33) | 0.99235 | 18.27 |
| 3A | 32.22 (11) | 49.41 (11) | 50.37 (11) | 51.39 (33) | 0.99188 | 17.27 |
| 3B | 32.29 (11) | 48.84 (11) | 49.80 (11) | 51.05 (33) | 0.99418 | 17.12 |
| 4A | 32.21 (11) | 49.14 (11) | 49.90 (11) | 50.96 (33) | 0.99404 | 17.00 |
| 4B | 32.20 (11) | 49.06 (11) | 49.96 (11) | 51.18 (33) | 0.99412 | 17.03 |
| 6A | 32.50 (11) | 49.15 (11) | 50.55 (11) | 51.77 (33) | 0.99369 | 17.24 |
| 6B | 31.90 (11) | 45.93 (11) | 49.11 (11) | 49.52 (33) | 0.99315 | 18.18 |

| Arm | Config | P1 pack / write | Queue P95 / peak | Depth before push | Full / skipped | Freezes / ms |
|---|---:|---:|---:|---:|---:|---:|
| 0A | 160 Auto | 1.83 / 34.89 | 0.87 / 39.34 | 2 | 0 / 0 | 0 / 0 |
| 0B | 192 Auto | 1.50 / 29.14 | 0.57 / 34.17 | 1 | 0 / 0 | 0 / 0 |
| 1A | 224 Auto | 1.41 / 27.83 | 0.48 / 61.38 | 2 | 0 / 0 | 0 / 0 |
| 1B | 256 Auto | 1.49 / 29.98 | 0.79 / 67.67 | 2 | 0 / 0 | 0 / 0 |
| 2A | 320 Auto | 1.65 / 32.37 | 0.77 / 55.06 | 2 | 0 / 0 | 0 / 0 |
| 2B | 160 Auto | 2.05 / 31.95 | 0.64 / 74.29 | 2 | 0 / 0 | 0 / 0 |
| 3A | 320 Auto | 1.70 / 32.61 | 0.75 / 48.65 | 2 | 0 / 0 | 0 / 0 |
| 3B | 320 CPU1 | 1.57 / 30.44 | 0.49 / 106.67 | 3 | 0 / 0 | 0 / 0 |
| 4A | 320 Auto -5 | 1.73 / 31.84 | 0.82 / 56.61 | 2 | 0 / 0 | 0 / 0 |
| 4B | 320 Auto | 1.66 / 33.29 | 0.73 / 56.68 | 1 | 0 / 0 | 0 / 0 |
| 6A | 320 Auto -5 | 1.52 / 31.17 | 0.58 / 78.01 | 3 | 0 / 0 | 0 / 0 |
| 6B | 320 CPU1 -5 | 1.55 / 32.24 | 0.58 / 47.72 | 3 | 0 / 0 | 0 / 0 |

Rates use encoder counters, Chrome decode counters and `presentedFrames`. Bitrates cover H.264 output and browser receive counters respectively. Delay spans dequeue to expected presentation, excluding the signal source and display scanout. Drops cover capture to encoding. Sender queue losses appear separately. CPU combines the capture process and engine, 100% per core. Free CMA is the minimum sampled at 4 Hz.

Quality columns give browser luma PSNR in dB with sample counts, referenced to CPU decode of the same JPEG with at most 1 ms matching skew. P30 is the 30th predicted picture after a keyframe. SSIM combines all matched samples. P1 packetization and write means cover the scheduled pictures. They run on a separate RTP thread outside the encoding call. Queue time covers all sent frames.


From 2B to 2A, P1 luma PSNR went from 48.48 to 49.51 dB, P30 from 50.88 to 50.84 dB and overall SSIM from 0.99235 to 0.99229. Mean P1 bytes grew about 4.9% and received bitrate rose from 4.10 to 4.21 Mbps. Frequent forced refreshes were part of this test. Actual rates exceeded the 3 Mbps target. Actual P1 QP varied too, so the data cannot establish an image quality gain from the threshold itself.

In the same pair, Chrome presentation went from 59.50 to 59.52 fps, median delay from 99.39 to 95.51 ms and P95 from 106.95 to 107.37 ms. The median half round trip used for clock alignment was about 3.75 and 3.95 ms respectively. These figures do not establish a consistent reduction in viewer delay.

Chrome presented 59.63 fps in 6B at median delay 96.52 ms, P95 101.48 ms and 4.23 Mbps received. P1 PSNR was 3.22 dB lower than in 6A and P30 was 2.25 dB lower. Input averaged about 13 KiB more and mean P1 QP rose by 0.94. We cannot attribute the difference to pinning or promise unchanged quality. Repeat the default and combined configurations with identical input and trace switch-outs alongside driver time during CAPTURE dequeue.

## Guard stop and recovery

The first arm of pair 5 triggered one `uvcvideo ... Failed to resubmit video URB (-1)` warning near shutdown at about 65 s. The last counter showed 3,850 encoded and zero encoder errors. The guard could not establish both the shutdown window and a complete gap-free capture record. It aborted before the second arm. The [incomplete counters](hcodec-me-sched/run5.jsonl.gz) are archived separately and excluded from performance and stability totals. The kernel log showed no USB disconnect or re-enumeration during this attempt. After checking the device, driver and idle state, we restarted the pair as run 6 under identical guards.

The six complete pairs encoded 45,921 pictures with 408 forced refreshes. Of 396 scheduled P1 calls, 382 met budget. The longest hardware span was 16.06 ms. No encoder errors, controlled retries, CMA failures, RTP queue drops or browser freezes were observed in the complete pairs. UVC sequence gap counters summed to five. Capture-to-encode drops ranged from 0.44% to 0.85%. At most three frames were waiting before enqueue, yet peak queue time reached 106.67 ms. Peak temperature was 59 °C and combined peak RSS was 53.45 MiB. Minimum sampled free CMA was only 0.46 MiB. Short tests leave sustained operation and heavier motion open.

All attempts, including the guard stop, restored stock meson_vdec, unloaded the test encoder and returned capture to MJPEG 1080p30. Final checks showed no remaining dynamic probes, healthy OneKVM 0.2.9 with unchanged start time and zero restarts, and the original independent service version. No persistent scheduling changes or production branch updates.
