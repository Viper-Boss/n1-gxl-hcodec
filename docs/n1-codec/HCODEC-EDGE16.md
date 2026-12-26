# N1 bright top edge and a P-picture QP 50 guard

[H.264 overshoot, playback latency and CMA](HCODEC-RATE.md)

[中文](HCODEC-EDGE16.zh-CN.md) · [Previous sweep](HCODEC-ORDINARY-SWEEP.md) · [Candidate](hcodec-edge16/qp50.patch) · [Verification](hcodec-edge16/README.md) · [Summary](hcodec-edge16/summary.json)

**Neither candidate run showed a bright edge in 7,549 encoded frames combined.** The two controls had 742 bright frames in 12 episodes across 7,568 frames. With extra surface reads off, Chrome presented 59.68 fps for the candidate and 59.77 for the control. QP 50 is a useful guard for this workload. No production setting changed.

![Peak luma during the first failure and timeline of bright frames in all runs](hcodec-edge16/edge.svg)

## Locating the divergence

The first visible episode in the instrumented control started at index 408. The table shows row zero. CRC32 covered all 1920×16 top luma samples. The reference input belongs to the preceding picture. For CRC comparison, reverse each eight-byte group of decoded luma to match the local canvas layout.

| Stage | Row zero peak | Row zero sum |
|---|---:|---:|
| CPU JPEG decode | 30 | 57,600 |
| DMA-BUF read access after ending the write, before submission | 30 | 57,600 |
| HCODEC previous reference | 32 | 61,440 |
| Local deblocked reconstruction | 32 | 60,610 |
| Decode of pre-RTP H.264 | **255** | **154,208** |

- **CPU and synchronization.** All 4,056 CPU inputs in the instrumented pair matched before and after synchronization on CRC, peak and sum. The static top area had a single CPU checksum. The second read precedes the userspace encode call. There is no external DMA bus measurement. Instrumentation can change cache timing.
- **References.** Read reconstruction after completion before swapping, then check the reference before the next P picture. All 7,463 pairs agreed. Local peak never exceeded 37. After normalizing byte order, 728 of 3,772 control pictures differed from decoded H.264 in the top 16 lines. All 12 divergence runs began at QP 51. Of those frames 442 crossed the white-edge threshold and 286 showed other differences, including episodes starting on VDEC inputs. All 3,765 candidate pictures matched.
- **Intra prediction.** Across both controls all 12 bright onsets were CPU-sourced P pictures at QP 51. The first bright cell was always at zero-based column 13, x=208. For row-zero cells of 16 pixels with mean luma above 80, FFmpeg labeled all 299 corresponding onset macroblocks intra and none skip. The edge is reproducible before RTP transmission.
- **Limits of attribution.** At QP 51 the decoded output can diverge from local reference reconstruction and stay different until refresh. There is no direct measurement of the internal intra predictor. These observations cannot uniquely identify a prediction mode, coefficient overflow, firmware instruction or decoder implementation. The QP 50 guard is an experimentally validated workaround.

## One variable per pair

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. Identical [12-frame synthetic desktop](hcodec-tail320/scene.bin.gz), dense text and moving charts in a 1080p60 MJPEG 4:2:2 loop. Real VDEC, HCODEC and Windows Chrome WebRTC. No camera stream was opened. Scheduling, decoder selection and drops can change the encoded sequence.

Both P1 and ordinary ME stayed at 320, PSCALE mode 3, two CPU workers at original luma, DMA-BUF input, vmalloc CAPTURE, eight-frame RTP queue, normal scheduling, target 3 Mbps and GOP 240. Scheduled refresh every 90 encoded pictures from 720 through 3600. Startup and forced IDR protections and retry stayed unchanged. Only the default-off `edge_qp50` switch varied within pairs. It caps rate-controlled three-plane P requests above 50 when the configured minimum allows this. It preserves IDR, ME and the internal rate accumulator. The separate P1 transition was disabled.

Pair one enabled surface reads, control first. Pair two reversed the order with the previous engine and surface reads off. Both retained the synthetic pre-RTP stream copy and existing timing probes. Compare within pairs. Each arm lasted about 64 seconds. An earlier SSH signaling interruption triggered recovery at 34.05 seconds. That partial run was excluded and the complete comparison used independent forwarding.

## Throughput and rate

| Pair / cap | Bright / total | Encoded fps | Chrome fps | P50 / P95 | H.264 / RX |
|---|---|---|---|---|---|
| Trace / 51 | 442 / 3772 | 59.51 | 59.38 | 100.81 / 108.02 | 4.385 / 4.428 |
| Trace / 50 | 0 / 3765 | 59.24 | 59.10 | 102.30 / 109.82 | 4.277 / 4.307 |
| Lean / 50 | 0 / 3784 | 59.73 | 59.68 | 93.04 / 103.97 | 4.284 / 4.298 |
| Lean / 51 | 300 / 3796 | 59.84 | 59.77 | 93.14 / 99.09 | 4.387 / 4.429 |

Encoding and presentation use separate counters. Latency is estimated replay timestamp to expected display in ms, P50 / P95, excluding USB and physical display scanout. Rates are whole-run encoded H.264 / Chrome receive Mbps.

| Pair / cap | HW ms | Call ms | P95 ms | Late / 1324 | QP |
|---|---|---|---|---|---|
| Trace / 51 | 15.679 | 16.328 | 16.763 | 80 | 51.000 |
| Trace / 50 | 15.679 | 16.337 | 16.991 | 105 | 50.000 |
| Lean / 50 | 15.626 | 16.176 | 16.572 | 53 | 49.987 |
| Lean / 51 | 15.658 | 16.220 | 16.657 | 62 | 51.000 |

Indices 720–2075 have 1,324 ordinary P pictures per arm. Hardware time spans command entry to IRQ entry. Full calls include submission, wait, copy and requeue. Deadlines use 1/60 second. With surface reads off the candidate still missed 53 deadlines, lost 0.47% of replay input and raised P95 display latency by 4.87 ms. Encoded rate fell about 2.3% and remained above 3 Mbps.

## Continuous quality

| Pair / cap | PSNR pooled / min | SSIM | Text | Low / 960 | Bright / 960 |
|---|---|---|---|---|---|
| Trace / 51 | 24.90 / 18.33 | 0.9455 | 77.46% | 37 | 40 |
| Trace / 50 | 25.81 / 25.29 | 0.9495 | 77.78% | 0 | 0 |
| Lean / 50 | 25.89 / 25.42 | 0.9501 | 78.05% | 0 | 0 |
| Lean / 51 | 24.53 / 16.47 | 0.9446 | 77.48% | 41 | 67 |

Each run includes 16 refresh cycles with P1 through P60 sampled consecutively, 960 frames. Chrome WebCodecs gave identical measured values with both acceleration preferences. PSNR pools squared error over 130,560 sampled luma values per frame. Low means below 20 dB. SSIM uses the same grid with FFmpeg 7.1 CPU optimizations disabled. Text contrast uses 6,302 signed gradients on static text as a sharpness proxy. Across 127 live playback samples the largest PSNR difference from offline replay was below 0.063 dB. Full-run bright counts separately use peak row-zero luma above 200, specific to this dark margin.

## Recovery and limits

15,117 frames encoded across four complete arms. Zero encoding errors, retries, kernel warnings, CMA allocation failures, RTP queue drops, browser packet loss or freezes. Peak temperature 54 °C. Sampled free CMA fell to 60 KiB in the reversed control and about 10 MiB in the candidate. Short runs cannot establish long-term headroom or cover other scenes. Stock meson_vdec restored, candidate unloaded, probes cleared and temporary N1 directories removed. Capture stayed MJPEG 1080p30. OneKVM 0.2.9 healthy, unchanged start time and zero restarts. No changes to services, kernel or DTB.
