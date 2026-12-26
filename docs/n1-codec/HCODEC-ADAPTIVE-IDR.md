# Adaptive protection and one retry for forced IDRs on N1

[Five forced IDR QPs and a P1 transition](HCODEC-QP-SWEEP.md) · QP 40 was the lowest passing setting on the fixed fixture. Includes QP replay and browser quality.

[中文](HCODEC-ADAPTIVE-IDR.zh-CN.md) · [Previous diagnosis](HCODEC-EIO.md) · [Kernel patch](hcodec-adaptive-idr/retry.patch) · [Engine patch](hcodec-adaptive-idr/engine.patch) · [Reproduction](hcodec-adaptive-idr/README.md) · [Results](hcodec-adaptive-idr/summary.json)

**Keep this opt-in.** On the fixed input, QP 32 failed at frame 9. Preemptive protection completed all 29 subsequent forced IDRs on their first attempt. In the first camera pair, all ten timeouts recovered on the same input, costing 153–164 ms each. The final ordinary scene stayed at QP 32 and presented 59.68 fps. That pair never activated protection, leaving its performance on difficult scenes open. P1, the first predicted picture following a forced IDR, still missed the frame budget.

## What changes

1. The standalone engine sets the I-frame control just for a synchronous, non-startup forced refresh and restores its previous value afterwards. The control arm makes the same calls. It requests 32 normally and 44 for an MJPEG of at least 307,200 bytes from either source. Higher QP loses detail. This cutoff was selected against a single 1080p 4:2:2 failure case. JPEG size is a coarse predictor.
2. After a successful requested QP 32 keyframe with at least 120 ms in the wait path, remember the current JPEG size. Select 44 for up to eight following forced refreshes within 0.5% of that size. A larger change clears the window. On expiry, try 32 again subject to the static cutoff. Scheduling can also trigger the window. Wait time only influences future QPs.
3. Kernel parameter `retry_stalled_idr` defaults off. It covers three-plane rate-controlled forced IDRs, including an explicitly forced startup. Require `-EIO`, an expired internal wait, software state 3, hardware state 5 in both snapshots, the same partial count strictly between zero and 1 MiB, first QP below 44 and an allowed maximum of at least 44. P pictures, periodic IDRs, failures at 44 and unrelated errors get no additional attempt.
4. Retain the input, timestamp and P rate-control window. Wait up to 300 ms for the monitor to finish stopping the sole instance. Only after confirmation, rebuild the instance and headers and retry the same frame once. Unconfirmed shutdown or a failed retry follows the error path. The harness also matches snapshot pairs to success logs and stops on unexpected warnings. The dependency that stalls firmware in state 5 remains unknown.

## Fixed failure input

A single 315,597-byte synthetic Q55 JPEG was predecoded through VDEC and raw CPU I420, then fed alternately with a forced refresh every nine frames. The four arms share the v3 engine and corrected kernel binary. Compare arms differing in one bit, e.g. 2→3 adds only preemption. Timing excludes startup.

| Policy and trace | Completed | Post-start forced retries | IDR mean / peak ms | P1 mean / peak ms |
|---|---:|---:|---:|---:|
| 0 Neither · run5 | 9/270 | Disabled, failed at index 9 | — | — |
| 1 Preempt only · run6 | 270/270 | 0 | 15.59 / 19.33 | 31.45 / 36.88 |
| 2 Retry only · run8 | 270/270 | 29/29 | 178.92 / 189.73 | 30.69 / 33.89 |
| 3 Both · run4 | 270/270 | 0/29 | 15.96 / 20.99 | 31.46 / 36.63 |

Run8 also recovered one QP 38 startup failure. Adding preemption saved **162.96 ms** per forced IDR on average versus retry alone and added about 0.77 ms to P1. With both enabled, 6/29 IDRs and 29/29 P1s exceeded 16.67 ms. The final feedback build in run9 completed 270 frames without warnings, averaging 15.87 ms for IDR and 31.25 ms for P1. The fixture always exceeded the cutoff and never exercised feedback. This stress test retained numbers only. No quality score was computed for failed frames.

The pilot traces are retained. Run0 stalled on CPU index 9 at 74,354 bytes. Run1 used a lower cutoff only for CPU and stalled on VDEC index 18 at 74,091 bytes. Run2 failed header validation after immediate reopen. After adding shutdown confirmation, run3 recovered all 29 timeouts. Fixed probe windows occasionally extend into the next picture. Verification accepts only one trailing QP matching the next P1's first probe and independently checks retry sequence IDs.

## Capture card and Chrome 159

N1 S905D, ARM64 Linux 6.18.65-ophub, direct 1080p60 MJPEG 4:2:2. PSCALE 3 plus two raw CPU workers, no luma correction, reused DMA-BUF imports, 3 Mbps target, GOP 240, startup protection 38, periodic cap 34, forced cap 32, P1 experiments off. Each arm ran for about 64 seconds with requests every 90 frames from index 720 to 3600, plus extra requests such as receiver feedback. Each pair ran retry alone first, then added preemption. Content changed naturally between arms.

| Camera arm | Encoded / forced / retried | Presented fps | H.264 / received Mbps | Display P50 / P95 ms | P1 mean / peak ms | Capture-to-encode drops |
|---|---:|---:|---:|---:|---:|---:|
| run7 retry only | 3810 / 35 / 0 | 59.23 | 4.20 / 4.29 | 97.91 / 104.84 | 23.88 / 26.79 | 0.47% |
| run7 add size cutoff | 3803 / 34 / 10 | 57.80 | 3.97 / 4.05 | 99.38 / 112.61 | 26.32 / 32.44 | 2.66% |
| run10 retry only | 3847 / 34 / 0 | 59.82 | 4.09 / 4.16 | 98.60 / 110.28 | 24.12 / 27.78 | 0.21% |
| run10 add cutoff and feedback | 3903 / 34 / 0 | 59.68 | 4.12 / 4.24 | 99.62 / 108.58 | 23.80 / 25.17 | 0.54% |

No terminal encoding errors or CMA allocation failures occurred across the four arms. All 33 scheduled P1s per arm missed budget. Chrome reported 1, 0, 0 and 0 freezes respectively. Short stalls can still occur. Latency estimates span capture dequeue to expected presentation. Median clock-sync half trips were about 3.4–3.7 ms. Source latency and display scanout are excluded. In the final pair, combined capture and engine CPU was 125.5% / 126.2% with one core at 100%, RSS peaked at 49.28 / 49.57 MiB, peak temperature was 54 / 55 °C, and minimum free CMA was about 29.8 MiB in both.

### Quality and false positives

Timestamp-aligned browser images were compared with CPU references from the same JPEG, retaining only luma metrics. The final 66 / 65 samples yielded 45.68 / 45.57 dB pooled PSNR and 0.99666 / 0.99660 SSIM. The 11 IDR samples per arm yielded 39.13 / 39.10 dB and P1 yielded 50.18 / 49.56 dB. Protection never activated in that pair. Small differences cannot be attributed to the algorithm.

In run7 arm two, frames around 277 KB were below the cutoff. All ten stalls recovered with a 32→44 retry. IDR PSNR was 39.23 dB for eight QP 32 samples and 29.50 dB for just three at 44. Scheduled P1s following those QP classes averaged 23.96 / 31.74 ms. The small, unmatched groups suggest a quality and downstream cost without establishing a fixed penalty.

**Offline decision replay** of run7 arm two would learn at 2430 and 3240. It flags 12 refreshes, overlapping eight of ten recorded stalls plus four previous successes. No frames were re-encoded in replay. Actual avoided timeouts are unknown. A repeatable below-cutoff failure fixture is needed to test lower protective QPs.

Each trial restored stock meson_vdec and 1080p30, removed the temporary encoder and cleared probes. OneKVM 0.2.9 remained unchanged and did not restart. These patches are isolated lab candidates.
