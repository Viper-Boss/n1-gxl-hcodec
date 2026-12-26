# N1 · Extending ME 320 from P1 to ordinary P pictures

[Five ordinary P thresholds and the bright top edge](HCODEC-ORDINARY-SWEEP.md) · P1 fixed at 320, continuous P1 through P60 quality and Chrome playback.

[中文](HCODEC-ALLP320.zh-CN.md) · [Prior heavy replay](HCODEC-TAIL320.md) · [Kernel patch](hcodec-allp320/allp320.patch) · [Verification](hcodec-allp320/README.md) · [Summary](hcodec-allp320/summary.json)

**The hardware interval met the 60 fps budget, but full calls still had outliers.** Across two on-device comparisons in opposite orders, the slowest hardware span among 7,613 ordinary P pictures with the candidate was 16.217 ms. Of those calls, 307 exceeded 1/60 s. Chrome presented 59.68 and 59.75 fps. Received bitrate rose to about 4.45 Mbps and some quality samples deteriorated. The candidate defaults off.

![Hardware, full calls and Chrome on the same replay](hcodec-allp320/allp.svg)

## Variable and measurements

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. A and B indicate run order within each pair. P1 sets the ME step-2 threshold to 320 on the first predicted picture following a keyframe. All P extends that threshold to ordinary P pictures, meaning P2 onward on three-plane YUV420. Both arms use the same module. Only extend_me320 changes. The controller verifies parameter readback and counts driver writes. Other P1 options retain their original scope.

- Same [12 synthetic JPEGs](hcodec-tail320/scene.bin.gz) as before, 1920×1080, 4:2:2, 60 fps, dense text and a moving chart. Each arm starts on the same frame and loops from RAM for about 65 s. Checks cover SHA-256, total input bytes and individual sizes. Real VDEC, HCODEC and Windows Chrome WebRTC were used. No capture stream was opened. Dropped frames can change the sequence reaching the encoder.
- Mode 3 and two CPU decoders, uncorrected luma, DMA-BUF input, vmalloc CAPTURE, eight-frame RTP queue, 1150-byte payload limit, normal workqueue and original dequeue order. The userspace encoder runs at nice 0 on any of the four CPUs. All three prior tail experiments are off. The engine binary is unchanged.
- Target 3 Mbps, GOP 240, startup guard 38, periodic cap 34, forced guard 40, one retry at 44 only for the known stall. P1 QP transition disabled. Scheduled refreshes every 90 encoded frames from 720 through 3600. Higher throughput increases the refresh rate per second.
- The common window spans encoded indices 720–2075 with 1,324 ordinary P pictures per arm. Hardware spans command function entry to encoder IRQ entry. The full call covers preparation, submission, packet copy and requeue. Times in ms. Compare unrounded values to 1/60 s. Quantiles use nearest rank. Full-session figures include startup.

## Ordinary P timing

| Arm | HW mean / P95 / peak | Call mean / P95 / P99 / peak | On time | Mean QP | At QP 51 | KiB/frame |
|---|---:|---:|---:|---:|---:|---:|
| 1A P1 | 26.75 / 29.53 / 31.59 | 27.27 / 30.06 / 30.95 / 34.35 | 0/1324 | 50.21 | 1139 | 7.03 |
| 1B All P | 15.67 / 15.93 / 16.16 | 16.23 / 16.66 / 19.08 / 20.28 | 1260/1324 | 51.00 | 1324 | 8.01 |
| 2A All P | 15.65 / 15.93 / 16.20 | 16.21 / 16.71 / 18.86 / 20.81 | 1254/1324 | 51.00 | 1321 | 7.88 |
| 2B P1 | 26.56 / 29.26 / 31.50 | 27.07 / 29.81 / 30.89 / 32.77 | 0/1324 | 49.63 | 1052 | 6.90 |

Across both orders, mean hardware time fell 41.2% from 26.653 to 15.660 and mean full call fell 40.3% from 27.167 to 16.216. Full-call P95 of 16.676 narrowly exceeded the deadline. The candidate hit 2,514/2,648 deadlines against 0/2,648. Of the 134 late calls, the largest measured cost outside hardware was the residual outside the core in 105, IRQ to return in 20 and entry delay in nine. These traces cannot isolate dequeue from scheduling inside the ordinary P residual.

The first two columns below give count, mean hardware time and mean full call by whether the decoder changed between consecutive frames. P1 is reported separately.

| Arm | Same decoder | Switched decoder | P1 mean / peak | Mean P1–5 total |
|---|---:|---:|---:|---:|
| 1A P1 | 778 / 25.64 / 26.15 | 546 / 28.33 / 28.86 | 15.75 / 16.10 | 132.63 |
| 1B All P | 106 / 15.42 / 16.02 | 1218 / 15.70 / 16.24 | 16.08 / 16.66 | 81.51 |
| 2A All P | 135 / 15.40 / 15.92 | 1189 / 15.67 / 16.24 | 16.40 / 18.48 | 81.95 |
| 2B P1 | 796 / 25.40 / 25.90 | 528 / 28.29 / 28.83 | 15.83 / 16.45 | 132.89 |

At QP 51, group by current and prior JPEG indices and both decoder paths. The two scopes shared 47 groups. Weight each group by its smaller sample count, total weight 854. Mean hardware time fell from 28.02 to 15.65 and full call from 28.54 to 16.20. This reduces input and path imbalance without guaranteeing identical reference history.

## Browser and bandwidth

| Arm | Encoded / decoded / presented fps | Sent / received Mbps | Delay P50 / P95 | Drops | CPU | Min free CMA MiB |
|---|---:|---:|---:|---:|---:|---:|
| 1A P1 | 37.58 / 37.09 / 37.04 | 2.51 / 2.43 | 156.82 / 222.76 | 37.38% | 116.9% | 10.19 |
| 1B All P | 59.76 / 59.71 / 59.68 | 4.38 / 4.48 | 94.45 / 105.92 | 0.43% | 125.1% | 10.23 |
| 2A All P | 59.83 / 59.80 / 59.75 | 4.37 / 4.42 | 97.41 / 107.04 | 0.31% | 125.9% | 10.32 |
| 2B P1 | 37.81 / 37.40 / 37.37 | 2.50 / 2.43 | 134.21 / 164.07 | 37.00% | 118.4% | 10.22 |

Chrome presentation uses presentedFrames. Delay starts before pipe input and ends at expected presentation, excluding USB, the signal source and scanout. Median clock-alignment half trip was about 3.2–3.7 ms. The two control sessions averaged 50.25 and 24.70 ms in the browser jitter buffer versus 15.95 and 17.21 for the candidate. Encoding alone cannot explain the entire change. CPU combines replay and engine with 100% per core.

Combined drops fell from 37.19% to 0.37%. More frames reached the sender, ordinary P mean size grew from 7,133 to 8,135 bytes and forced refreshes rose from 42 to 68. The candidate produced about 4.38 Mbps with the same 3 Mbps target. With 2,645/2,648 ordinary P pictures at QP 51 in the common window there is little room to raise QP to contain bitrate.

## Quality and text sharpness

| Arm | Samples | PSNR pooled / median | SSIM | Text contrast retained | Gradient MAE | Flat or reversed | P30 PSNR / text % |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1A P1 | 31 | 26.39 / 25.76 | 0.95293 | 79.30% | 26.95 | 8.56% | 25.83 / 77.68 |
| 1B All P | 32 | 24.44 / 25.63 | 0.94944 | 78.67% | 27.67 | 9.01% | 22.96 / 77.15 |
| 2A All P | 32 | 24.71 / 25.68 | 0.94926 | 78.95% | 27.54 | 8.85% | 23.36 / 77.43 |
| 2B P1 | 32 | 26.43 / 25.69 | 0.95288 | 79.91% | 26.49 | 8.47% | 26.04 / 79.02 |

Chrome luma tiles were matched to CPU decode of the same JPEG with at most 1 ms timestamp skew. Each sample covers the same 6,302 horizontal gradients of at least 32 luma levels in the two outer text columns away from the moving chart. Sum received gradients projected on the reference direction and divide by the total absolute reference gradient to estimate retained edge contrast. We also report mean absolute gradient error and the fraction of flat or reversed edges. This measures an aspect of text sharpness. OCR accuracy was not tested.

Across 63 control and 64 candidate samples, pooled PSNR fell from 26.41 to 24.58 dB, SSIM from 0.95291 to 0.94935 and retained text contrast from 79.61% to 78.81%. Per-picture median PSNR only fell from 25.70 to 25.64 dB. Five candidate samples scored below 20 dB with a minimum of 16.52 dB. All five were P30 and both decoder paths were represented. P30 was sampled 16 times per arm, more often than IDR, P1 or P2 individually. This does not establish a P30-specific failure. Next, hold decoder path and chart phase fixed while varying ordinary P thresholds and inspecting the low scores and bandwidth.

## Whole sessions and restoration

| Arm | Input | Encoded | Overrides | Ordinary P | HW mean / peak | Call mean / peak | On time | Ready drops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1A P1 | 3908 | 2447 | 0 | 2399 | 26.17 / 31.59 | 26.68 / 34.35 | 0/2399 | 1446 |
| 1B All P | 3929 | 3912 | 3836 | 3836 | 15.52 / 16.22 | 16.07 / 21.72 | 3683/3836 | 12 |
| 2A All P | 3865 | 3853 | 3777 | 3777 | 15.50 / 16.20 | 16.05 / 23.17 | 3623/3777 | 9 |
| 2B P1 | 3908 | 2462 | 0 | 2414 | 25.98 / 31.50 | 26.50 / 32.96 | 0/2414 | 1438 |

Four arms encoded 12,674 pictures. The candidate met the full-call deadline on 7,306/7,613 ordinary P pictures (95.97%), with a peak of 23.17 ms. Zero encoder errors, controlled retries, CMA allocation failures, RTP queue drops, browser packet losses or freezes. Peak 55 °C and combined peak RSS 62.45 MiB. Two short trials cannot establish long-run reliability or behavior on different content.

Each pair unloaded the experimental encoder and restored stock meson_vdec. OneKVM 0.2.9 remained healthy with the same start time and zero restarts. Capture stayed at MJPEG 1080p30. The independent service remained at the original release. Temporary directories, probes and forwarding were removed. No persistent deployment.
