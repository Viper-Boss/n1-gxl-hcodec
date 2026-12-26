# N1 forced IDR QP sweep and adaptive P1 transition

[HCODEC macroblock progress and ME tests](HCODEC-INSIDE.md) · P1 command to IRQ fell by 7.07 ms in the sampled pair and remained above the 60 fps budget.

[中文](HCODEC-QP-SWEEP.zh-CN.md) · [Previous adaptive guard](HCODEC-ADAPTIVE-IDR.md) · [Kernel candidate](hcodec-qp-sweep/p1.patch) · [Reproduction](hcodec-qp-sweep/README.md) · [Numeric results](hcodec-qp-sweep/summary.json)

**QP 40 was the lowest of five settings to complete every forced IDR on the first attempt with the fixed failure input.** Both 36 and 38 needed retries. Compared with 44, 40 preserved more keyframe detail and gave faster camera P1s. We did not test 39. The finding is specific to the tested inputs and settings. P1 still missed the 16.67 ms budget at 60 fps.

![Fixed first-attempt stalls and camera P1 times](hcodec-qp-sweep/qp-sweep.svg)

## Controls

- Phicomm N1, S905D/GXL, ARM64 Linux 6.18.65-ophub. Built against matching headers and Module.symvers, verified MODPOST and architecture. The overlay changes the V4L2 encoder only. Firmware and device tree are unchanged.
- Use the previous standalone engine with JPEG classification and history off to isolate each QP. Set `forced_idr_floor` on non-startup forced refreshes over the experimental cap of 32. Keep startup protection 38, periodic cap 34, P rate control, motion estimation, macroblock and skip settings fixed. All arms allow one same-frame retry at 44 for the confirmed stall signature. Every first timeout counts against protection.
- An encode call longer than 16.67 ms misses the frame budget. A retry requires a matching stall after a 120 ms hardware wait. Recovered failures remain in elapsed time. Startup is reported separately.
- Fixed Q55 synthetic JPEG, 315,597 bytes, predecoded by VDEC and CPU, alternating inputs for 270 frames with a forced IDR every nine frames. The table excludes startup. All 29 refreshes have five following pictures. Times in ms. Late counts exceed the frame budget.

| Run | QP | First failures | IDR mean | IDR late | P1 mean / peak | P1 late | P1–5 sum |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | 36 | 29/29 | 174.08 | 29 | 30.85 / 35.44 | 29 | 141.33 |
| 1 | 38 | 9/29 | 66.38 | 27 | 29.51 / 33.14 | 29 | 139.26 |
| 2 | 40 | 0/29 | 17.01 | 19 | 28.56 / 31.26 | 29 | 137.64 |
| 3 | 42 | 0/29 | 16.26 | 4 | 30.02 / 33.02 | 29 | 141.70 |
| 4 | 44 | 0/29 | 15.70 | 4 | 31.30 / 35.96 | 29 | 142.85 |
| 11 | 40 | 0/29 | 17.35 | 22 | 28.82 / 31.70 | 29 | 138.39 |
| 12 | 40 + P1 | 0/29 | 18.15 | 24 | 28.75 / 30.59 | 29 | 138.19 |
| 13 | 40 | 0/29 | 16.97 | 17 | 28.71 / 31.24 | 29 | 137.74 |

At 36, 15 CPU and 14 VDEC pictures failed on the first try. At 38, five CPU and four VDEC pictures failed. The 44 arm also retried one startup at actual QP 38. In the first sweep, IDR at 40 averaged 17.01 ms with 19 late frames. Both 42 and 44 had four late IDRs. Higher QPs gave faster IDRs at the expense of P1 and the first five predicted pictures combined.

## Camera and browser

Direct 1920×1080 MJPEG 4:2:2 capture at 60 fps, PSCALE 3, two raw CPU workers, no luma correction, reused DMA-BUF. H.264 target 3 Mbps, GOP 240, independent WebRTC to Chrome 159 on Windows. Each arm ran for about 64 seconds with refreshes scheduled every 90 frames from index 720 to 3600. Timings cover these 33 refreshes. Retry denominators also include extra requests. The current scene varied naturally. We did not control the source computer or replay identical camera frames.

| Arm | QP | Retried / forced | IDR mean | P1 mean / peak | P1 late | P1 cmd to IRQ | P2 mean | P1–5 sum |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 7A | 36 | 0/34 | 12.17 | 26.22 / 30.53 | 33 | 23.39 | 14.87 | 82.47 |
| 7B | 38 | 0/34 | 12.02 | 27.42 / 30.77 | 33 | 24.44 | 14.88 | 84.48 |
| 8A | 40 | 0/34 | 11.85 | 28.15 / 31.08 | 33 | 25.08 | 15.35 | 84.98 |
| 8B | 42 | 0/34 | 11.88 | 30.31 / 32.49 | 33 | 27.21 | 14.65 | 86.58 |
| 9A | 44 | 0/34 | 11.74 | 30.34 / 32.87 | 33 | 27.06 | 14.78 | 87.70 |
| 9B | 40 | 0/34 | 11.85 | 27.79 / 32.39 | 33 | 24.85 | 15.32 | 84.91 |
| 10A | 40 + P1 | 0/34 | 11.80 | 26.55 / 29.76 | 33 | 24.92 | 19.58 | 89.50 |
| 10B | 40 | 0/34 | 11.79 | 28.00 / 29.72 | 33 | 24.98 | 14.68 | 84.82 |

Camera arms 9A→9B decreased QP from 44 to 40. IDR luma PSNR rose from 27.70 to 31.25 dB and P1 fell from 30.34 to 27.79 ms. Arm 8A gave similar results at 40. Camera arms 36 and 38 did not reproduce the fixed fault, so camera results alone would understate the risk.

| Arm | QP | Encoded / presented fps | Encoded / received Mbps | Delay P50 / P95 ms | Drops | Freezes | CPU | Min free CMA MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 7A | 36 | 59.47 / 59.44 | 4.30 / 4.38 | 106.46 / 117.79 | 0.86% | 0 | 129.2% | 13.9 |
| 7B | 38 | 59.48 / 59.11 | 4.55 / 4.73 | 104.55 / 118.74 | 0.78% | 0 | 131.0% | 14.0 |
| 8A | 40 | 59.68 / 59.29 | 4.39 / 4.48 | 101.35 / 113.64 | 0.50% | 0 | 130.5% | 14.0 |
| 8B | 42 | 59.58 / 59.15 | 4.40 / 4.44 | 101.77 / 120.44 | 0.69% | 0 | 129.4% | 14.1 |
| 9A | 44 | 59.62 / 59.11 | 4.39 / 4.45 | 98.37 / 118.48 | 0.56% | 0 | 129.8% | 14.1 |
| 9B | 40 | 59.42 / 59.23 | 4.29 / 4.43 | 101.64 / 119.49 | 0.91% | 0 | 129.4% | 14.2 |
| 10A | 40 + P1 | 59.43 / 59.31 | 4.37 / 4.45 | 109.17 / 117.82 | 0.81% | 0 | 130.2% | 14.3 |
| 10B | 40 | 59.43 / 59.16 | 4.42 / 4.49 | 101.81 / 116.83 | 0.87% | 0 | 129.5% | 14.3 |

Presentation rate comes from browser frame counts. Delay spans capture dequeue to expected browser presentation, excluding the source and display scanout. Drops are measured between capture and encoding. USB sequence gaps and browser drops are separate. Combined capture and engine CPU uses 100% per core. The target bitrate is not a hard limit.

| Arm | QP | IDR | P1 | P2 | P30 | Overall SSIM | P1 probe QP | P1 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 7A | 36 | 34.68 (11) | 47.61 (11) | 48.61 (10) | 50.04 (33) | 0.99375 | 18.03 | 200.0 |
| 7B | 38 | 32.83 (11) | 47.92 (10) | 48.13 (9) | 48.83 (33) | 0.99208 | 18.06 | 221.2 |
| 8A | 40 | 31.23 (11) | 47.60 (10) | 49.02 (9) | 49.90 (33) | 0.99154 | 17.97 | 230.1 |
| 8B | 42 | 29.63 (11) | 48.21 (11) | 48.82 (6) | 50.39 (33) | 0.99073 | 17.61 | 242.6 |
| 9A | 44 | 27.70 (11) | 47.55 (11) | 49.24 (6) | 49.89 (33) | 0.98383 | 18.15 | 245.0 |
| 9B | 40 | 31.25 (11) | 46.60 (11) | 47.47 (9) | 49.60 (33) | 0.99175 | 18.79 | 215.7 |
| 10A | 40 + P1 | 31.16 (11) | 38.90 (11) | 46.56 (10) | 49.03 (33) | 0.99040 | 28.48 | 101.9 |
| 10B | 40 | 31.16 (11) | 47.97 (10) | 48.91 (10) | 50.19 (33) | 0.99199 | 17.88 | 228.8 |

Per-position scores are browser luma PSNR in dB with aligned sample counts in parentheses. References are CPU decodes of the same JPEG. P30 means the 30th picture after IDR. Small samples limit quality comparisons.

## First predicted picture

`adaptive_forced_p1` defaults off. It applies only to the first P following a successful non-startup forced IDR. Use the final successful reference QP, including 44 on recovery. Add two thirds of the positive gap between reference and ordinary P QP, rounded up, limited to ten and the configured ceiling. P2 resumes the ordinary estimate. Actual bytes still feed the eight-picture controller and can change future QPs indirectly.

The fixed sequence in runs 11→12→13 was off, on, off. Including run2, all 116 non-startup forced IDRs at 40 succeeded on their first attempt. Run12 retried one startup at 38. The fixed-input P controller was usually close to 40. Only 1/29 P1s changed in the enabled arm, limiting inference from this fixture.

Arm 10A enabled the transition, then 10B disabled it on the same module at QP 40. Values below are off→on. All 34 forced P1s changed. Timing includes all 33 scheduled events.

- P1 mean call time fell from 28.00 to 26.55 ms. Peak moved from 29.72 to 29.76 ms. Command to interrupt barely changed at 24.98→24.92 ms, exceeding the entire frame budget on its own. P1 bytes fell by 55.4% while call time fell by about 5.2%.
- P2 rose from 14.68 to 19.58 ms. Late P2s rose from two to 33. The first five predicted pictures took 84.82→89.50 ms combined, an increase of 4.68 ms. Combined bytes moved from about 290,233 to 293,782.
- P1 luma PSNR lost about 9.07 dB. Browser median delay increased 7.36 ms. Presented rate differed by 0.16 fps and receive bitrate by about 0.04 Mbps. A single pair cannot establish a sustained frame-rate gain.

**Keep the transition opt-in and disabled.** For further testing, consider 40 for the first attempt on high-risk inputs and keep one bounded retry at 44. Ordinary QP 32 comes from the prior experiment. This sweep did not validate the automatic classifier with a new threshold.

## Exclusions and rollback

The first two attempts at 36 detected a UVC resubmission error (-1) on shutdown and rolled back. Runs 5 and 6 lack full frame traces and are retained as excluded. The revised harness timestamps stream-off. It accounts separately for at most one exact message after the stop signal, before camera exit and within 250 ms, requiring clean exit, no invalid pictures or sequence gaps, unchanged device and services. In-stream or unrelated warnings still abort. None of the eight complete arms logged that message or any other warning. They encoded 30,956 frames with 272 forced refreshes, no retries, no terminal encoding errors and no CMA allocation failures. USB sequence gaps totaled three. Chrome reported zero dropped frames and freezes.

Every run restored stock meson_vdec and 1080p30, unloaded the test encoder and cleared probes. OneKVM 0.2.9 remained unchanged and did not restart. The candidate is published for review only.
