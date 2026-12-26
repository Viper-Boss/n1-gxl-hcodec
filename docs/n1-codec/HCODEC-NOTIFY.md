# N1 all-P timing · kernel wakeups, scheduling slices and poll return

[CPU contention, IRQ time and adaptive refresh under pressure](HCODEC-PRESSURE.md)

[中文](HCODEC-NOTIFY.zh-CN.md) · [Kernel patch](hcodec-notify/kernel.patch) · [Engine patch](hcodec-notify/engine.patch) · [Trace patch](hcodec-notify/lab.patch) · [Early wakes](hcodec-notify/wide.patch) · [Offline verification and CSV](hcodec-notify/README.md) · [Summary](hcodec-notify/summary.json)

**The combination still misses the all-frame 16.67 ms and steady 60 fps targets.** J missed 35/3,834 P calls including 3/38 first pictures. The repeated baseline missed 36/3,770 and 1/37. Both presented 59.69 fps with average H.264 rates of 2.758 and 2.734 Mbps respectively. J retained 85.226% text contrast offline and 84.498% in sparse live samples. Experimental flags only. No deployment.

![All-P budget, wake timing and browser presentation](hcodec-notify/notify.svg)

## Design

Fixed [combined CMA baseline](HCODEC-CMA.md) on Phicomm N1, S905D/GXL, Linux 6.18.65-ophub. High priority kernel workqueue, SCHED_OTHER encoder at nice −5 with all four CPUs allowed. Compact 17 MiB workspace and early parent descriptor close. Three shared slots, vmalloc CAPTURE, eight RTP queue slots, both ME thresholds 320, P QP ceiling 50, P1 ramp on and lookahead off. Mode 3 VDEC plus two CPU workers without luma correction.

A fixed 12-frame complex 1080p60 MJPEG 4:2:2 synthetic loop ran through real N1 decoding, encoding and WebRTC to isolated Chrome on Windows. About 64 seconds per arm, four pairs in table order. No HDMI frames, physical input latency or endurance coverage. Each pair verified stock driver restoration, MJPEG 1080p30 and unchanged OneKVM 0.2.9 state. Identical driver and engine binaries with tracing throughout.

| Arm | Change from fixed baseline |
| --- | --- |
| B | Baseline, poll and 2.1 ms fair slice |
| S | Kernel monitor uses wake_up_sync to notify the workqueue worker on the compact planar path, preserving uninterruptible wake support |
| E | Persistent level-triggered epoll for CAPTURE with nonblocking DQBUF, timeout and error handling retained |
| Q | Encoder thread only, 1 ms fair slice with startup and midpoint readback, no RT scheduling |
| J | S, E and Q together |
| B2 | Baseline repeated after J to observe drift |
| Q2, E2 | Reverse-order repeats of Q and E following unusual browser decoding delays, after local replays finished |

## Call budget

Classify by actual key pictures and applied force requests. Ratios show calls over 16.67 ms / observations. Later P excludes P1. Calls include submission, queueing, hardware, return, dequeue, packet and requeue work. Exact 1000/60 ms misses are reported separately. Budget misses and encoder failures are different counters.

| Arm | Startup | Periodic | Receiver | Scheduled | All P1 | Later P | All P |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 1/1 | 0/2 | 0/1 | 5/33 | 6/37 | 40/3740 | 46/3777 |
| S | 0/1 | 0/3 | 0/1 | 2/33 | 2/38 | 46/3804 | 48/3842 |
| E | 0/1 | 0/2 | 0/22 | 1/27 | 1/52 | 37/3772 | 38/3824 |
| Q | 1/1 | 0/1 | 1/59 | 0/17 | 2/78 | 28/3652 | 30/3730 |
| J | 1/1 | 0/3 | 0/1 | 2/33 | 3/38 | 32/3796 | 35/3834 |
| B2 | 0/1 | 0/2 | 0/1 | 1/33 | 1/37 | 35/3733 | 36/3770 |
| Q2 | 0/1 | 0/3 | 0/1 | 1/33 | 1/38 | 26/3798 | 27/3836 |
| E2 | 1/1 | 0/2 | 0/1 | 0/33 | 1/37 | 39/3729 | 40/3766 |

| Arm | P1 P95 ms | P1 peak | Later P P95 | Later P peak | Hardware alone late | Exact 60 Hz misses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 17.447 | 17.586 | 16.276 | 23.486 | 0 | 46 |
| S | 16.690 | 16.789 | 16.282 | 21.514 | 0 | 48 |
| E | 16.375 | 16.782 | 16.284 | 19.160 | 0 | 38 |
| Q | 16.645 | 17.809 | 16.341 | 20.348 | 0 | 32 |
| J | 16.745 | 17.516 | 16.292 | 19.645 | 0 | 35 |
| B2 | 16.529 | 17.535 | 16.249 | 22.066 | 0 | 36 |
| Q2 | 16.632 | 17.810 | 16.230 | 19.319 | 0 | 28 |
| E2 | 16.550 | 16.973 | 16.267 | 19.723 | 0 | 40 |

Across 30,734 encoded frames, 300 of 30,379 P calls missed budget, including 17/355 first and 283/30,024 later pictures. No command-to-IRQ segment exceeded the budget alone. Exact 60 fps adds three misses. Completion entry to userspace return was the largest extra for 183 misses. For 151 misses the first switch-in took more than 0.5 ms. Only three misses showed explicit preemption in that window. Investigate competing tasks and IRQ occupancy before the first switch-in next. These records do not identify competing processes.

## Where the time goes

Independent P95 in µs. IRQ return ends at the core function return. Completion measures the CAPTURE buffer completion call. First run starts at entry into that call. Recheck runs from first switch-in to the driver's last readable marker. Exit spans that marker to the userspace timestamp, including a little userspace work. Total spans CAPTURE completion entry to poll return. These overlap and percentiles do not add.

| Arm | IRQ return | Completion | First run | Recheck | Exit | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 178 | 2 | 92 | 22 | 30 | 138 |
| S | 192 | 2 | 90 | 22 | 29 | 141 |
| E | 184 | 2 | 88 | 24 | 26 | 140 |
| Q | 197 | 2 | 76 | 23 | 30 | 128 |
| J | 180 | 2 | 76 | 23 | 26 | 126 |
| B2 | 180 | 2 | 85 | 22 | 29 | 135 |
| Q2 | 174 | 2 | 68 | 21 | 29 | 118 |
| E2 | 178 | 2 | 89 | 25 | 27 | 146 |

**Comparing adjacent J and B2, runnable-to-running P95 fell from 89 to 80 µs and the peak from 6.392 to 3.137 ms.** Waking-to-runnable P95 was 28 µs for both. J still had a 3.103 ms delay after the final ready marker without a matching explicit preemption flag. This does not establish preemption. S measured 192 µs IRQ-return P95 versus 178 µs for B, offering no clear advantage.

| Arm | All P P95 ms | Peak ms | Miss rate | First run P99 µs | First run max µs | Exit max µs | Min CMA KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 16.286 | 23.486 | 1.218% | 507 | 7082 | 217 | 3016 |
| S | 16.286 | 21.514 | 1.249% | 582 | 5040 | 217 | 3552 |
| E | 16.293 | 19.160 | 0.994% | 278 | 2724 | 939 | 4472 |
| Q | 16.351 | 20.348 | 0.804% | 181 | 2705 | 3495 | 4600 |
| J | 16.301 | 19.645 | 0.913% | 173 | 3135 | 3103 | 0 |
| B2 | 16.258 | 22.066 | 0.955% | 268 | 6391 | 292 | 780 |
| Q2 | 16.242 | 19.319 | 0.704% | 170 | 3844 | 188 | 292 |
| E2 | 16.286 | 19.723 | 1.062% | 375 | 4011 | 1986 | 92 |

The following conditions can overlap on late calls. Before runs from CAPTURE completion entry to first switch-in. After runs from there to poll return and includes exit. Runnable switch-outs use state R, explicit preemptions require R+. The last two columns give first switch-in coverage across all P pictures. Missing pairs stay missing.

| Arm | Before >0.5 ms | After >0.5 ms | Exit >0.5 ms | Runnable out | Explicit preempt | Late | Matched | All P |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 29 | 2 | 0 | 5 | 2 | 46 | 3776 | 3777 |
| S | 29 | 0 | 0 | 0 | 0 | 48 | 3841 | 3842 |
| E | 14 | 2 | 1 | 2 | 0 | 38 | 3821 | 3824 |
| Q | 11 | 1 | 1 | 1 | 0 | 30 | 3728 | 3730 |
| J | 11 | 1 | 1 | 1 | 0 | 35 | 3830 | 3834 |
| B2 | 19 | 0 | 0 | 2 | 1 | 36 | 3767 | 3770 |
| Q2 | 15 | 0 | 0 | 1 | 0 | 27 | 3835 | 3836 |
| E2 | 23 | 1 | 1 | 1 | 0 | 40 | 3764 | 3766 |

| Arm | Ready largest | IRQ return largest | Other largest | Slowest index | Largest extra | Stage ms | Wake to run ms |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| B | 32 | 8 | 6 | 1570 | ready | 7.160 | 7.083 |
| S | 30 | 10 | 8 | 3487 | ready | 5.083 | 5.041 |
| E | 22 | 7 | 9 | 1232 | ready | 2.799 | 2.726 |
| Q | 18 | 6 | 6 | 3738 | ready | 3.689 | 0.177 |
| J | 14 | 9 | 12 | 1417 | ready | 3.181 | 3.137 |
| B2 | 24 | 8 | 4 | 3235 | ready | 6.434 | 6.392 |
| Q2 | 17 | 6 | 4 | 3863 | ready | 3.888 | 3.846 |
| E2 | 26 | 8 | 6 | 2493 | ready | 3.648 | 3.598 |

Largest extra excludes the hardware command interval. Ready spans completion entry to poll return. OUTPUT completes first and can trigger an earlier wake. The first two pairs used a 1 µs lookback from CAPTURE entry in the compact timeline and missed some earlier wake events. The final pairs widened only the post-stream search window, preserving signed offsets. No changes to driver, engine, live sampling or tuning. Cross-arm comparisons use common CAPTURE entry and first switch-in boundaries. Detailed P1 and late traces search from OUTPUT completion entry throughout. Syscall tracing was disabled, so the driver ready marker does not identify the exact syscall exit.

## Browser, bandwidth and text

| Arm | Encode fps | Receive | Decode | Present | Path P95 ms | Browser drops | Freezes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 59.70 | 59.67 | 59.67 | 59.60 | 108.0 | 0 | 0 |
| S | 59.91 | 59.87 | 59.87 | 59.76 | 103.7 | 0 | 0 |
| E | 59.89 | 59.86 | 52.38 | 45.22 | 277.1 | 276 | 23 |
| Q | 59.83 | 59.79 | 40.89 | 25.56 | 364.6 | 744 | 50 |
| J | 59.80 | 59.76 | 59.76 | 59.69 | 116.0 | 0 | 0 |
| B2 | 59.81 | 59.78 | 59.78 | 59.69 | 111.5 | 0 | 0 |
| Q2 | 59.81 | 59.75 | 59.75 | 59.68 | 113.4 | 0 | 0 |
| E2 | 59.78 | 59.76 | 59.76 | 59.67 | 110.1 | 0 | 0 |

| Arm | Mean Mbps | Rolling 1 s peak | Offline text | Live text | PSNR dB | SSIM | Stripe / encoded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 2.742 | 4.373 | 85.525% | 84.504% | 28.327 | 0.95480 | 0/3814 |
| S | 2.760 | 4.402 | 85.392% | 84.393% | 28.322 | 0.95443 | 0/3880 |
| E | 3.020 | 4.593 | 85.716% | 84.555% | 28.415 | 0.95566 | 0/3876 |
| Q | 3.496 | 4.649 | 85.180% | 84.460% | 28.235 | 0.95355 | 0/3808 |
| J | 2.758 | 4.461 | 85.226% | 84.498% | 28.322 | 0.95340 | 0/3872 |
| B2 | 2.734 | 4.413 | 85.638% | 84.435% | 28.345 | 0.95489 | 0/3807 |
| Q2 | 2.774 | 4.477 | 85.516% | 84.552% | 28.327 | 0.95484 | 0/3874 |
| E2 | 2.751 | 4.367 | 85.459% | 84.195% | 28.348 | 0.95379 | 0/3803 |

| Arm | IDRs | Suppressed schedule | IDR Mbps | P Mbps | RTP queue drops | Packets lost | NACK | Offline n | Live n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 37 | 0 | 0.612 | 2.129 | 0 | 0 | 0 | 960 | 32 |
| S | 38 | 0 | 0.628 | 2.132 | 0 | 0 | 0 | 960 | 32 |
| E | 52 | 6 | 0.841 | 2.179 | 0 | 0 | 0 | 960 | 32 |
| Q | 78 | 16 | 1.263 | 2.234 | 0 | 0 | 0 | 1125 | 24 |
| J | 38 | 0 | 0.628 | 2.130 | 0 | 0 | 0 | 960 | 32 |
| B2 | 37 | 0 | 0.615 | 2.119 | 0 | 0 | 0 | 960 | 32 |
| Q2 | 38 | 0 | 0.628 | 2.145 | 0 | 0 | 0 | 960 | 32 |
| E2 | 37 | 0 | 0.615 | 2.136 | 0 | 0 | 0 | 960 | 31 |

E and Q initially received nearly 60 fps, but mean browser decoding reached 15.75 and 27.28 ms. Extra refreshes brought IDR counts to 52 and 78 and pushed mean bitrate above 3 Mbps. Reverse-order Q2 and E2 decoded in under 0.4 ms on average and presented 59.68 and 59.67 fps. The anomaly did not reproduce, so attributing it to a wait strategy would be unwarranted. Q and Q2 missed 30 and 27 calls and merit further evaluation. J saved only one miss versus B2 and missed more first pictures. Keep these options disabled by default.

Presentation uses presentedFrames deltas. Path P95 ends at clock-aligned expected display time, excluding panel response. Rates include all H.264 payload bytes without transport headers. Offline results use two Chrome decoding preferences for indices 720–2159, selecting P1–P60 after actual IDRs. Text is signed luma contrast retained over 6,302 reference edge pairs, not OCR accuracy. Live results use separate sparse aligned samples. The top-row brightness check targets the specific stripe symptom.

| Arm | Process CPU % | Peak RSS MiB | Max °C | Jitter buffer ms | Browser decode ms | Freeze total ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 126.1 | 61.6 | 54.0 | 15.49 | 0.37 | 0 |
| S | 125.9 | 62.2 | 55.0 | 17.28 | 0.39 | 0 |
| E | 126.2 | 61.9 | 55.0 | 16.96 | 15.75 | 6902 |
| Q | 126.0 | 62.4 | 56.0 | 22.28 | 27.28 | 17174 |
| J | 125.3 | 62.1 | 56.0 | 19.97 | 0.38 | 0 |
| B2 | 126.0 | 61.5 | 57.0 | 18.74 | 0.37 | 0 |
| Q2 | 125.0 | 61.7 | 56.0 | 21.06 | 0.38 | 0 |
| E2 | 126.0 | 61.5 | 57.0 | 15.18 | 0.36 | 0 |

## Runtime and recovery

| Arm | Start free KiB | Minimum free KiB | Traced peak KiB | Zero samples | Workspace release ms | Last release ms | End free KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 34660 | 3016 | 47016 | 0 | 78.3 | 124.5 | 43712 |
| S | 43836 | 3552 | 47016 | 0 | 71.1 | 94.7 | 45728 |
| E | 50456 | 4472 | 47016 | 0 | 80.8 | 128.3 | 48128 |
| Q | 48128 | 4600 | 47016 | 0 | 68.9 | 112.5 | 46264 |
| J | 50280 | 0 | 47016 | 11 | 79.7 | 117.7 | 42880 |
| B2 | 42880 | 780 | 47016 | 0 | 69.7 | 117.6 | 50248 |
| Q2 | 53200 | 292 | 47016 | 0 | 77.6 | 120.3 | 46444 |
| E2 | 46664 | 92 | 47016 | 0 | 70.0 | 137.3 | 40056 |

| Arm | Input | Encoded | Scheduler loss | Decode loss | Ready loss | RTP drops | Encoder errors | Retries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 3834 | 3814 | 12 | 2 | 6 | 0 | 0 | 0 |
| S | 3887 | 3880 | 3 | 3 | 1 | 0 | 0 | 0 |
| E | 3884 | 3876 | 5 | 0 | 3 | 0 | 0 | 0 |
| Q | 3820 | 3808 | 7 | 2 | 3 | 0 | 0 | 0 |
| J | 3886 | 3872 | 7 | 3 | 4 | 0 | 0 | 0 |
| B2 | 3820 | 3807 | 4 | 2 | 7 | 0 | 0 | 0 |
| Q2 | 3887 | 3874 | 5 | 3 | 5 | 0 | 0 | 0 |
| E2 | 3818 | 3803 | 7 | 2 | 6 | 0 | 0 | 0 |

J saw zero globally free CMA in 11 of 236 samples at 4 Hz, recovering to 42,880 KiB afterward. The ledger distinguishes global free space from actual allocations. Each arm matched all 26 allocations to releases. E and Q each recorded 11 CMA busy retries with no allocation failures. Those counters are separate from encoder retries and receiver drops. One CPU equals 100%. Order, receiver load, refresh requests and temperature can confound short runs. Small differences do not establish repeatable gains.
