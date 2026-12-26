# N1 live capture · 1080p60 hybrid decoding and browser playback

[First P frame QP experiment](HCODEC-P1.md) · Keep disabled. P1 output shrank 65.7%, P2 missed all 62 deadlines and median browser latency rose 26.80 ms.

[中文](VDEC-PSCALE-LIVE.zh-CN.md) · [Synthetic 0 → 3 → 0](VDEC-PSCALE-ABA.md) · [Summary](vdec-pscale-live/summary.json) · [Frame records](vdec-pscale-live/live.jsonl.gz) · 2026-12-26

**Mode 3 with unfiltered CPU output gained 10.09 dB in sampled browser luma PSNR and presented 59.43 fps.** The average encode call saved 0.39 ms. Browser receive bitrate rose by 19.3% and median latency increased by 6.58 ms. Mode 3 merits further testing for text detail. Keep the existing default for latency-sensitive use. Neither arm sustained the 60 fps deadline on every frame.

![Mean encode time for periodic IDRs and the first and later predicted frames](vdec-pscale-live/gop.svg)

## What changed

One Phicomm N1 (S905D/GXL, ARM64, Linux `6.18.65-ophub`) and one USB capture card ran A then B once each. The source computer continued showing its current content without intervention or scripted playback. A paired `mjpeg_pscale_filter=0` with adaptive CPU luma correction `edge4`. B paired [PSCALE mode 3](vdec-pscale-sharp-luma.patch) with `N1_MATCH_VDEC_Y=0`, preserving the CPU decoder's original luma. Both settings changed together. Content, starting temperature and achieved bitrate also differed. The differences cannot be attributed to either switch in isolation.

The direct capture process passed 4:2:2 MJPEG frames to VDEC and two libyuv workers processing distinct source frames in parallel. I420 DMA-BUFs fed a single HCODEC encoder, then LAN WebRTC streamed H.264 to headless Chrome 159 on Windows. Both arms used 1920×1080 at 60 fps, full-range BT.601 handling, reusable DMA imports, no reserved slot and unchanged slot recycling. The requested rate was 3 Mbps. Keyframes were 60 encoded frames apart. The standalone harness bypassed both the 3390 console and OneKVM.

## Browser results

| Metric | A · mode 0 + edge4 | B · mode 3 + raw CPU |
| --- | ---: | ---: |
| Browser measurement window, s | 56.836 | 56.843 |
| Received / decoded / presented, fps | 59.66 / 59.65 / 59.65 | 59.69 / 59.69 / 59.43 |
| Presented frame counter delta | 3,390 | 3,378 |
| Inbound bitrate, Mbps | 3.369 | 4.021 |
| Capture dequeue to expected display, median / p95, ms | 93.24 / 98.05 | 99.82 / 110.56 |
| Browser receipt to expected display, median, ms | 44.55 | 49.45 |
| Mean jitter buffer / decoder time, ms | 24.89 / 0.297 | 30.31 / 0.296 |
| Browser drops / lost packets / freezes | 0 / 0 / 0 | 0 / 0 / 0 |
| Sampled Y PSNR, dB / SSIM | 30.63 / 0.97381 | 40.72 / 0.99231 |
| Luma MAE / MAE at strong edges | 1.601 / 34.96 | 0.535 / 3.59 |
| Horizontal gradient sum relative to reference at strong edges | 36.34% | 96.35% |

Receive and decode rates use WebRTC counter differences. Presentation uses the change in `requestVideoFrameCallback`'s `presentedFrames` over the same first-to-last usable stats window. This measures compositor submissions. It cannot confirm unique picture content or physical refresh. A smaller presentation delta can coexist with zero reported drops. The `bytesReceived` rate excludes some wire overhead and diagnostic traffic.

Each arm yielded 58 latency samples matching UVC dequeue to `expectedDisplayTime` by RTP timestamp. The clock offset used the fastest of five requests per sync over SSH-forwarded loopback signaling. Median half round trips were 3.2 / 3.7 ms. HDMI acquisition before dequeue, keyboard input and physical scanout are outside this measurement. Local pipeline time fell slightly while receiver delay increased, consistent with the larger jitter buffer. Clock alignment, scheduling and scene variation matter for small differences. Percentiles cannot be added across stages.

We sampled 20 pictures per arm with at most 1 ms of browser media timestamp skew. The N1 matched each RTP timestamp to a JPEG in its 48-frame in-memory history and decoded the same JPEG with unfiltered libyuv as reference. The browser sampled 2,040 blocks of 8×8 luma values on a 32-pixel grid, giving 130,560 samples per picture. PSNR uses pooled MSE and peak 255. SSIM averages the blocks. Where the absolute horizontal reference difference reached 32, we measured error at the right pixel and the ratio of summed absolute gradients. B preserved more edge contrast. The reference favors fidelity to raw software decode. The metrics do not establish HDMI ground truth, chroma fidelity, legibility of individual glyphs or general subjective quality.

## N1 load and throughput

| Metric | A | B |
| --- | ---: | ---: |
| Capture seconds / frames / fps | 63.49 / 3,809 / 59.982 | 65.55 / 3,932 / 59.972 |
| UVC sequence gaps / invalid frames | 1 / 0 | 0 / 0 |
| Mean JPEG bytes / input Mbps | 228,601 / 109.72 | 236,006 / 113.26 |
| VDEC / CPU decoded frames | 1,901 / 1,903 | 1,958 / 1,969 |
| Frames per CPU worker | 952 + 951 | 985 + 984 |
| Mean VDEC / CPU wall time per frame, ms | 26.81 / 32.66 | 27.23 / 31.99 |
| Luma filter thread CPU time per software frame, ms | 3.25 | 0 |
| Mean UVC dequeue to pre-WebRTC enqueue, ms | 47.25 | 46.67 |
| Encoded frames / fps / Mbps | 3,785 / 59.62 / 3.396 | 3,914 / 59.71 / 4.059 |
| Scheduler + ready drops / share of captured frames | 5 + 19 / 0.630% | 5 + 13 / 0.458% |
| HCODEC mean / p95 / p99, ms | 13.85 / 15.21 / 28.91 | 13.47 / 15.08 / 30.10 |
| Calls exceeding 1/60 s | 90 / 3,785 | 90 / 3,914 |
| Capture plus engine CPU / system CPU | 119.81% / 39.74% | 119.38% / 36.81% |
| Combined mean / peak RSS, MiB | 42.45 / 47.23 | 43.67 / 50.20 |
| Minimum available RAM / free CMA, MiB | 824.72 / 38.81 | 819.01 / 25.38 |
| Initial / peak temperature, °C | 44 / 50 | 47 / 52 |

Encoded throughput uses all encoded frames and the first-to-last UVC interval, including connection setup. Drop percentages exclude UVC sequence gaps. Neither arm recorded decoder drops, encode errors or RTP queue drops. Overlapping decode and encode work means single-frame latency does not determine aggregate throughput. Process CPU uses 100% per core, system CPU uses 100% for the entire N1. Samples are about three seconds apart. RSS includes diagnostic buffers and its mean excludes the startup sample. Removing correction eliminated that step but process CPU fell by only 0.43 percentage points. System memory minima depend on background work and allocation timing. They do not establish a leak.

## Where the 16.67 ms budget went

We verified keyframes every 60 encoded frames. The table excludes each initial IDR and its first P. P1 is the first predicted frame following a periodic IDR. Other P frames include the final partial GOP. Times, requested QP and bytes are means. The last column counts complete calls over budget.

| Group | Requested QP | Output bytes | Command to IRQ, ms | Encode call, ms | Late / total |
| --- | ---: | ---: | ---: | ---: | ---: |
| A periodic IDR | 45.63 | 24,022 | 10.14 | 10.87 | 0 / 63 |
| A P1 | 23.79 | 87,970 | 27.56 | 29.03 | 63 / 63 |
| A other P | 24.90 | 5,416 | 13.13 | 13.63 | 26 / 3,657 |
| B periodic IDR | 48.40 | 27,107 | 10.21 | 11.11 | 0 / 65 |
| **B P1** | **20.78** | **153,566** | **28.77** | **30.95** | **65 / 65** |
| B other P | 21.89 | 5,659 | 12.66 | 13.20 | 24 / 3,782 |
| B JPEG ≥270,000 bytes, P1 | 20.70 | 232,300 | 31.45 | 34.45 | 10 / 10 |
| B JPEG ≥270,000 bytes, other P | 23.21 | 5,880 | 13.05 | 13.60 | 4 / 552 |

1. **Most misses followed a keyframe.** B had 90 late calls including one startup IDR, 65 P1s and 24 other P frames. P1 accounted for 65 of 70 P frames whose command-to-IRQ interval alone exceeded budget. All 43 VDEC and 22 CPU P1s missed the deadline.
2. **The main wait was inside command execution.** For B P1, QBUF start to core entry, entry to command, command to IRQ, IRQ to core return and remaining call time averaged 0.104, 0.063, 28.774, 0.102 and 1.907 ms. Application submit averaged 0.220 ms and overlaps those stages. Of 24 other late P frames, five exceeded budget inside command to IRQ. The other 19 averaged 13.83 ms there and 18.19 ms overall. Wakeup, dequeue and copying need further study. The probes cannot separate firmware motion estimation, residual coding, memory contention or interrupt latency.
3. **Large JPEGs amplified the P1 spike.** None of B's other P frames in the large bin exceeded budget within command to IRQ alone. A had no P frames in that bin. There is no matched A/B there. JPEG size approximates spatial detail and does not measure motion. In the [earlier Q55 dense-texture test](VDEC-PSCALE-ABA.md), mode 3 alternating inputs averaged 22.579 ms overall and 20.998 ms from command to IRQ. Periodic spikes cannot explain every sustained overload.
4. **Rate control is the next hypothesis.** The [planar controller](n1-gxl-h264-planar-input-experimental.patch) estimates IDR and P QP separately and accumulates feedback over eight P frames. A coarse periodic IDR followed immediately by a much finer P request may require restoring detail lost in the reference. P1 accounted for 30.01% of B's encoded bytes and 20.57% of A's. Its contribution rose from 0.698 to 1.218 Mbps, about 78% of the encoded bitrate increase. QP here is a driver argument. Actual firmware macroblock quantization was unobserved. Causality requires a controlled replay.

For the next comparison, hold mode 3, raw CPU, GOP 60 and target rate fixed. Change only the first P QP transition after periodic IDRs and retain startup protection. Replay identical fine text and movement. Track P1 bytes, command-to-IRQ p99, edge error over subsequent frames and browser latency to catch a displaced spike. Rate control was unchanged in this run.

## Restoration and reproduction

The harness used an exclusive lease, idle checks, module hashes, temperature and memory guards, a time-limited service and exit cleanup. At 133.799 s it confirmed stock meson_vdec, temporary HCODEC unloaded, 1080p30 MJPEG restored and unchanged OneKVM 0.2.9 container identity, start time, restart count and health. No new kernel warnings appeared. OneKVM, 3390, the kernel and DTB were unchanged. Temporary files and signaling were removed. Captured images were used only for playback and in-memory comparison. No footage was saved or published.

[Reproduction, schema and lab sources](vdec-pscale-live/README.md) · [Analysis](vdec-pscale-live/metrics.py) · [Architecture and historical data](ARCHITECTURE.md)
