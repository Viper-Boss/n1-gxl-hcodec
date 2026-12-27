# N1 GXL · Buffer completion to poll return

[中文](HCODEC-HANDBACK.zh-CN.md) · [Kernel](hcodec-handback/kernel.patch) · [Engine](hcodec-handback/engine.patch) · [Harness](hcodec-handback/lab.patch) · [Offline checks](hcodec-handback/README.md) · [Summary](hcodec-handback/summary.json)

**Keep N as a control for further testing. Do not deploy direct observation yet.** Among 22,661 P calls, 272 missed the full deadline. Every hardware command-to-IRQ interval was within budget. N had the fewest misses (33/3,722) and was the only arm with zero late P1 calls. One run cannot establish repeatability or endurance.

![Completion latency, runnable wait, late P calls and presentation](hcodec-handback/handback.svg)

## Setup and controls

Phicomm N1, S905D/GXL, Linux 6.18.65-ophub. Twelve complex synthetic MJPEG 4:2:2 frames repeated at 1080p60 through real VDEC, two software JPEG threads and HCODEC, then LAN WebRTC to isolated Windows Chrome. Each arm ran roughly a minute. Scheduling and drops can change frame alignment. HDMI capture and endurance remain untested here.

D uses a high-priority workqueue and a nice −5 encoder under ordinary scheduling with four cores available and no pinning. Q requests a 1 ms slice checked at both ends. The combined CMA changes include a 17 MiB workspace, early parent descriptor release and three shared slots. CAPTURE uses vmalloc. The RTP queue holds eight frames. Both ME thresholds stay at 320, P QP caps at 50, P1 ramp stays on, IDR lookahead and luma correction stay off. R adaptive bitrate protection stays active with zero extra browser buffer target. In addition to scheduled refresh every 90 frames, one mergeable request is injected every 12 frames in [2160,3600).

| Arm | Software nice | Deferral | Comparison |
|---|---:|---|---|
| R | 0 | None | Reference |
| N | +3 | None | Priority alone vs R |
| SN | +3 | Fixed sleep | Fixed wait alone vs N |
| NE | +3 | Futex after encoder call return | [Previous candidate](HCODEC-EVENT.md) |
| V | 0 | Observe CAPTURE | Readiness alone vs R |
| VN | +3 | Observe CAPTURE | Joint, priority alone vs V, notification path vs NE |

A software worker checks only once before taking a shared surface. An encode age in [12.50,16.67) ms permits one 180 µs request. V and VN use ppoll(POLLIN) on duplicate descriptors of the same V4L2 file. Only the submitter dequeues and contributes encoder poll traces. The observer consumes no buffer. If dequeue wins the race the observer can still time out. Preemption, timer behavior and scheduling can delay resumption. NE counts successful futex returns. V and VN count readable returns. Neither directly measures time saved.

| Arm | Window hits | Waits | Ready or wake | Expired | Races | Other | Sum ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 553 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 |
| N | 514 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 |
| SN | 603 | 603 | 0 | 0 | 0 | 0 | 175.465 | 1.990 |
| NE | 587 | 586 | 147 | 435 | 4 | 0 | 140.250 | 3.250 |
| V | 569 | 569 | 139 | 415 | 0 | 15 | 127.755 | 2.080 |
| VN | 573 | 573 | 145 | 409 | 0 | 19 | 126.359 | 1.875 |

V and VN together saw 284 readable returns, 824 expirations and 34 other results in 1,142 requests. The last bucket can include syscall failure, interruption, non-readable events or error flags. The counters cannot distinguish them. These 34 are neither confirmed notifications nor proof of an encoding failure. A follow-up should separate errno and revents classes.

## Full-frame budget

Late means over 16.67 ms including submission, hardware, notification, dequeue, copy and requeue. Hardware spans command to IRQ. P1 follows any actual IDR. The aligned section uses encoded indices [720,3600) to exclude startup.

| Arm | Late/P | Miss rate | P95 ms | Peak ms | HW late | Late/P1 | P1 peak ms | Aligned late/P |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 56/3785 | 1.480% | 16.385 | 20.220 | 0 | 2/41 | 16.798 | 43/2844 |
| N | 33/3722 | 0.887% | 16.382 | 18.804 | 0 | 0/40 | 16.583 | 29/2845 |
| SN | 39/3785 | 1.030% | 16.362 | 19.768 | 0 | 2/40 | 17.380 | 31/2845 |
| NE | 55/3793 | 1.450% | 16.391 | 19.808 | 0 | 5/40 | 19.728 | 48/2845 |
| V | 46/3787 | 1.215% | 16.342 | 22.969 | 0 | 5/40 | 19.721 | 41/2845 |
| VN | 43/3789 | 1.135% | 16.417 | 20.660 | 0 | 3/40 | 16.970 | 40/2845 |

| Arm | All ordinary P | Aligned P1 | Aligned ordinary | Aligned P95 ms | Aligned peak ms |
|---|---:|---:|---:|---:|---:|
| R | 54/3744 | 2/36 | 41/2808 | 16.402 | 19.694 |
| N | 33/3682 | 0/35 | 29/2810 | 16.403 | 18.804 |
| SN | 37/3745 | 1/35 | 30/2810 | 16.382 | 19.768 |
| NE | 50/3753 | 4/35 | 44/2810 | 16.420 | 19.808 |
| V | 41/3747 | 5/35 | 36/2810 | 16.389 | 22.969 |
| VN | 40/3749 | 3/35 | 37/2810 | 16.451 | 20.660 |

V had ten fewer misses than R but raised the peak from 20.220 to 22.969 ms. VN missed 12 fewer than NE, ten more than N and four more than SN. Aligned misses were 29 for N and 40 for VN. All 40 P1 calls in N met the deadline while 33 ordinary P calls missed it. Background load can drift across sequential runs.

## VB2 completion through userspace

Time zero is entry into CAPTURE buffer completion. Record OUTPUT completion, sched_waking, sched_wakeup, first switch-in, final ready poll callback entry, readiness check, diagnostic markers and userspace return. OUTPUT may trigger an earlier wake so the trigger offset can be negative. VB2 completion can overlap wake processing. Marker time includes instrumentation, with the final probe still in exit. Only ordered chains enter the complete breakdown. Missing values stay missing.

P95 / maximum in µs over P frames. Early means first sched_wakeup before CAPTURE completion entry.

| Arm | Ordered | Early wake | OUTPUT done | CAPTURE done | Completion to poll | Wake to enqueue | Run wait |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 3783 | 2664 | 32.3/166.4 | 1.9/99.1 | 176.8/3252.0 | 29.0/65.0 | 80.0/3169.0 |
| N | 3721 | 2633 | 32.2/130.3 | 2.0/70.3 | 171.0/1649.1 | 29.0/60.0 | 74.0/1555.0 |
| SN | 3783 | 2671 | 31.8/188.2 | 1.9/78.1 | 171.1/3247.4 | 29.0/69.0 | 76.0/3163.0 |
| NE | 3792 | 2737 | 32.8/285.5 | 2.0/36.5 | 181.3/4116.3 | 29.0/63.0 | 82.0/3000.0 |
| V | 3784 | 2663 | 31.0/189.0 | 1.9/75.6 | 179.8/7282.8 | 29.0/55.0 | 80.0/7204.0 |
| VN | 3785 | 2693 | 33.0/222.3 | 2.0/57.1 | 181.2/3377.5 | 29.0/57.0 | 81.0/3295.0 |

| Arm | Run to poll callback | Recheck | Markers | Exit | Wait >500 µs | Full >500 µs |
|---|---:|---:|---:|---:|---:|---:|
| R | 18.7/201.5 | 3.7/78.7 | 49.5/170.1 | 29.9/679.2 | 28 | 35 |
| N | 19.3/228.0 | 3.7/60.2 | 50.1/217.2 | 28.8/340.2 | 9 | 9 |
| SN | 19.5/136.3 | 3.6/94.2 | 48.3/200.3 | 29.0/1690.0 | 18 | 23 |
| NE | 19.9/702.1 | 3.7/285.0 | 50.5/203.3 | 29.7/4035.8 | 20 | 27 |
| V | 19.0/199.0 | 3.7/282.4 | 48.6/242.9 | 29.4/1391.2 | 21 | 28 |
| VN | 19.9/119.5 | 3.8/157.6 | 51.3/198.0 | 30.0/1457.2 | 16 | 20 |

Among late P calls, the last seven columns of the first table count the longest interval within the completion-to-poll path. The middle four columns of the next table count the largest non-hardware stage of the entire call. These scopes differ.

| Arm | Late | Ordered | Early | Trigger | Enqueue | Run wait | Resume | Recheck | Markers | Exit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 56 | 56 | 49 | 0 | 0 | 45 | 1 | 0 | 6 | 4 |
| N | 33 | 33 | 30 | 0 | 0 | 27 | 0 | 0 | 6 | 0 |
| SN | 39 | 37 | 34 | 0 | 0 | 29 | 1 | 0 | 4 | 3 |
| NE | 55 | 55 | 49 | 0 | 0 | 40 | 1 | 1 | 6 | 7 |
| V | 46 | 46 | 35 | 0 | 3 | 34 | 0 | 0 | 6 | 3 |
| VN | 43 | 43 | 36 | 0 | 0 | 32 | 1 | 1 | 5 | 4 |

| Arm | Wait >0.5 ms | Full >0.5 ms | Completion to poll | IRQ return | Dispatch | Submission | Full peak ms | Wait peak ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 25 | 28 | 34 | 10 | 1 | 3 | 3.252 | 3.169 |
| N | 7 | 7 | 12 | 13 | 1 | 3 | 1.649 | 1.555 |
| SN | 11 | 14 | 17 | 11 | 1 | 5 | 3.247 | 3.163 |
| NE | 16 | 22 | 33 | 12 | 0 | 3 | 4.116 | 3.000 |
| V | 16 | 19 | 23 | 13 | 3 | 2 | 7.283 | 7.204 |
| VN | 11 | 13 | 21 | 12 | 5 | 1 | 3.378 | 3.295 |

Of 272 late calls, 270 had ordered chains and 207 of those spent the largest completion-to-poll interval waiting for CPU. For the whole call, completion to poll led non-hardware stages in 140 cases and IRQ to encoder return in 71. In 233 late calls the thread was already runnable before CAPTURE completion entry.

**V frame 2186 was the peak, an ordinary P.** The full call took 22.969 ms. Hardware took 15.164 ms. Completion to userspace took 7.283 ms with 7.204 ms of runnable wait. The final readiness recheck took just 3.917 µs. Subtracting only the paired first run wait overlapping the period after CAPTURE completion entry and keeping unpaired calls unchanged still leaves 158 misses. This is arithmetic sensitivity, not a predicted speedup.

## Anonymous service categories

Only paired late first-wake waits on the same CPU with independent scheduler agreement within 25 µs are included. After interrupts, softirqs, kernel workers, test processes and known prefixes, remaining host PID namespace tasks are matched by exact cgroup v2 membership. Each load snapshots up to 128 populated direct system.slice services into four classes by prefix. Names, PIDs and cgroup identifiers stay out of exported records. New, transient, descendant and other scopes can remain unmatched. Container runtime and container contents are distinct. Totals in ms with CPU JPEG counted separately.

| Arm | Paired | Mapped | OS & monitors | Network & remote | Media & runtimes | Other services | Unmatched | SW JPEG separately |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 54 | 38 | 0.457 | 0.000 | 0.000 | 18.708 | 0.000 | 5.690 |
| N | 32 | 38 | 0.000 | 0.000 | 0.000 | 2.566 | 0.000 | 1.219 |
| SN | 36 | 38 | 0.000 | 0.000 | 0.000 | 6.521 | 0.000 | 3.962 |
| NE | 52 | 38 | 0.000 | 0.000 | 0.000 | 13.704 | 0.000 | 1.127 |
| V | 41 | 38 | 0.000 | 0.000 | 0.000 | 19.785 | 0.000 | 0.277 |
| VN | 43 | 38 | 0.000 | 0.000 | 0.000 | 12.174 | 0.000 | 0.000 |

258 late calls had valid attribution. Residual host contexts accounted for 73.914 ms including 0.457 ms of OS and monitoring activity and 73.457 ms in other services. Other services appeared in 66 late waits, including 6.967 ms on V frame 2186. Separately, CPU JPEG occupied 12.275 ms across ten late waits. No individual service is identified. Per-run anonymous service indices could distinguish one frequent contributor from competition across multiple services without stopping them.

## Browser, quality and bitrate

Presentation uses presentedFrames deltas with minimum windows across five sample intervals. Latency ends at clock-aligned expected display and excludes panel response. Text is signed contrast retention over 6,302 edge pairs. Separate sparse live samples, early P1–60 with both Chrome decode preferences and continuous FFmpeg replay of 1,440 stress frames. Stripe detection covers the known bright top symptom. H.264 payload is in Mbps excluding transport headers.

| Arm | Encode | Receive | Decode | Present | Min ~5 s | P50 ms | P95 ms | Dropped | Freezes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 59.72 | 59.79 | 59.79 | 59.76 | 59.26 | 100.81 | 109.70 | 0 | 0 |
| N | 59.82 | 59.81 | 59.81 | 59.66 | 58.94 | 96.59 | 113.08 | 0 | 0 |
| SN | 59.86 | 59.87 | 59.87 | 59.75 | 58.93 | 99.78 | 114.82 | 0 | 0 |
| NE | 59.80 | 59.80 | 59.80 | 59.61 | 59.04 | 94.92 | 110.10 | 0 | 0 |
| V | 59.80 | 59.76 | 59.76 | 59.67 | 59.12 | 109.83 | 118.06 | 0 | 0 |
| VN | 59.80 | 59.76 | 59.76 | 59.69 | 58.86 | 99.02 | 111.37 | 0 | 0 |

| Arm | Live text | P1–60 text | Stress text | Below 85% | Stress PSNR dB | Stress SSIM | Stripe/total |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 84.071% | 85.253% | 85.347% | 597 | 28.314 | 0.95431 | 0/3826 |
| N | 84.428% | 85.369% | 85.172% | 671 | 28.295 | 0.95395 | 0/3762 |
| SN | 84.747% | 85.442% | 85.114% | 672 | 28.300 | 0.95400 | 0/3825 |
| NE | 84.492% | 85.467% | 85.261% | 507 | 28.274 | 0.95399 | 0/3833 |
| V | 84.524% | 85.427% | 85.416% | 478 | 28.330 | 0.95415 | 0/3827 |
| VN | 84.265% | 85.206% | 85.083% | 672 | 28.241 | 0.95258 | 0/3829 |

| Arm | Mean | Stress | Rolling 1 s peak | Received | Scheduler drops | Decode drops | Ready drops | RTP drops | Errors | Retry |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 2.778 | 2.868 | 4.378 | 2.755 | 9 | 1 | 9 | 0 | 0 | 0 |
| N | 2.778 | 2.821 | 4.518 | 2.757 | 5 | 2 | 5 | 0 | 0 | 0 |
| SN | 2.778 | 2.848 | 4.494 | 2.751 | 6 | 0 | 4 | 0 | 0 | 0 |
| NE | 2.779 | 2.821 | 4.403 | 2.751 | 8 | 0 | 6 | 0 | 0 | 0 |
| V | 2.776 | 2.832 | 4.435 | 2.755 | 6 | 0 | 8 | 0 | 0 | 0 |
| VN | 2.777 | 2.836 | 4.314 | 2.763 | 8 | 1 | 5 | 0 | 0 | 0 |

Mean payload ranged from 2.776 to 2.779 Mbps with rolling one-second peaks of 4.314–4.518 Mbps. Stress text averaged 85.083–85.416%, yet 671/1,440 N frames fell below 85% and live samples reached only 84.071–84.747%. The known bright stripe was absent. Chrome reported zero dropped frames and freezes with presentation means of 59.61–59.76 fps. Pre-encode drops remained in every arm. Neither stable text retention nor sustained 60 fps was demonstrated.

## Resources and recovery

100% process CPU denotes one core. CMA is in KiB. Global headroom is sampled. Allocations are paired with releases. The temporary build archive and directory were removed after the first pair so initial memory conditions vary.

| Arm | Process CPU % | RSS peak MiB | Max °C | Jitter buffer ms | Decode ms | Packets lost | NACK |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 125.13 | 61.39 | 54.0 | 20.54 | 0.33 | 0 | 0 |
| N | 125.19 | 62.36 | 55.0 | 19.16 | 0.33 | 0 | 0 |
| SN | 126.39 | 61.83 | 56.0 | 21.92 | 0.30 | 0 | 0 |
| NE | 126.26 | 62.19 | 56.0 | 15.95 | 0.30 | 0 | 0 |
| V | 126.92 | 62.59 | 57.0 | 25.09 | 0.58 | 0 | 0 |
| VN | 126.01 | 61.52 | 58.0 | 18.70 | 0.45 | 0 | 0 |

| Arm | Before | Minimum | Zero samples | Allocated peak | Count | Busy retries | Release ms | After |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 10856 | 472 | 0 | 47016 | 26 | 0 | 114.78 | 44768 |
| N | 45600 | 496 | 0 | 47016 | 26 | 0 | 169.01 | 43448 |
| SN | 74328 | 896 | 0 | 47016 | 26 | 0 | 125.89 | 44188 |
| NE | 49396 | 3272 | 0 | 47016 | 26 | 0 | 131.15 | 49664 |
| V | 52464 | 5536 | 0 | 47016 | 26 | 0 | 152.63 | 48812 |
| VN | 49756 | 5680 | 0 | 47016 | 26 | 0 | 116.09 | 49164 |

All 26 allocations per arm were released, with a 47,016 KiB peak and no busy retries or allocation failures. The global minimum was only 472 KiB. A post-cleanup sample read 71,604 KiB. Continue monitoring headroom. The three pairs took approximately 164.5, 164.2 and 164.5 seconds under a 180-second limit each. Each restored stock drivers and MJPEG 1080p30 without kernel warnings. OneKVM 0.2.9 stayed unchanged with no restart. Temporary forwarding and test directories were removed. The build passed MODPOST with existing missing-prototype warnings in encoder.c.
