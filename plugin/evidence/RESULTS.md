# 1080p device comparisons and diagnostics

[中文](RESULTS.zh-CN.md) · [Console guide](../README.md) · [Measurements](measurements.json) · [Verifier](verify.py) · [Chart scorer](score.py)

**Recommendation.** Start with enhanced hardware 30 for a desktop. Enhanced hybrid 60 achieved 59.65 presented fps, 2.77 Mbps mean video payload and 94.52% text edge retention in this short run. Thirteen P frames exceeded 16.67 ms, all ordinary P frames. An every-frame deadline and sustained live HDMI operation remain unverified.

## Coverage

- One Phicomm N1, ARM64, Linux `6.18.65-ophub`, tested 2026-12-27. An isolated HTTP fixture on the N1 looped the same 12 complex synthetic 1920 × 1080 MJPEG 4:2:2 pictures on a monotonic clock. It emulated OneKVM metadata and a local session while exercising multipart parsing, first-frame checks and the controller's input path.
- Physical VDEC or CPU decode, HCODEC encode, RTP and LAN WebRTC to a separate Windows Chrome were active. Signaling used a temporary loopback forward. Media used the LAN. The fixture ran with a restricted user and a test broker socket. The actual service handshake, authorization refusals and idle state were checked separately. This did not exercise the real capture card, a production sign-in or native OneKVM streaming.
- The five profile runs used [the 034fd40 engine and controller](https://github.com/Viper-Boss/n1-gxl-hcodec/tree/034fd40d155abf16343296a0a1810ce3c74e81df/plugin). [The deployed revision](https://github.com/Viper-Boss/n1-gxl-hcodec/tree/01e692e77660f2d8db660da3d619788d09265e63/plugin) updated the UI, a sampling-format error message and the upgrader, reusing the three tested binary artifacts. All requested 3,000 kbps. The standard and enhanced profiles change several parameters together. A profile comparison does not identify one causal setting.
- Each test was one bounded run on an idle system. After each run the harness checked stock decoder restoration, encoder absence, 1080p30 MJPEG UVC settings, OneKVM 0.2.9 health and unchanged container identity. All eight runs reported zero encoding errors, CMA allocation failures, hardware check warnings, RTP queue drops and send timeouts.

## Encoder and drops

cpu30 is the standard software route, vdec30 standard hardware, mixed60 standard hybrid. plus30 and plus60 are the enhanced routes. The P budget is 33.33 ms at 30 and 16.67 ms at 60. P1 covers the first P after each actual IDR. Percentiles are whole-run histogram upper bounds in ms with 0.01 ms bins.

| Profile | Encode s | Frames | Encoded fps | Mean / peak Mbps | Late P / P | Late P1 / P1 | P95 / P99 | Max P / P1 | Pipeline drops |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cpu30 | 23.365 | 697 | 29.831 | 5.314 / 7.743 | 9 / 673 | 9 / 24 | 20.12 / 33.40 | 38.110 / 38.110 | 1 |
| vdec30 | 30.342 | 908 | 29.926 | 5.258 / 8.867 | 22 / 877 | 22 / 31 | 20.77 / 34.41 | 37.197 / 37.197 | 0 |
| **plus30** | 33.809 | 1,012 | 29.933 | 2.766 / 5.032 | 0 / 1,003 | 0 / 9 | 15.56 / 15.93 | 16.978 / 15.626 | 0 |
| mixed60 | 30.146 | 1,068 | 35.428 | 6.107 / 10.462 | 1,050 / 1,050 | 18 / 18 | 31.94 / 33.78 | 38.301 / 38.301 | 734 |
| **plus60** | 44.825 | 2,677 | 59.721 | 2.771 / 4.182 | 13 / 2,664 | 0 / 13 | 16.07 / 16.39 | 18.897 / 16.577 | 9 |

- 99.51% of the 2,664 enhanced hybrid P frames met the deadline. The slowest was an ordinary VDEC-origin P. Submit took 0.141 ms, waiting for output 18.700 ms, OUTPUT dequeue 0.010 ms and final copy/return 0.044 ms. Independent rounding leaves 0.002 ms against the full-frame measurement.
- Input QBUF (0.121 ms) is part of submission. Poll (18.621 ms) and CAPTURE DQBUF (0.074 ms) are inside the wait. Counting them again would inflate the total. M2M scheduling, workqueue delay, hardware execution, interrupts and wake-up can all contribute to the poll interval. No per-frame kernel probes ran in the shipping path, so the split between those causes remains unresolved.
- The nine enhanced hybrid drops comprised one overwritten input, seven older decode completions and one replacement waiting for the encoder. The standard hybrid's 734 comprised four dispatch drops, 34 at decode, four late older frames and 692 replacements awaiting encoding. The browser maintains a separate drop counter.
- Peak means the largest valid 900–1,500 ms window. The mean includes the final partial window. Maximum IDR times were 28.593 / 34.795 ms for enhanced 30 / 60. Keyframes can exceed both the mean bandwidth target and the nominal frame interval.

## Browser and delay

| Profile | Steady s | Received / decoded / presented fps | Video received Mbps | Decode / jitter buffer / median RTT ms | Complete JPEG to H.264 mean / P95 ms |
| --- | ---: | --- | ---: | --- | --- |
| cpu30 | 15.56 | 29.894 / 29.894 / 29.701 | 5.134 | 0.408 / 39.319 / 4 | 47.16 / 55.8 |
| vdec30 | 21.59 | 30.010 / 29.963 / 29.639 | 5.315 | 0.382 / 49.704 / 5 | 50.67 / 58.4 |
| **plus30** | 26.18 | 29.985 / 29.985 / 29.947 | 2.753 | 0.392 / 19.999 / 5 | 49.15 / 52.2 |
| mixed60 | 22.33 | 35.291 / 35.336 / 35.291 | 6.191 | 0.370 / 24.127 / 5 | 95.48 / 108.4 |
| **plus60** | 34.91 | 59.762 / 59.733 / 59.647 | 2.788 | 0.343 / 16.497 / 5 | 49.24 / 56.6 |

Rates use foreground WebRTC counter deltas and the change in `presentedFrames` from `requestVideoFrameCallback`. Sample endpoints can straddle a frame. Received video excludes some wire overhead. Browser dropped frames, lost packets and freezes were all zero over these windows. Enhanced hybrid also exercised detach and reconnect. The dashboard export spans 38.123 seconds of valid samples around reconnect, showing 59.675 fps over that different interval.

Engine ingress starts after receipt of the complete JPEG and ends when H.264 becomes available. It includes queueing, decoding and encoding. Capture, earlier JPEG transfer, network and display lie outside. Jitter buffer time is the change in cumulative residence divided by emitted frames. RTT is round trip. These metrics overlap or cover different frames. Adding them cannot yield glass-to-glass latency. Observed enhanced hybrid RTP queue pressure peaked at 2/8 frames, with a maximum frame write of 56.031 ms below the 120 ms deadline.

## Quality and resources

| Profile | Host / process CPU % | Process PSS / host used MiB | Min free CMA MiB | Max °C | Luma PSNR dB / SSIM | Luma / Canvas text edge % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cpu30 | 39.58 / 101.86 | 17.28 / 1,009.74 | 20.46 | 52 | 38.21 / 0.972 | 89.38 / 97.01 |
| vdec30 | 27.76 / 27.65 | 17.86 / 1,010.82 | 12.24 | 50 | 26.17 / 0.948 | 44.74 / 48.22 |
| **plus30** | 25.24 / 21.65 | 17.00 / 1,007.54 | 16.62 | 50 | 37.80 / 0.991 | 97.10 / 96.55 |
| mixed60 | 51.03 / 116.64 | 18.69 / 1,024.63 | 7.43 | 54 | 20.29 / 0.771 | 20.01 / 25.16 |
| **plus60** | 46.78 / 117.43 | 18.54 / 1,015.34 | 7.67 | 55 | 33.91 / 0.984 | 94.52 / 93.37 |

CPU and memory are means over steady samples. Host CPU uses all cores as 100%, engine CPU uses one core as 100%. Enhanced hybrid averaged 25.64 fps and 32.52 ms per hardware decode, plus 34.35 fps and 29.13 ms per decode across two parallel CPU workers. They processed different JPEGs. Free CMA and temperature extremes use the controller's full-run observations. Sampling can miss shorter spikes and global CMA depends on other workloads.

- After timing, each run sampled 16 sparse Y planes from browser VideoFrames and six Canvas views of the synthetic scene. Repeated source pictures are possible. The negotiated Y format reported full range and SMPTE 170M matrix. The visible area was 1920 × 1080 with possible padding in the coded surface.
- Each 32-pixel grid step takes the upper left 8 × 8 block, 2,040 blocks and 130,560 values. Pick the nearest of 12 references by squared error, then average per-sample PSNR and block SSIM. For the text proxy sum the luma steps along the reference directions at 6,302 text edges and divide by absolute reference contrast 531,619. This measures edge contrast. It has no OCR or full-screen losslessness interpretation.
- In the top 16 rows, count Canvas pixels above 246 where reference luma was below 160. No sample triggered this gross bright-band check. Sparse samples cannot exclude intermittent artifacts. The low standard hybrid scores are specific to this input and rate-control combination.

## Completion-driven admission and three shared slots

The [earlier readiness study](https://github.com/Viper-Boss/n1-gxl-hcodec/blob/41208690d222904bbfb2d7ffb6386f3b8487f072/docs/n1-codec/HCODEC-HANDBACK.md) informs the high-priority workqueue, unpinned nice −5 encoder with a 1 ms slice, nice +3 software workers and adaptive refresh budget. The shipping path omits system-wide observers, kernel probes and research knobs.

| Variant | Overwrite / dispatch / decode / ready drops | Held / resumed | Late P / P | Late P1 / P1 | Max P ms | Encode / display fps | Min CMA MiB |
| --- | --- | --- | --- | --- | ---: | --- | ---: |
| early | 0 / 7 / 0 / 5 | 0 / 0 | 17 / 2,663 | 0 / 12 | 19.795 | 59.639 / 59.796 | 6.75 |
| wait | 1 / 0 / 4 / 6 | 11 / 10 | 13 / 2,683 | 0 / 13 | 22.038 | 59.667 / 59.658 | 6.84 |
| reserve | 0 / 0 / 0 / 7 | 13 / 13 | 19 / 2,651 | 0 / 12 | 19.918 | 59.751 / 59.700 | 6.92 |
| plus60 | 1 / 0 / 0 / 8 | 10 / 10 | 13 / 2,664 | 0 / 13 | 18.897 | 59.721 / 59.647 | 7.67 |

1. **early → wait** kept instrumentation constant and changed admission from immediate consumption to waiting for a completion while workers were busy. Dispatch drops fell from seven to zero, with four decode-stage drops. An idle worker could still lack an available plane slot.
2. **wait → reserve** made shared-slot availability visible to dispatch and reserved a real slot before sending a job. Cancellation or completion returns the slot. Dispatch and decode drops were both zero. More P frames exceeded budget than in wait.
3. **plus60** combined the changes and added ingress, out-of-order and replacement counters. All ten holds resumed, longest 4.284 ms. A single latest frame bounds accumulation. Resuming admission cannot guarantee eventual presentation.

These were sequential changes and a combined run without randomization or repeated-trial confidence intervals. The early and final late fractions were 0.64% and 0.49%. Background load and instrumentation still matter. A useful next measurement would align kernel job entry, command, interrupt, runnable and on-CPU times per frame. Reducing the roughly 0.01 ms OUTPUT dequeue alone would have little effect on the slowest sample.

## Verification

```sh
python3 -IB plugin/evidence/verify.py
```

Uses only the standard library. It checks drop components, counts, budgets, handback flags and interval relationships, and computes the table from deltas, squared errors and contrast sums. H.264 byte counts are reconstructed from the original mean and elapsed ms for consistency checking. Window triples are minimum, mean and maximum. Published measurements exclude capture pixels, host addresses, sessions and raw logs.

[The scorer](score.py) also needs NumPy, Pillow, the pinned [synthetic chart](https://github.com/Viper-Boss/n1-gxl-hcodec/blob/41208690d222904bbfb2d7ffb6386f3b8487f072/docs/n1-codec/hcodec-tail320/scene.bin.gz) and [edge mask](https://github.com/Viper-Boss/n1-gxl-hcodec/blob/41208690d222904bbfb2d7ffb6386f3b8487f072/docs/n1-codec/hcodec-allp320/text-edges.json), and local synthetic samples `tiles0.bin` through `tiles15.bin` plus `chart-0.png` through `chart-5.png`. The JSON omits input pixels. Rechecking aggregation offline does not repeat the device or browser test.
