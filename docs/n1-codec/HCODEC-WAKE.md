# N1 measurements | HCODEC interrupt to worker execution

[CMA lifetime and P-frame deadlines under dual priority](HCODEC-CMA.md)

[中文](HCODEC-WAKE.zh-CN.md) · [Candidate](hcodec-wake/wake.patch) · [Unbound pair](hcodec-wake/unbound.patch) · [Verification](hcodec-wake/README.md) · [Numeric summary](hcodec-wake/summary.json) · [Previous study](HCODEC-PACE.md)

**D is the candidate to repeat, with the high priority kernel queue, userspace encoder nice −5 and all four cores available.** All 33 scheduled P1 calls finished on time, peaking at 16.492 ms. Across all refreshes 36/37 met the deadline. Mean text retention was 85.356% at 2.748 Mbps. Chrome presented 59.75 fps. System free CMA reached only 100 KiB. This remains a lab candidate.

![P1 calls, peak worker wakeup delay and Chrome presentation. Red guides mark 16.67 ms and 60 fps](hcodec-wake/wake.svg)

## Design

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. We verified installed headers, kernel configuration, symbol versions, firmware and module metadata. The previous driver rebuilt and passed MODPOST. Its existing tail_highpri switch selects the normal queue or system_highpri_wq. The new patch selects treatments and instruments scheduling, preserving the encoder algorithm, firmware and global scheduler settings.

The [same 12 synthetic desktop pictures](hcodec-tail320/scene.bin.gz) loop in RAM at 1080p60 on the N1. MJPEG 4:2:2 → mode 3 VDEC and two CPU workers using original luma → three shared DMA-BUF slots → HCODEC → eight-frame queue → LAN WebRTC → headless Windows Chrome. Luma correction, IDR forecasting, RTP spreading and extra receiver buffering stay off. Both ME step 2 thresholds are 320, P QP cap 50, vmalloc CAPTURE, RTP payload limit 1,150 bytes. Fixed mb_trial=25, mb_reserve=1 and look_ramp=1. GOP 240 with scheduled refresh requests every 90 encoded pictures from 720 through 3600. Protective floor 40. P1–P3 request QP 38, 36 and 34. Hold through P6 and blend back to live rate control by P12.

Each arm ran for about a minute. Four pairs used identical module and engine files and restored stock drivers between pairs.

1. **A → H**. A uses the normal workqueue and a userspace encoder at nice 0 eligible for all four cores. H switches only the kernel workqueue to high priority.
2. **W → C**. Against A, W changes only userspace encoder nice to −5. C pins only that thread to CPU 1. W and C differ from each other by two factors. All use SCHED_OTHER for the userspace worker.
3. **J → A2**. J combines all three changes. A2 repeats the control.
4. **D → H2**. An exploratory pair added after the userspace wakeup spikes in C. D raises both priorities without pinning. H2 repeats H. D vs J isolates pinning and D vs H2 isolates userspace nice. Only the trial allowlist was extended.

## Interrupt, wakeup and execution

Time starts at enc_isr entry. The deferred encode_isr_tasklet wakes the encode_monitor hardware thread, which completes the request and wakes the kernel worker running avc_k_frame. Buffer completion allows the userspace encoder to return from poll, dequeue, copy and requeue. For each frame we match sched_wakeup and the first corresponding sched_switch to the individual command issuer, encoding function caller and userspace thread. Only relative times and numeric measurements are published. Thread identifiers and raw traces stay out of the archive.

| P95 ms | IRQ to tasklet | IRQ to monitor running | Monitor run to worker wake | Worker wait | IRQ to worker running | Worker run to return | User wait | IRQ to poll return |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 0.038 | 0.116 | 0.041 | 1.567 | 1.649 | 0.025 | 1.356 | 2.357 |
| H | 0.020 | 0.095 | 0.034 | 0.027 | 0.156 | 0.021 | 0.332 | 0.537 |
| W | 0.034 | 0.124 | 0.086 | 0.301 | 0.396 | 0.031 | 0.088 | 2.028 |
| C | 0.026 | 0.100 | 0.046 | 0.040 | 0.149 | 0.021 | 3.598 | 3.842 |
| J | 0.020 | 0.137 | 0.035 | 0.031 | 0.194 | 0.024 | 1.571 | 1.767 |
| A2 | 0.019 | 0.078 | 0.042 | 0.050 | 0.147 | 0.037 | 1.206 | 1.447 |
| D | 0.038 | 0.126 | 0.039 | 0.059 | 0.196 | 0.025 | 0.076 | 0.370 |
| H2 | 0.023 | 0.170 | 0.049 | 0.079 | 0.220 | 0.024 | 0.201 | 0.534 |

All 33 scheduled P1 samples per arm matched. Wait means the time from being made runnable to actually getting CPU time. IRQ to worker execution includes preceding stages. Do not sum overlapping intervals or independent percentiles. Smaller scheduler priority values indicate higher priority. The monitor recorded 49, the kernel worker changed from 120 to 100 and the userspace thread from 120 to 115. All 264 scheduled interrupts appeared on CPU 0. No new real-time policy or IRQ affinity changes were applied.

| Arm | Peak worker wait | Peak IRQ to worker | Peak user wait | Dispatch P95 | Capture dequeue P95 | IRQ to return P95 | Cumulative worker wait P95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 2.830 | 2.929 | 1.469 | 0.154 | 0.090 | 1.672 | 1.552 |
| H | 0.065 | 0.159 | 0.436 | 0.102 | 0.130 | 0.173 | 0.140 |
| W | 1.727 | 1.886 | 0.097 | 0.175 | 0.074 | 0.418 | 1.725 |
| C | 0.043 | 0.154 | 3.968 | 0.112 | 0.065 | 0.172 | 0.000 |
| J | 0.035 | 0.215 | 1.701 | 0.065 | 0.053 | 0.229 | 0.140 |
| A2 | 0.187 | 0.282 | 2.797 | 0.160 | 0.059 | 0.164 | 0.177 |
| D | 0.084 | 0.209 | 0.099 | 0.082 | 0.071 | 0.211 | 0.125 |
| H2 | 0.106 | 0.238 | 2.490 | 0.114 | 0.058 | 0.244 | 0.128 |

Times in ms. Initial dispatch measures queue submission to the start of work. The scheduler's cumulative wait covers more than the single post-interrupt wake. Indices are zero-based within each run.

- A frame 3331 took 19.177 ms, including 15.819 ms in hardware and 2.830 ms waiting for the kernel worker to run. The peak worker wait in H was 0.065 ms and in H2 it was 0.106 ms. A2 was also faster than A, showing run-to-run variation.
- C frame 2701 took 20.276 ms. The worker waited only 0.040 ms but the user thread pinned to CPU 1 waited 3.968 ms. J cut the peak worker wait to 0.035 ms while the user wait still peaked at 1.701 ms.
- W frame 2701 waited 0.081 ms for its first userspace switch-in but took another 2.525 ms to return from poll. Two switch-ins were recorded, the last just 0.023 ms before return. First wakeup latency alone misses this case.

## Did every call fit 16.67 ms?

| Arm | Scheduled P1 median | P95 | Max | Scheduled on time | All P1 on time | Hardware P95 | Rest P95 | All P P95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 16.182 | 18.230 | 19.177 | 26/33 | 30/37 | 15.893 | 2.650 | 16.306 |
| H | 16.161 | 16.681 | 16.688 | 31/33 | 34/37 | 15.786 | 0.906 | 16.356 |
| W | 16.281 | 18.312 | 19.145 | 29/33 | 32/37 | 16.105 | 2.490 | 16.342 |
| C | 16.157 | 19.416 | 20.276 | 29/33 | 32/37 | 15.895 | 4.238 | 18.650 |
| J | 16.042 | 17.839 | 17.857 | 30/33 | 34/37 | 15.879 | 2.008 | 16.244 |
| A2 | 16.166 | 17.719 | 18.698 | 29/33 | 33/38 | 15.898 | 2.151 | 16.389 |
| D | 16.122 | 16.415 | 16.492 | 33/33 | 36/37 | 15.847 | 0.673 | 16.228 |
| H2 | 16.182 | 16.524 | 19.004 | 32/33 | 36/37 | 15.960 | 1.056 | 16.318 |

Times in ms compare the full encode call to exactly 1,000/60 ms, excluding RTP queueing. The scheduled column covers 33 forced refreshes. All P1 additionally includes startup, periodic and receiver-requested refreshes. Only scheduled frames have detailed wakeup chains. Pooling A and A2 gives 55/66 on time against 63/66 for H and H2. In D the slowest scheduled picture was 991, leaving only 0.175 ms. Frame 567 followed a periodic IDR at P1 QP 35 and took 16.696 ms, about 29 microseconds late. Hardware took 15.335 ms and IRQ to encoder function return took 0.763 ms. Without a full wakeup chain we cannot assign this miss to a particular thread. Across all 3,761 P pictures in D including P1, 25 were late and the maximum was 20.946 ms.

## Quality, text and throughput

| Arm | Encode fps | Presented fps | Path P95 ms | Mean Mbps | Text | PSNR dB | SSIM | Bright / frames |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 59.86 | 59.81 | 108.78 | 2.741 | 85.403% | 28.309 | 0.95372 | 0/3799 |
| H | 59.83 | 59.72 | 112.09 | 2.743 | 85.372% | 28.335 | 0.95439 | 0/3802 |
| W | 59.80 | 59.80 | 108.44 | 2.745 | 85.244% | 28.323 | 0.95347 | 0/3800 |
| C | 59.81 | 59.75 | 103.54 | 2.749 | 85.629% | 28.416 | 0.95511 | 0/3805 |
| J | 59.83 | 59.75 | 108.72 | 2.745 | 85.604% | 28.335 | 0.95497 | 0/3800 |
| A2 | 59.78 | 59.76 | 106.30 | 2.761 | 85.221% | 28.320 | 0.95349 | 0/3867 |
| D | 59.87 | 59.75 | 113.57 | 2.748 | 85.356% | 28.340 | 0.95349 | 0/3798 |
| H2 | 59.95 | 59.89 | 117.75 | 2.748 | 85.122% | 28.300 | 0.95345 | 0/3819 |

We decoded 1,440 pictures covering 16 consecutive cycles per arm and cross-checked sampled values from the Chrome WebCodecs hardware-preferred and software-preferred paths. Quality covers P1–P60, 960 pictures per arm. Text measures signed luma gradient retention on 6,302 static glyph edges. It gives neither OCR accuracy nor a per-frame floor. D averaged 80.989% on P1 alone. PSNR pools errors on 130,560 luma samples per picture. SSIM averages a grid on scalar FFmpeg output. The full-stream check flags any first-row luma above 200 on the dark top margin. No hits across 30,490 frames. Rates are elementary H.264 means before packetization. Scheduling may change frame selection and decoder assignment. Small variations can reflect image phase or load.

## Browser and resources

| Arm | RX fps | Decode fps | View fps | Min five intervals | Intervals below 58 | Gaps >20 / >40 ms | Jitter buffer ms | Path P50 ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 59.89 | 59.89 | 59.81 | 59.15 | 1/56 | 14/2 | 16.93 | 96.91 | 108.78 |
| H | 59.82 | 59.79 | 59.72 | 59.10 | 2/56 | 23/2 | 15.62 | 96.19 | 112.09 |
| W | 59.84 | 59.82 | 59.80 | 59.32 | 1/56 | 19/1 | 18.31 | 98.78 | 108.44 |
| C | 59.79 | 59.79 | 59.75 | 59.30 | 1/56 | 22/2 | 19.16 | 97.42 | 103.54 |
| J | 59.84 | 59.82 | 59.75 | 59.10 | 0/56 | 22/1 | 16.21 | 93.50 | 108.72 |
| A2 | 59.79 | 59.81 | 59.76 | 59.24 | 1/56 | 26/3 | 17.17 | 95.63 | 106.30 |
| D | 59.84 | 59.86 | 59.75 | 59.19 | 2/56 | 18/1 | 18.60 | 100.47 | 113.57 |
| H2 | 59.92 | 59.92 | 59.89 | 59.52 | 0/56 | 20/1 | 20.64 | 100.05 | 117.75 |

Presentation uses presentedFrames deltas over intervals of about one second. The five-interval minimum measures the combined rate over five adjacent intervals. Expected display times from video callbacks are sensitive to callback coalescing. Latency runs from the replay timestamp to expected Chrome presentation excluding scheduled quality samples. It includes clock alignment uncertainty and excludes HDMI acquisition and actual scanout.

| Arm | Process CPU | Mean RSS MiB | Min free CMA MiB | Peak °C | Input loss | RTP queue drops | Freezes | Packets lost | Latency samples / sync half RTT ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 125.0% | 58.6 | 9.262 | 54 | 0.26% | 0 | 0 | 0 | 59/5.4 |
| H | 125.2% | 58.7 | 10.324 | 56 | 0.31% | 0 | 0 | 0 | 59/5.0 |
| W | 125.5% | 58.2 | 10.766 | 55 | 0.37% | 0 | 0 | 0 | 59/5.3 |
| C | 122.6% | 58.7 | 10.902 | 56 | 0.34% | 0 | 0 | 0 | 59/5.2 |
| J | 123.5% | 58.7 | 11.012 | 57 | 0.31% | 0 | 0 | 0 | 59/5.0 |
| A2 | 125.1% | 58.4 | 0.551 | 57 | 0.39% | 0 | 0 | 0 | 59/6.0 |
| D | 125.5% | 58.5 | 0.098 | 58 | 0.24% | 0 | 0 | 0 | 59/6.3 |
| H2 | 125.4% | 58.4 | 1.035 | 59 | 0.10% | 0 | 0 | 0 | 59/6.1 |

100% CPU represents one core. Input loss compares input and encoded counts. System CMA totals 256 MiB. In D, 82 of 232 samples fell below 1 MiB free with a minimum of 100 KiB. System-wide free memory cannot be attributed to the priority switches alone. Zero encode errors, controlled retries, CMA allocation failures or kernel warnings. All four pairs restored the original driver with the card at 30 fps. Probes, temporary forwarding and on-device test directories were removed. OneKVM 0.2.9 stayed unchanged with no restart and passed its health check. Repeat D with wakeup tracing on every post-IDR P1 and examine CMA low points before considering deployment.
