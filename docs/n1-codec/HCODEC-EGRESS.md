# ME 160 · Buffer return, bitstream copies and RTP freezes

[P1 threshold and scheduling tests](HCODEC-ME-SCHED.md) · ME 160–320, affinity and nice with vmalloc and an eight-frame RTP queue.

[中文](HCODEC-EGRESS.zh-CN.md) · [Previous ME sweep](HCODEC-ME-SWEEP.md) · [Patches and verification](hcodec-egress/README.md) · [Summary](hcodec-egress/summary.json)

**Switching the CPU-facing CAPTURE buffer to vmalloc gave the largest saving.** On live input, P1 user copy fell from 2.90 to 0.25 ms and the full call from 20.66 to 18.05 ms. Under the same injected stalls, an eight-frame sender queue reduced Chrome freezes from three to zero compared with four slots. The 16.67 ms goal remains unmet. Production settings remain unchanged.

![P1 copy times and controlled RTP stalls](hcodec-egress/egress.svg)

## Design

Phicomm N1, S905D, ARM64 Linux 6.18.65-ophub. USB 1080p60 MJPEG 4:2:2 with VDEC PSCALE mode 3, two raw CPU workers and DMA-BUF input. Luma correction and P1 QP transition disabled. HCODEC ME step 2 fixed at 160. Startup protection 38, periodic cap 34, forced protection 40, one retry at 44 for a known stall. GOP 240, target 3 Mbps. Independent WebRTC to Windows Chrome bypassed OneKVM. Each arm ran for about 65 seconds. Compare the 33 first predicted pictures (P1) after scheduled refreshes at indices 720 through 3600 every 90 frames. Times in ms, budget 1/60 s.

- 0A → 0B varies only the CAPTURE allocator. DMA is dma-contig and VM is vmalloc. HCODEC keeps its private output and the kernel still copies bytes. Only the CPU-facing MMAP output changes. Reference pictures, input and rate control stay unchanged.
- 1A → 1B holds VM and three scheduled 96 ms sender pauses constant, varying only queue capacity. Asterisks identify these injected tests.
- 2A → 2B removes injection and reverses the order, Q8 then Q4. A shutdown guard stopped 2B before complete records were available. Exclude it from all performance tables. Comparing 0B and 2A across runs is descriptive only.

## P1 accounting

| Arm | Config | In / out KiB | HW | P1 mean / P95 / peak | On time | P1–5 total |
|---|---:|---:|---:|---:|---:|---:|
| 0A | DMA Q4 | 339.88 / 241.59 | 16.62 | 20.66 / 22.96 / 34.46 | 0 | 82.47 |
| 0B | VM Q4 | 337.66 / 236.65 | 16.60 | 18.05 / 21.42 / 21.83 | 0 | 79.07 |
| 1A | VM Q4* | 337.69 / 237.73 | 16.52 | 17.81 / 19.74 / 22.15 | 0 | 78.60 |
| 1B | VM Q8* | 337.69 / 238.21 | 16.58 | 17.55 / 17.93 / 17.99 | 0 | 77.62 |
| 2A | VM Q8 | 337.57 / 254.61 | 16.59 | 17.80 / 19.41 / 21.62 | 0 | 77.45 |

| Arm | Residual | Kernel / user copy | Return | Wake to run | DQ capture / input | Requeue | Return start to poll exit |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0A | 3.68 | 0.21 / 2.90 | 0.03 | 0.27 | 0.04 / 0.01 | 0.04 | 0.34 |
| 0B | 0.91 | 0.20 / 0.25 | 0.03 | 0.28 | 0.03 / 0.01 | 0.04 | 0.34 |
| 1A | 0.89 | 0.19 / 0.20 | 0.04 | 0.32 | 0.03 / 0.01 | 0.04 | 0.38 |
| 1B | 0.63 | 0.19 / 0.21 | 0.03 | 0.03 | 0.04 / 0.01 | 0.04 | 0.09 |
| 2A | 0.88 | 0.21 / 0.22 | 0.03 | 0.22 | 0.04 / 0.01 | 0.04 | 0.27 |

Residual is full call minus time inside `avc_k_frame`. Kernel copy transfers the private bitstream to CAPTURE. User copy includes allocation and copying in `Bytes::copy_from_slice`. Return spans both `v4l2_m2m_buf_done` calls. Wake to run pairs the encoder thread's first wake with the subsequent switch-in. Scheduling can overlap return. The last column covers the whole interval from first buffer return start to poll exit. These columns overlap.

The earlier 2.46 ms cannot be split retrospectively. P1 input here was about 338–340 KiB compared with 270 KiB earlier, with added scheduler and logging overhead. The new baseline residual averaged 3.68 ms. User copy accounted for 79% and had a median of 2.47 ms. With VM, mean user copy fell by about 91%, its median reached 0.19 ms and the residual fell to 0.91 ms. Kernel copy remained around 0.20 ms. The two dequeues took about 0.04 ms combined.

In 0A's slowest P1, frame 901, user copy spanned 16.26 ms. In 0B's slowest P1, frame 2791, wake to run took 3.95 ms and user copy about 0.17 ms. Wall time includes descheduling. In natural Q8 arm 2A, command to IRQ already averaged 16.59 ms and the full call missed by 1.14 ms. Even eliminating both copies would leave work on hardware time and scheduling. All 165 planned P1 calls in the five complete arms missed budget.

## Why RTP stalls

| Arm | Config | P1 pack / write | Queue P95 / peak | Depth before push | Full / skipped | Freezes / ms |
|---|---:|---:|---:|---:|---:|---:|
| 0A | DMA Q4 | 1.92 / 47.55 | 1.72 / 121.73 | 3 | 0 / 0 | 0 / 0 |
| 0B | VM Q4 | 2.08 / 43.92 | 1.15 / 62.25 | 3 | 0 / 0 | 0 / 0 |
| 1A | VM Q4* | 1.89 / 43.62 | 1.52 / 120.62 | 4 | 3 / 71 | 3 / 1145 |
| 1B | VM Q8* | 1.85 / 43.64 | 1.39 / 113.07 | 6 | 0 / 0 | 0 / 0 |
| 2A | VM Q8 | 2.32 / 49.16 | 1.30 / 111.20 | 3 | 0 / 0 | 0 / 0 |

Pack and write means cover scheduled P1s. The write loop includes async waits and scheduling on a separate thread outside the encode call. Queue time spans push attempt to pop for sent frames. In 0A, frames 900 and 901 spent 94.75 and 82.96 ms writing packets. Frame 902 waited 121.73 ms. The queue did not overflow. These clocks cannot isolate the network, runtime and scheduling contributions to a slow write.

In 1A and 1B, frames 990, 1890 and 2790 paused after pop and before packetization for about 97 ms each. Q4 rejected the fifth subsequent frame each time, about 86–88 ms after keyframe push. The sender waits for an IDR to avoid transmitting dependent pictures with a missing reference. The normal refresh cooldown is 500 ms. Acceptance resumed 414, 430 and 414 ms after overflow. Three failed pushes and 71 subsequent skips coincided with 1.145 seconds of Chrome freezes. Q8 reached a sampled pre-push depth of six without overflow. Peak queue time still reached 113 ms. Extra capacity absorbs short bursts but cannot fix sustained slow writes.

This reproduces amplification of a short pause into hundreds of milliseconds. The final natural 2B counters show 24 sender drops, a 386 ms Chrome freeze and zero packet loss. Its per-frame sender trace did not finish exporting. The initial trigger remains unknown. No causal link to the USB warning has been established.

## Viewer and quality

| Arm | Encoded / decoded / presented fps | Encoded / received Mbps | Delay P50 / P95 ms | Drops | CPU | Min free CMA MiB |
|---|---:|---:|---:|---:|---:|---:|
| 0A | 59.00 / 58.95 / 58.76 | 4.54 / 4.71 | 113.40 / 124.92 | 1.52% | 149.6% | 0.80 |
| 0B | 59.07 / 59.09 / 58.98 | 4.51 / 4.59 | 109.44 / 116.84 | 1.37% | 149.8% | 1.86 |
| 1A | 58.92 / 57.55 / 57.32 | 4.63 / 4.70 | 110.76 / 125.59 | 1.60% | 149.7% | 2.49 |
| 1B | 59.31 / 59.41 / 59.07 | 4.50 / 4.59 | 110.13 / 122.96 | 1.03% | 151.1% | 3.46 |
| 2A | 59.08 / 59.09 / 58.86 | 4.56 / 4.66 | 107.39 / 115.20 | 1.45% | 150.4% | 3.61 |

| Arm | IDR | P1 | P2 | P30 | Overall SSIM | P1 QP |
|---|---:|---:|---:|---:|---:|---:|
| 0A | 30.16 (11) | 42.87 (11) | 43.75 (10) | 44.36 (33) | 0.98339 | 21.24 |
| 0B | 30.24 (11) | 42.97 (11) | 43.18 (11) | 44.37 (33) | 0.98322 | 21.36 |
| 1A | 30.22 (11) | 42.62 (10) | 43.61 (10) | 44.30 (30) | 0.98264 | 21.30 |
| 1B | 30.23 (11) | 42.93 (10) | 44.13 (10) | 44.30 (33) | 0.98309 | 21.24 |
| 2A | 30.19 (11) | 44.25 (11) | 43.74 (10) | 45.12 (33) | 0.98399 | 20.36 |

Delay spans capture dequeue to expected presentation, excluding signal source and display scanout. Rates use encoder output, Chrome decoding and presented frames. Drops cover capture through encoding. Sender losses are separate. CPU combines capture and engine, 100% per core. Compare browser luma against CPU decode of the same JPEG, matching within 1 ms. PSNR is in dB with sample counts. SSIM covers all matched samples. P1 differed by just 0.10 dB between 0A and 0B. Live input variation prevents a claim of improved quality. Small latency differences are sensitive to clock synchronization.

## Safety and verification

Five complete arms encoded 19,103 frames with 173 forced refreshes and zero encode errors, retries, CMA allocation failures or Chrome network packet losses. Four USB sequence gaps in total, peak 57 °C, minimum free CMA in the baseline about 0.80 MiB. At the last 2B check, `uvcvideo: Failed to resubmit video URB (-1)` did not satisfy the strict shutdown guard. Testing stopped and rolled back automatically. Numeric evidence retained with the guard unchanged.

All three runs restored stock `meson_vdec` and MJPEG 1080p30. Temporary encoder and probes removed. OneKVM 0.2.9 remained unchanged without restart. No captured images, streams, credentials or module binaries are included. Instrumented kernel and engine patches were tested on hardware. Reduced versions passed offline application and reversal only.
