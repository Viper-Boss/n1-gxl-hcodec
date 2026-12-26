# N1 measurements | P1 tail latency, keyframe bursts and Chrome presentation

[From IRQ to encoder wakeup, N1 workqueue and CPU affinity tests](HCODEC-WAKE.md)

[中文](HCODEC-PACE.zh-CN.md) · [Sender patch](hcodec-pace/pace.patch) · [Scheduling, instrumentation and receiver patch](hcodec-pace/lab.patch) · [Verification](hcodec-pace/README.md) · [Numeric summary](hcodec-pace/summary.json) · [Previous study](HCODEC-LOOK.md)

**Keep the control as the default.** J averaged 85.540% text retention at 2.747 Mbps with no detected top stripe and 59.75 fps presented. The slowest P1 took 20.164 ms. Three of 33 missed the deadline. Spreading reduced 10 ms bursts at the cost of additional P1 queue time. Prioritize kernel worker wait and encoder wakeup in further tests.

![Six runs with red guides at 16.67 ms and 60 fps](hcodec-pace/pace.svg)

## Controls and order

The Phicomm N1 ran ARM64 Linux 6.18.65-ophub on S905D / GXL. We rebuilt the previous P driver after checking installed headers, configuration, symbol versions, module metadata and firmware. MODPOST passed. The [same 12 synthetic desktop pictures](hcodec-tail320/scene.bin.gz) looped at 1080p60. MJPEG 4:2:2 → mode 3 VDEC plus two CPU workers with original luma → three shared DMA-BUF slots → HCODEC → eight-frame RTP queue → LAN WebRTC → headless Windows Chrome. SSH forwarded only the local test page and signaling. No user images were captured. HDMI and physical scanout are outside the measurements.

Step 2 ME stayed at 320 on P1 and later P pictures. P requests were capped at QP 50. Luma correction stayed off, CAPTURE used vmalloc and the RTP payload limit was 1,150 bytes. Fixed mb_trial=25, mb_reserve=1, look_ahead=0 and look_ramp=1. GOP 240 with planned refreshes every 90 encoded frames from 720 through 3600. Forced IDR protection retained the floor of 40. P1–P3 requested QP 38, 36 and 34, blending back to live rate control after P6 through P12.

Three pairs ran for about one minute per arm with driver restoration between pairs.

1. **A → T**. A is the instrumented control. T changes only the userspace encoder thread's nice value from 0 to −5. It retains normal scheduling and access to all four cores.
2. **S → V**. S alone spreads keyframes of at least 48 packets into six groups by packet index with absolute release offsets spaced 5 ms apart. It skips waits when behind. P packets retain normal sending. V restores normal sending and changes only Chrome jitterBufferTarget from 0 to 25 ms.
3. **J → A2**. J combines the three changes. A2 repeats the control. Compare single treatments with A. Adjacent S and V differ by two switches. Input loss, decoder assignment and host load vary. Each treatment ran once.

A preliminary Windows forwarding failure left the browser disconnected. The guard restored the driver after 16.6 s. That attempt was excluded. The three pairs below used system SSH.

## Throughput, text and picture quality

| Arm | Encode fps | View fps | Path P95 ms | Mean Mbps | Text | PSNR dB | SSIM | Bright / total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 59.89 | 59.77 | 110.91 | 2.772 | 84.942% | 28.278 | 0.95262 | 0/3861 |
| T | 59.86 | 59.80 | 110.90 | 2.755 | 85.577% | 28.371 | 0.95525 | 0/3800 |
| S | 59.79 | 59.69 | 111.89 | 2.749 | 85.412% | 28.311 | 0.95429 | 0/3727 |
| V | 59.87 | 59.85 | 107.47 | 2.750 | 85.458% | 28.311 | 0.95367 | 0/3796 |
| J | 59.86 | 59.75 | 110.46 | 2.747 | 85.540% | 28.341 | 0.95449 | 0/3797 |
| A2 | 59.89 | 59.84 | 108.34 | 2.762 | 85.772% | 28.396 | 0.95570 | 0/3736 |

Mean bitrate uses pre-packetization H.264 bytes over the run. Decode 1,440 consecutive frames per arm starting at 720 and compare Chrome WebCodecs hardware-preferred and software-preferred samples. Quality covers P1–P60 over 16 cycles, 960 pictures. Text retention compares signed luma contrast at 6,302 static glyph edges with the input. It measures neither OCR accuracy nor a per-frame floor. PSNR pools errors at 130,560 luma points per frame. SSIM averages a grid using scalar FFmpeg decoding. A separate full-stream test flagged any first-row luma above 200 on this fixture's dark margin. The two controls differ by 0.830 percentage points in text retention. J averages 85.540% but P1 alone averages 80.735%.

## Where the P1 time goes

| Arm | P50 | P95 | Max | On time | Command to IRQ P95 | Rest P95 | All P P95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 16.209 | 16.759 | 18.607 | 31/33 | 15.884 | 0.864 | 16.399 |
| T | 16.140 | 16.797 | 17.166 | 31/33 | 16.005 | 0.771 | 16.323 |
| S | 16.149 | 18.903 | 19.964 | 29/33 | 15.877 | 3.158 | 16.371 |
| V | 16.168 | 17.712 | 18.167 | 30/33 | 15.803 | 2.173 | 16.309 |
| J | 16.152 | 17.823 | 20.164 | 30/33 | 16.019 | 2.164 | 16.323 |
| A2 | 16.143 | 17.081 | 18.106 | 30/33 | 15.831 | 1.387 | 16.376 |

Times in ms measure the full P1 encode call against 1,000/60 ms, excluding subsequent RTP sending. All 198 command-to-interrupt intervals fit, peaking at 16.202 ms. Only 181 calls met the deadline. T reduced the sample maximum by 1.44 ms against A with the same on-time count and no P95 improvement. J had worse P95 and maximum than either control.

| Stage P95 ms | Call to kernel encoder | Setup | IRQ to return | Kernel copy | Completion to poll | Capture DQ | Input DQ | User copy | Requeue |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 0.274 | 0.116 | 0.195 | 0.021 | 0.276 | 0.055 | 0.013 | 0.019 | 0.039 |
| T | 0.251 | 0.135 | 0.193 | 0.019 | 0.162 | 0.076 | 0.012 | 0.023 | 0.041 |
| S | 0.251 | 0.124 | 0.204 | 0.013 | 0.462 | 0.159 | 0.025 | 0.019 | 0.069 |
| V | 0.229 | 0.126 | 0.355 | 0.015 | 1.254 | 0.081 | 0.013 | 0.016 | 0.025 |
| J | 0.219 | 0.133 | 1.773 | 0.016 | 0.143 | 0.049 | 0.013 | 0.022 | 0.032 |
| A2 | 0.303 | 0.148 | 0.238 | 0.015 | 1.023 | 0.107 | 0.014 | 0.020 | 0.035 |

The verifier reconciles 15 intervals against each timed call on a common monotonic clock. Only selected stages are shown. Column percentiles cannot be added. Completion to poll includes both buffer completion notifications. Scheduler waits overlap these times. Of 17 late frames, five spent over 1 ms from IRQ to return and another five over 1 ms from completion processing to poll return. Among late frames capture dequeue peaked at 0.169 ms and the two copies together stayed below 0.039 ms.

- J frame 1171 took 20.164 ms. Command to interrupt took 15.487 ms and interrupt to return took 4.344 ms. The kernel worker accumulated 4.239 ms of runnable wait. Capture dequeue took 0.037 ms.
- S frame 1531 took 19.964 ms. Completion to poll took 3.584 ms including 3.528 ms from encoder wakeup to execution.
- J frame 1801 spent 16.202 ms in hardware, leaving about 0.465 ms for everything else. Removing millisecond stalls alone may still leave insufficient headroom.

## Keyframe bursts and P1 queuing

| Arm | 5 ms | 10 ms | 20 ms | 100 ms | 1 s | IDR write P50 ms | P1 queue P95 ms | H.264 100 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 102.26 | 92.03 | 70.65 | 19.21 | 4.52 | 16.92 | 7.26 | 22.80 |
| T | 104.12 | 89.67 | 58.06 | 19.91 | 4.53 | 17.33 | 21.13 | 19.62 |
| S | 73.81 | 61.35 | 49.73 | 19.03 | 4.40 | 28.67 | 15.86 | 21.99 |
| V | 100.40 | 91.10 | 57.57 | 19.31 | 4.56 | 17.20 | 8.23 | 22.28 |
| J | 74.37 | 61.35 | 55.43 | 19.10 | 4.50 | 28.78 | 30.56 | 21.53 |
| A2 | 98.54 | 88.02 | 70.20 | 19.60 | 4.54 | 16.52 | 12.76 | 21.23 |

The first five columns are rolling peaks in Mbps at successful write completion, including a 12-byte RTP base header and payload per packet. They exclude transport overhead, retransmissions and NIC queuing. The last column uses elementary stream bytes and frame timestamps. Both use half-open windows. Write time includes intentional waits. S and J peaked at 61.35 Mbps over 10 ms, down about 33% from A, with little change at 100 ms. Median P1 send queue time rose from 1.09 ms in A to 10.83 in S and 10.08 in J. J reached 30.56 ms at P95. A shorter spreading window when the queue builds deserves a separate test.

## Browser presentation

| Arm | RX fps | Decode fps | View fps | Min five intervals | Intervals below 58 | Gaps >20 / >40 ms | Mean jitter buffer ms | P50 ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 59.85 | 59.87 | 59.77 | 59.39 | 0/56 | 24/0 | 19.48 | 99.08 | 110.91 |
| T | 59.84 | 59.84 | 59.80 | 59.22 | 0/56 | 20/1 | 17.08 | 100.83 | 110.90 |
| S | 59.78 | 59.76 | 59.69 | 58.93 | 2/55 | 27/2 | 18.79 | 97.63 | 111.89 |
| V | 59.89 | 59.87 | 59.85 | 59.31 | 2/55 | 27/1 | 19.65 | 97.00 | 107.47 |
| J | 59.82 | 59.84 | 59.75 | 59.17 | 0/56 | 23/4 | 20.06 | 101.34 | 110.46 |
| A2 | 59.90 | 59.90 | 59.84 | 59.59 | 0/55 | 19/0 | 20.32 | 100.03 | 108.34 |

Presentation uses presentedFrames deltas. Each interval lasts roughly one second. The minimum is over five adjacent intervals weighted by duration. Expected display times of successive video callbacks measure gaps. Callback coalescing may also lengthen them. Path latency spans the replay timestamp to expected presentation, excluding scheduled quality samples, with clock alignment uncertainty. S near 21.1 s received 55.76 fps and decoded and presented 56.69 fps. V near 49.3 s received 56.94 fps and decoded and presented 57.92 fps. These dips already appeared upstream of presentation. The prior sustained drop to about 54 fps did not recur, leaving its cause unresolved. V read back a 25 ms target and averaged 19.65 ms of actual buffering. Its presentation rate exceeded A2 by only 0.01 fps and P95 was just 0.87 ms lower. A stable advantage is unproven.

## Stability and restoration

| Arm | Process CPU | Mean RSS MiB | Min free CMA MiB | Peak °C | Input loss | Queue drops | Freezes | Packets lost | Latency samples / sync half RTT ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 125.0% | 58.5 | 2.570 | 53 | 0.21% | 0 | 0 | 0 | 59/5.2 |
| T | 125.0% | 58.6 | 2.613 | 54 | 0.26% | 0 | 0 | 0 | 59/6.2 |
| S | 125.4% | 58.0 | 2.785 | 55 | 0.37% | 0 | 0 | 0 | 58/4.7 |
| V | 125.5% | 58.4 | 2.789 | 55 | 0.24% | 0 | 0 | 0 | 59/5.5 |
| J | 125.2% | 58.4 | 3.004 | 56 | 0.26% | 0 | 0 | 0 | 59/6.0 |
| A2 | 125.6% | 58.5 | 0.582 | 56 | 0.21% | 0 | 0 | 0 | 58/5.9 |

100% CPU represents one core. Input loss compares input and encoded counts. Zero encode failures, controlled retries, CMA allocation failures or kernel warnings. A2 had 42 samples below 1 MiB free CMA and a low of 0.582 MiB system-wide. Long-term stability remains open. All three pairs and the aborted attempt restored the original driver with the capture card at 30 fps. Temporary probes, forwarding and device experiment directories were removed. OneKVM 0.2.9 remained unchanged with no restart and passed its health check. The candidates remain experimental.
