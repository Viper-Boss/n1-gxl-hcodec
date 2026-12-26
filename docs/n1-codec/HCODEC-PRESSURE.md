# N1 GXL · runnable time and WebRTC refresh pressure

[Software decode scheduling, task contention and encoder latency](HCODEC-YIELD.md)

[中文](HCODEC-PRESSURE.zh-CN.md) · [Kernel timing](hcodec-pressure/kernel.patch) · [Engine guard](hcodec-pressure/engine.patch) · [Viewer and harness](hcodec-pressure/lab.patch) · [Verification](hcodec-pressure/README.md) · [Full summary](hcodec-pressure/summary.json)

**The rate guard met the average bandwidth target. The all-P deadline, steady 60 fps and live text target remain open.** Prefer R for further testing. All 40 P1 calls met the deadline but 28 ordinary calls missed, averaging 2.792 Mbps and 59.79 presented fps for this arm. J missed 32 of 3,769 P calls with a 19.762 ms peak and 59.60 presented fps. Experimental only. No deployment.

![Six arms with identical synthetic input](hcodec-pressure/pressure.svg)

## Fixed settings and controls

Phicomm N1, S905D/GXL, Linux 6.18.65-ophub. Retain [Q](HCODEC-NOTIFY.md) and [combined CMA settings](HCODEC-CMA.md). D uses a high priority workqueue and a SCHED_OTHER encoder at nice −5 with all four CPUs allowed. Both slice readbacks give 1 ms. Compact 17 MiB workspace, early close of inherited parent descriptors, three shared slots, vmalloc CAPTURE and an eight-frame RTP queue. Both ME thresholds 320, P QP ceiling 50, P1 ramp enabled and IDR lookahead disabled. Mode 3 VDEC plus two CPU workers without luma correction.

A 12-frame dense synthetic MJPEG 4:2:2 loop at 1080p60 ran through real N1 decoding and HCODEC encoding to isolated Windows Chrome over LAN WebRTC. About a minute per arm in three pairs in table order. Each pair verified stock driver restoration, MJPEG 1080p30 and unchanged OneKVM 0.2.9 state. No changes to OneKVM, boot or production services. No live HDMI, endurance or packet loss recovery test.

| Arm | Request pressure | Adaptive playout | Rate guard | Purpose |
|---|---|---|---|---|
| B | Off | Off | Off | Normal timing |
| T | On | Off | Off | Stress control |
| C | On | On | Off | Playout only |
| R | On | Off | On | Guard only |
| J | On | On | On | Combined |
| T2 | On | Off | Off | Repeat control for drift |

All arms request a keyframe every 90 encoded frames from 720 through 3600. Stress adds 120 coalescible requests, one every 12 frames in [2160, 3600). This simulates feedback pressure. Real browser PLIs appear separately. Requests can coincide. P1 follows actual IDRs after gating. B uses the same window without injection. Compare C and R separately against T and T2. C versus R changes two variables.

## Deadline and CPU attribution

A miss means a complete encoder call over 16.67 ms including submission, queueing, hardware, return, dequeue, copies and requeue. Exact 60 uses 1/60 s. HW alone counts command-to-interrupt intervals exceeding the limit. P1 includes first P pictures after all actual IDRs.

| Arm | Miss rate | Late | All P | P95 ms | Peak ms | HW alone late | Exact 60 late |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 1.00% | 37 | 3715 | 16.293 | 20.182 | 0 | 37 |
| T | 1.07% | 40 | 3747 | 16.352 | 19.870 | 0 | 40 |
| C | 0.83% | 31 | 3744 | 16.307 | 20.174 | 0 | 31 |
| R | 0.74% | 28 | 3779 | 16.285 | 20.085 | 0 | 28 |
| J | 0.85% | 32 | 3769 | 16.293 | 19.762 | 0 | 32 |
| T2 | 0.96% | 36 | 3747 | 16.333 | 20.096 | 0 | 36 |

| Arm | Start | Periodic | Other request | Scheduled | All P1 | Ordinary P | All P |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 0/1 | 0/2 | 0/1 | 1/33 | 1/37 | 36/3678 | 37/3715 |
| T | 0/1 | 0/2 | 1/49 | 1/17 | 2/69 | 38/3678 | 40/3747 |
| C | 1/1 | 0/2 | 1/49 | 1/17 | 3/69 | 28/3675 | 31/3744 |
| R | 0/1 | 0/2 | 0/24 | 0/13 | 0/40 | 28/3739 | 28/3779 |
| J | 0/1 | 0/2 | 1/21 | 0/16 | 1/40 | 31/3729 | 32/3769 |
| T2 | 0/1 | 0/2 | 5/49 | 1/17 | 6/69 | 30/3678 | 36/3747 |

| Arm | P1 p95 | P1 peak | Ordinary p95 | Ordinary peak | HW late | Exact 60 late |
|---|---:|---:|---:|---:|---:|---:|
| B | 16.630 | 16.702 | 16.282 | 20.182 | 0 | 37 |
| T | 16.570 | 17.213 | 16.341 | 19.870 | 0 | 40 |
| C | 16.510 | 17.658 | 16.296 | 20.174 | 0 | 31 |
| R | 16.463 | 16.587 | 16.279 | 20.085 | 0 | 28 |
| J | 16.460 | 16.945 | 16.287 | 19.762 | 0 | 32 |
| T2 | 16.967 | 17.564 | 16.322 | 20.096 | 0 | 36 |

Stage p95 in µs. Completion call, first run and poll return share the CAPTURE completion entry origin. Recheck runs from first switch-in to last readiness observation. Exit ends at userspace poll return. These intervals overlap.

| Arm | IRQ return | Completion call | First run | Recheck | Exit | To poll return |
|---|---:|---:|---:|---:|---:|---:|
| B | 183 | 2 | 73 | 21 | 44 | 138 |
| T | 200 | 2 | 72 | 23 | 42 | 135 |
| C | 186 | 2 | 72 | 22 | 46 | 141 |
| R | 180 | 2 | 70 | 22 | 44 | 136 |
| J | 195 | 2 | 72 | 21 | 42 | 143 |
| T2 | 183 | 2 | 73 | 22 | 43 | 140 |

The optional pressure_trace module parameter enables per-CPU accounting for the **first sched_wakeup to first switch-in** interval. Generic hard IRQ handlers override NET_RX/TX and other softirqs. Remaining time follows current task context. Workqueues include encoder completion work. Task context includes kernel execution and may include architecture interrupts or IPIs outside these hooks. No background process names are collected. Shares describe matched waits only.

The 128-entry ring covers up to 127 intervals per CPU. Require same CPU, no gaps, exact conservation and agreement within 25 µs with independent scheduler tracing. The discarded pilot reported three CPUs entirely inside hard IRQs. Registering exits first, detecting imbalance and resetting at switches addressed that failure. Regression tests cover nesting, gaps, overflow and recovery. All six arms include identical instrumentation overhead.

Share of accumulated wait time across paired P frames

| Arm | Hard | Net | Other soft | Worker | Kernel | Same | Other task | Idle |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B | 4.3% | 1.5% | 1.6% | 72.9% | 0.4% | 1.3% | 15.6% | 2.5% |
| T | 4.3% | 0.8% | 1.6% | 71.9% | 0.3% | 3.8% | 14.5% | 2.8% |
| C | 4.7% | 1.1% | 1.7% | 79.1% | 0.5% | 1.2% | 8.7% | 3.0% |
| R | 4.1% | 0.4% | 1.5% | 78.2% | 0.3% | 2.3% | 10.5% | 2.7% |
| J | 4.0% | 1.1% | 1.6% | 78.8% | 0.4% | 0.8% | 10.8% | 2.6% |
| T2 | 4.2% | 0.9% | 1.6% | 72.8% | 0.5% | 3.3% | 14.1% | 2.5% |

Cumulative milliseconds for matched late calls only

| Arm | Paired | All P | Late paired | Total wait | Hard | Net | Other soft | Worker | Kernel | Same | Other task | Idle |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B | 3658 | 3715 | 34 | 30.190 | 1.016 | 1.551 | 0.620 | 1.855 | 0.194 | 2.265 | 22.652 | 0.037 |
| T | 3666 | 3747 | 39 | 31.375 | 0.761 | 0.503 | 0.358 | 2.089 | 0.045 | 6.283 | 21.330 | 0.007 |
| C | 3681 | 3744 | 30 | 14.414 | 0.423 | 0.767 | 0.093 | 1.601 | 0.134 | 1.071 | 10.293 | 0.032 |
| R | 3716 | 3779 | 25 | 15.837 | 0.525 | 0.101 | 0.331 | 1.014 | 0.071 | 3.609 | 10.165 | 0.021 |
| J | 3709 | 3769 | 31 | 15.912 | 0.306 | 0.611 | 0.272 | 1.779 | 0.047 | 1.231 | 11.659 | 0.007 |
| T2 | 3674 | 3747 | 35 | 24.875 | 0.825 | 0.408 | 0.455 | 2.028 | 0.083 | 5.237 | 15.830 | 0.011 |

Count residual misses after subtracting each component independently. Tasks include workers, other kernel threads, engine threads and other user tasks. Residual max removes the entire first wait. This bounds a measured contribution. Changing scheduling would also change execution order.

| Arm | Late paired | Less IRQ | Less tasks | Less wait | Residual max ms | Queue p95 µs | Queue peak µs |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 34 | 30 | 12 | 10 | 19.954 | 77 | 4233 |
| T | 39 | 38 | 14 | 13 | 19.276 | 74 | 3944 |
| C | 30 | 28 | 14 | 11 | 17.864 | 76 | 3712 |
| R | 25 | 25 | 13 | 12 | 19.065 | 73 | 3688 |
| J | 31 | 30 | 13 | 11 | 19.727 | 75 | 1696 |
| T2 | 35 | 33 | 14 | 13 | 20.091 | 77 | 3111 |

Across 22,501 P calls, 204 missed and 194 of those paired. Of 132.604 ms accumulated first wait in those misses, other task contexts accounted for 91.928 ms (69.3%), sibling engine threads 19.696 ms, hard IRQs 3.855 ms and softirqs 6.070 ms. Workqueues dominated all matched waits while other tasks dominated the late subset. Removing counted interrupts still leaves 184 misses. Even subtracting all first waits leaves 70. IRQ changes alone cannot explain the tail. The ten unmatched misses remain in the overall count.

## Refresh budget and text quality

The synthetic-only gate smooths P and IDR bytes separately in Q8 with weights 1/60 and 1/4. Reserve 10% of 3 Mbps. Subtract 60 times mean P size from 337500 bytes/s. Divide the extra bytes of an IDR over a P by this remainder, round up to milliseconds and clamp to 500–1500 ms. Use 1500 when exhausted. Preserve join and the early 120 ms opportunity, keep one pending request and leave mandatory recovery independent. Real loss recovery could slow down. There is no hard one-second cap. The discarded 5% pilot still reached 3.016 Mbps in the burst.

| Arm | Injected | Max gate ms | Pre Mbps | Burst IDRs | IDR Mbps | Burst Mbps | Burst late P |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 0 | 500 | 2.734 | 16 | 0.681 | 2.741 | 14/1424 |
| T | 120 | 500 | 2.740 | 48 | 2.035 | 4.483 | 16/1392 |
| C | 120 | 500 | 2.740 | 48 | 2.035 | 4.477 | 12/1392 |
| R | 120 | 1500 | 2.740 | 19 | 0.809 | 2.833 | 13/1421 |
| J | 120 | 1500 | 2.731 | 19 | 0.805 | 2.820 | 14/1421 |
| T2 | 120 | 500 | 2.734 | 48 | 2.041 | 4.496 | 16/1392 |

Mean and rolling peak measure H.264 payload excluding transport headers. Two Chrome decoding preferences replay frames 720–2159, selecting P1–60 by actual IDR locations. Live scores use sparse aligned samples. Text measures signed luma contrast across 6,302 edge pairs, independent of OCR. PSNR and SSIM use sampled luma tiles. The first-row brightness test targets the previous stripe symptom.

| Arm | Mean Mbps | Peak 1 s | P1–60 text | Live text | PSNR dB | SSIM | Bright top / frames |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 2.750 | 4.440 | 85.248% | 84.315% | 28.296 | 0.95367 | 0/3752 |
| T | 3.398 | 5.543 | 85.329% | 84.474% | 28.302 | 0.95458 | 0/3816 |
| C | 3.391 | 5.562 | 85.700% | 84.495% | 28.419 | 0.95461 | 0/3813 |
| R | 2.792 | 4.847 | 85.642% | 84.597% | 28.384 | 0.95541 | 0/3819 |
| J | 2.773 | 4.386 | 85.975% | 84.833% | 28.425 | 0.95625 | 0/3809 |
| T2 | 3.403 | 5.535 | 85.550% | 84.443% | 28.396 | 0.95524 | 0/3816 |

A continuous FFmpeg decode from 720 through 3599 adds two 1,440-frame windows including keyframes. Below-85% counts refer to the burst only. Decoder, window and sampling differences matter.

| Arm | Pre text | Burst text | Burst P | Burst IDR | Frames below 85% | Burst PSNR | Burst SSIM |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 85.40% | 85.79% | 85.79% | 85.55% | 335 | 28.484 | 0.95596 |
| T | 85.48% | 84.70% | 84.69% | 85.17% | 889 | 28.183 | 0.95344 |
| C | 85.85% | 84.78% | 84.76% | 85.28% | 738 | 28.191 | 0.95375 |
| R | 85.80% | 85.29% | 85.29% | 85.27% | 618 | 28.298 | 0.95386 |
| J | 86.13% | 85.27% | 85.26% | 85.48% | 620 | 28.316 | 0.95482 |
| T2 | 85.72% | 84.88% | 84.86% | 85.30% | 799 | 28.220 | 0.95423 |

J versus T2 reduced burst IDRs from 48 to 19 and burst rate from 4.496 to 2.820 Mbps (about −37.3%). The rolling one-second peak still reached 4.386 Mbps. J averaged 85.27% text contrast during the burst, yet 620/1,440 frames fell below 85% and sparse live samples averaged only 84.833%. R also cleared 85% in the burst mean but missed it live. No stable pass across measurements. No stripe detected in 22,825 decoded frames.

## Reception and latency

C and J change jitterBufferTarget from 0 to 12 ms. Once per second, switch to 32 ms after a drop, freeze, reception without decode progress or mean decode time over 12 ms. Five calm intervals restore 12 ms. Report requested and measured buffering separately. Presentation uses presentedFrames deltas. The minimum spans five statistics intervals. Path timing ends at clock-aligned expected display and excludes panel response. Sync half is half the median clock exchange round trip. Treat small differences cautiously.

| Arm | Encode fps | Receive | Decode | Present | Path P95 ms | Dropped | Freezes |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 59.82 | 59.85 | 59.85 | 59.72 | 104.2 | 0 | 0 |
| T | 59.86 | 59.83 | 59.81 | 59.72 | 117.6 | 0 | 0 |
| C | 59.78 | 59.75 | 59.75 | 59.60 | 114.4 | 0 | 0 |
| R | 59.92 | 59.89 | 59.89 | 59.79 | 109.2 | 0 | 0 |
| J | 59.73 | 59.71 | 59.71 | 59.60 | 114.4 | 0 | 0 |
| T2 | 59.89 | 59.87 | 59.87 | 59.60 | 113.2 | 0 | 0 |

| Arm | Min ~5 s fps | 32 ms samples | All samples | PLI | HW label | SW label | Unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 59.10 | 0 | 56 | 0 | 0 | 0 | 56 |
| T | 59.26 | 0 | 57 | 0 | 0 | 0 | 57 |
| C | 59.06 | 0 | 57 | 0 | 0 | 0 | 57 |
| R | 59.15 | 0 | 57 | 0 | 0 | 0 | 57 |
| J | 59.10 | 0 | 57 | 0 | 0 | 0 | 57 |
| T2 | 58.70 | 0 | 57 | 0 | 0 | 0 | 57 |

| Arm | Receive Mbps | Sync half ms | Samples | Path p50 ms | Path p95 ms | NACK | Lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 2.720 | 6.05 | 58 | 97.55 | 104.19 | 0 | 0 |
| T | 3.446 | 5.45 | 59 | 104.36 | 117.55 | 0 | 0 |
| C | 3.437 | 5.45 | 59 | 103.81 | 114.40 | 0 | 0 |
| R | 2.761 | 5.60 | 59 | 97.27 | 109.18 | 0 | 0 |
| J | 2.749 | 5.25 | 59 | 97.56 | 114.35 | 0 | 0 |
| T2 | 3.440 | 5.15 | 59 | 97.67 | 113.23 | 0 | 0 |

No actual PLI, reported browser drops or freezes in any arm. Chrome did not identify the live decoder reliably. Hardware decoding remains unconfirmed. C and J stayed at 12 ms. Only a synthetic counter test using the viewer code exercised 32 ms. Five-interval minima were below 60 fps. R had the highest mean presentation rate here. J was close to T2, with no demonstrated benefit from added buffering.

## Resources, stability and restoration

One CPU equals 100%. Measured jitter buffering, decoder time and cumulative freeze duration are in milliseconds.

| Arm | Process CPU % | Peak RSS MiB | Max °C | Jitter buffer ms | Decode ms | Freeze ms |
|---|---:|---:|---:|---:|---:|---:|
| B | 125.8 | 62.1 | 56.0 | 19.46 | 0.31 | 0 |
| T | 127.6 | 62.3 | 57.0 | 19.55 | 0.32 | 0 |
| C | 126.8 | 62.0 | 57.0 | 22.30 | 0.31 | 0 |
| R | 125.3 | 62.4 | 58.0 | 19.23 | 0.32 | 0 |
| J | 126.3 | 61.8 | 58.0 | 19.18 | 0.32 | 0 |
| T2 | 127.3 | 63.0 | 58.0 | 18.93 | 0.32 | 0 |

| Arm | VDEC frames | CPU frames | HW ms | SW ms | Alloc | Busy retries | Fail | Requests | Granted |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B | 1664 | 2092 | 32.42 | 29.19 | 26 | 0 | 0 | 34 | 34 |
| T | 1673 | 2148 | 32.43 | 29.20 | 26 | 0 | 0 | 154 | 66 |
| C | 1693 | 2127 | 32.44 | 29.14 | 26 | 0 | 0 | 154 | 66 |
| R | 1695 | 2128 | 32.42 | 29.11 | 26 | 0 | 0 | 154 | 37 |
| J | 1679 | 2139 | 32.47 | 29.26 | 26 | 0 | 0 | 154 | 37 |
| T2 | 1686 | 2132 | 32.45 | 29.30 | 26 | 0 | 0 | 154 | 66 |

CMA in KiB. Free counts are global. Peak allocation comes from the allocation and release ledger. Release times start at stream stop.

| Arm | Start free | Min free | Peak allocated | Zero samples | Workspace ms | All released ms | Final free |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 4032 | 692 | 47016 | 0 | 72.0 | 116.8 | 39072 |
| T | 44548 | 740 | 47016 | 0 | 66.4 | 156.2 | 40336 |
| C | 47508 | 964 | 47016 | 0 | 73.2 | 155.3 | 44756 |
| R | 45656 | 972 | 47016 | 0 | 77.1 | 169.9 | 41052 |
| J | 47172 | 1004 | 47016 | 0 | 70.1 | 124.6 | 38864 |
| T2 | 41840 | 1084 | 47016 | 0 | 79.2 | 124.1 | 44376 |

The final two columns count late calls where the largest non-hardware stage was CAPTURE completion entry through poll return, or interrupt to encoder worker return, respectively. The former includes work before and after wakeup.

| Arm | Encoded | Schedule drop | Decode drop | Ready drop | RTP drop | Errors | Retry | To poll | IRQ return |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B | 3752 | 6 | 2 | 4 | 0 | 0 | 0 | 24 | 5 |
| T | 3816 | 5 | 0 | 5 | 0 | 0 | 0 | 22 | 11 |
| C | 3813 | 6 | 2 | 7 | 0 | 0 | 0 | 15 | 11 |
| R | 3819 | 2 | 0 | 4 | 0 | 0 | 0 | 16 | 6 |
| J | 3809 | 9 | 0 | 9 | 0 | 0 | 0 | 18 | 5 |
| T2 | 3816 | 5 | 1 | 2 | 0 | 0 | 0 | 23 | 8 |

All 26 allocations per arm matched releases. No allocation failures, encode errors, retries or RTP queue drops. Global free CMA still reached 692 KiB. Retain memory safeguards. All pairs finished without kernel warnings. Original services and drivers remain in place. Keep R experimental. Next isolate test workload from other service contexts and inspect worker return and DQBUF stalls. Repetitions, endurance and controlled loss testing remain open.
