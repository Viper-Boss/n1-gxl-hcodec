# N1 · P1 motion estimation step-2 threshold sweep

[ME 160 copy and RTP stall study](HCODEC-EGRESS.md) · With vmalloc CAPTURE, mean P1 user copy fell from 2.90 to 0.25 ms.

[中文](HCODEC-ME-SWEEP.zh-CN.md) · [Prior timing study](HCODEC-INSIDE.md) · [Candidate patch](hcodec-me-sweep/threshold.patch) · [Offline verification](hcodec-me-sweep/README.md) · [Summary](hcodec-me-sweep/summary.json)

**160 gave the fastest camera P1, averaging 18.28 ms per call and peaking at 20.76 ms. The 16.67 ms goal remains unmet.** 128 was the lowest tested threshold with all 33 camera command-to-IRQ intervals within budget. All 198 scheduled camera P1 calls including the repeat were late. The candidate stays experimental with production defaults unchanged.

![Command to IRQ and total P1 call time on fixed and camera inputs](hcodec-me-sweep/threshold.svg)

## Controls

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. In one module, vary only the low 12 bits of the final `HCODEC_ME_SAD_ENOUGH_23` write for the first predicted planar picture after a keyframe (P1). The read-only `p1_step2_sad` replaces the earlier `p1_step2_64` switch. Values 64, 80, 96, 128 and 160 select the override. Zero (default) or an unlisted value preserves the incoming word. The normal threshold is 17. Other experimental switches and 400 µs macroblock sampling stay off. Keep the command and IRQ probes.

Startup QP 38, periodic IDR cap 34, protected forced IDR QP 40, one retry at QP 44 only for the previously identified stall. JPEG classification and P1 QP transition off. VDEC PSCALE mode 3 and raw CPU decode without luma correction. Times are in ms. HW spans command function entry to interrupt handler entry, including launch and interrupt response. Call spans the engine encode operation. Late counts use 1/60 s before rounding.

## Fixed failure fixture

Predecode the same synthetic 315,597-byte Q55 JPEG to I420 on VDEC and CPU and alternate the inputs. Each threshold ran 270 frames with an IDR every nine frames. Excluding startup leaves 29 P1s per threshold, all groups averaging QP 39.79.

| Run | SAD | HW | Call mean / peak | Late | P1 bytes | P2 | P1–5 total |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | 64 | 20.94 | 22.58 / 27.29 | 29 | 14,485 | 26.96 | 131.51 |
| 1 | 80 | 20.67 | 22.17 / 23.99 | 29 | 14,474 | 26.90 | 131.36 |
| 2 | 96 | 20.44 | 22.02 / 25.22 | 29 | 14,499 | 26.75 | 130.38 |
| 3 | 128 | 19.84 | 21.19 / 22.92 | 29 | 14,489 | 26.79 | 130.15 |
| 4 | 160 | 19.24 | 20.64 / 22.50 | 29 | 14,457 | 26.81 | 129.44 |

From 64 to 160, mean HW fell by 1.70 ms and the call by 1.95 ms. All 145 P1s exceeded budget even for HW alone. P2 remained around 27 ms. These trials measure time, size and status only. Quality comes from live receiver tests. Refresh cadence and actual QP differ across workloads.

## Capture and browser

USB 1080p60 MJPEG 4:2:2, VDEC plus two CPU workers, reused DMA-BUF, H.264 target 3 Mbps, GOP 240. Independent WebRTC to Windows Chrome 159. Each arm ran for about 65 seconds. Compare only the 33 planned refreshes from frame 720 through 3600 in steps of 90. The table follows run order with 64 repeated last. Live content varied naturally. Input is mean P1 JPEG size.

| Arm | SAD | HW mean | Call mean / P95 / peak | Late HW / call | P2 | P1–5 total | Input KiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5A | 64 | 17.20 | 20.08 / 21.29 / 22.57 | 33 / 33 | 14.75 | 76.08 | 270.2 |
| 5B | 80 | 16.91 | 19.61 / 20.30 / 20.38 | 33 / 33 | 14.44 | 75.12 | 270.2 |
| 6A | 96 | 16.59 | 19.42 / 20.59 / 22.90 | 14 / 33 | 14.62 | 75.11 | 270.3 |
| 6B | 128 | 15.93 | 18.83 / 20.99 / 21.29 | 0 / 33 | 14.20 | 74.09 | 270.2 |
| 7A | 160 | 15.48 | 18.28 / 19.83 / 20.76 | 0 / 33 | 14.54 | 73.84 | 270.2 |
| 7B | 64 | 17.25 | 20.23 / 22.54 / 23.04 | 33 / 33 | 14.62 | 75.77 | 270.2 |

| Arm | SAD | HW P95 / peak | Outside HW | Entry / prep / return | Residual | QP16 CPU | QP16 VDEC |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5A | 64 | 17.53 / 17.63 | 2.88 | 0.11 / 0.07 / 0.10 | 2.59 | 17.17 (9) | 17.20 (12) |
| 5B | 80 | 17.20 / 17.27 | 2.70 | 0.15 / 0.07 / 0.10 | 2.39 | 16.75 (9) | 17.09 (8) |
| 6A | 96 | 16.85 / 16.99 | 2.83 | 0.12 / 0.07 / 0.10 | 2.54 | 16.48 (8) | 16.68 (9) |
| 6B | 128 | 16.26 / 16.41 | 2.90 | 0.13 / 0.08 / 0.24 | 2.45 | 15.75 (12) | 16.11 (8) |
| 7A | 160 | 15.98 / 16.00 | 2.80 | 0.12 / 0.08 / 0.14 | 2.46 | 15.30 (8) | 15.72 (10) |
| 7B | 64 | 17.54 / 17.63 | 2.98 | 0.12 / 0.07 / 0.11 | 2.67 | 17.14 (13) | 17.43 (7) |

Entry runs from submission to `avc_k_frame`, prep from there to the command, and return from IRQ to function return. Residual subtracts those three and HW from the full call. It can include queueing, wakeup and output handling. The last two columns restrict P1 to observed QP 16 and show HW means by decode origin with sample counts.

- The two 64 arms differed by 0.05 ms in mean HW and 0.15 ms per call. At 160, the call saved 1.80 and 1.95 ms against those controls. At actual QP 16, both decode origins also showed decreasing HW means as the threshold rose. Each origin has just 7–13 samples per arm and camera content was not replayed.
- At 96 the mean HW met budget but 14/33 individual intervals missed it. At 128 and 160 HW peaked at 16.41 and 16.00 ms. At 160 even the fastest call took 17.51 ms. The mean missed by 1.61 ms and the peak by 4.10 ms. Outside HW, 2.46 of 2.80 ms remains unresolved. A separate trace is needed to measure copying.
- At 160 the forced IDR and P1 averaged 29.73 ms combined, below the 33.33 ms two-frame budget. P1 through P5 averaged 73.84 ms combined. Faster pictures allow catch-up, explaining near-60 fps averages despite P1 spikes.

## Playback and quality

| Arm | SAD | Encoded / decoded / presented fps | Encoded / received Mbps | Delay P50 / P95 ms | Drops | Freezes | CPU |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5A | 64 | 59.56 / 59.53 / 59.46 | 4.19 / 4.31 | 97.83 / 110.78 | 0.74% | 0 | 125.2% |
| 5B | 80 | 59.86 / 59.87 / 59.79 | 4.22 / 4.32 | 98.89 / 109.33 | 0.25% | 0 | 124.9% |
| 6A | 96 | 59.56 / 59.54 / 59.43 | 4.14 / 4.21 | 98.22 / 112.53 | 0.74% | 0 | 125.6% |
| 6B | 128 | 59.64 / 59.66 / 59.63 | 4.10 / 4.20 | 97.45 / 106.20 | 0.61% | 0 | 124.5% |
| 7A | 160 | 59.58 / 59.12 / 59.03 | 4.16 / 4.22 | 96.06 / 101.82 | 0.70% | 1 | 125.0% |
| 7B | 64 | 59.75 / 59.33 / 59.15 | 4.28 / 4.32 | 98.54 / 109.11 | 0.41% | 1 | 125.3% |

Frame rates use device output, Chrome decoded frames and `presentedFrames`. Bitrates use H.264 output and browser receive counters. Delay spans capture dequeue to expected presentation, excluding the source and display scanout. Drops cover capture to encoding. Freezes use browser counters. CPU combines capture and engine, 100% per core.

| Arm | SAD | IDR | P1 | P2 | P30 | Overall SSIM | P1 probe QP | P1 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5A | 64 | 32.52 (11) | 50.49 (11) | 50.60 (11) | 51.87 (33) | 0.99300 | 16.58 | 206.4 |
| 5B | 80 | 32.55 (11) | 49.17 (10) | 51.31 (10) | 51.57 (33) | 0.99265 | 16.91 | 203.3 |
| 6A | 96 | 32.47 (11) | 49.69 (11) | 50.45 (9) | 51.80 (33) | 0.99275 | 16.79 | 204.2 |
| 6B | 128 | 32.50 (11) | 49.79 (11) | 50.72 (11) | 51.67 (33) | 0.99291 | 16.85 | 203.2 |
| 7A | 160 | 32.53 (11) | 49.69 (11) | 51.13 (10) | 51.82 (32) | 0.99271 | 16.70 | 204.8 |
| 7B | 64 | 32.49 (11) | 50.21 (11) | 51.39 (10) | 51.93 (32) | 0.99287 | 16.42 | 208.9 |

Each frame position gives browser luma PSNR in dB with matched sample counts. The reference is a CPU decode of the same JPEG with browser timestamp skew limited to 1 ms. SSIM covers all matched samples. P30 is the 30th predicted frame following the keyframe.

At 160, P1 luma PSNR was 0.80 and 0.52 dB below the two 64 controls. Small samples, rate control and input variation limit perceptual conclusions. Received bitrate was 4.22 Mbps compared with 4.31 and 4.32 Mbps. The roughly 2 ms median delay difference is smaller than the median clock-sync half-trip estimates of 3.20–3.80 ms. A delay improvement remains unconfirmed.

## Stability and next step

- Six camera arms encoded 23,217 frames with 206 forced refreshes including 198 scheduled and eight additional requests. Fixed trials encoded 1,350 frames. All completed with zero encoder errors, retries, new kernel warnings or CMA allocation failures. Camera temperatures peaked at 57 °C and sampled CMA free space dipped to 1.59 MiB, leaving little margin. These were short tests.
- No USB sequence gaps, Chrome packet loss or browser frame drops. Arms 7A and 7B each had one freeze, lasting 374 and 399 ms respectively, with 23 sender `rtp_queue_drops` each and additional refreshes around frames 2909 and 1019 respectively. The counter includes failed queue submissions and skipped frames while waiting for a keyframe. The first four arms had no freezes or sender skips. The repeated 64 arm showed the same symptom, so the cause cannot be assigned to 160.
- Every fixed trial and camera pair restored stock `meson_vdec` and MJPEG 1080p30. Temporary encoder and probes removed. OneKVM 0.2.9 remained unchanged without restart. Publication includes patches, verification scripts, chart and numeric records only. No captured images, streams, module binaries or credentials.
- Next, hold 160 constant and trace completion through buffer return, wakeup, dequeue and output copies. Separately measure sender queue pressure and keyframe wait. Keep this out of production.
