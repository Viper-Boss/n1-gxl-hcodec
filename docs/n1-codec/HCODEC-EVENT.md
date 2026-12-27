# N1 GXL · Submission, background contention and event-driven deferral

[VB2 completion and software decoder readiness](HCODEC-HANDBACK.md)

[中文](HCODEC-EVENT.zh-CN.md) · [Kernel](hcodec-event/kernel.patch) · [Engine](hcodec-event/engine.patch) · [Harness](hcodec-event/lab.patch) · [Reproduce](hcodec-event/README.md) · [Full data](hcodec-event/summary.json)

**Keep event deferral experimental and disabled.** Of 22,700 P calls, 218 exceeded the full deadline. No command-to-IRQ interval exceeded 16.67 ms. NE missed 38/3,776 vs 29/3,781 and 28/3,780 in the two fixed controls. Every arm averaged under 3 Mbps.

![Submission and dispatch peaks, late P calls and Chrome presentation](hcodec-event/event.svg)

## Conditions

Phicomm N1, S905D/GXL, Linux 6.18.65-ophub, real VDEC, two CPU JPEG threads, HCODEC and LAN WebRTC to Windows Chrome. Twelve complex synthetic MJPEG 4:2:2 images repeated at 1080p60 for roughly a minute per arm. This isolates scheduling with repeatable input. HDMI capture, endurance and other clients remain untested here.

D uses the high priority workqueue and an encoder at nice −5 under normal scheduling, all four cores available. Q requests a 1 ms slice with readback at start and end. Joint CMA settings retain the 17 MiB workspace, early parent descriptor release and three shared slots. CAPTURE uses vmalloc. The RTP queue holds eight frames. Both ME thresholds stay at 320, P QP is capped at 50, P1 quantization ramps, luma correction and IDR lookahead stay off. R rate protection stays on. The browser requests zero extra buffering with internal jitter handling still active. Scheduled requests occur every 90 frames with additional mergeable requests every 12 in [2160,3600).

| Arm | SW nice | Deferral | Comparison |
|---|---:|---|---|
| R | 0 | None | Reference |
| SN | +3 | Fixed | [Previous policy](HCODEC-PHASE.md) |
| N | +3 | None | Only nice changes vs R |
| E | 0 | Event | Only deferral changes vs R |
| NE | +3 | Event | Joint, only wait type changes vs SN |
| SN2 | +3 | Fixed | Repeat control |

Before acquiring a shared surface, a new CPU job checks the age of the current encoding call. Only the [12.50,16.67) ms window permits one 180 µs request. SN sleeps. E and NE use a private futex. On return the encoder advances an epoch and wakes registered waiters without waiting on the JPEG threads. All arms share instrumentation and notifications. Registering before rechecking the frame and comparing the epoch during wait closes the lost-wakeup race. No retry after timeout or interruption. Actual resumption can be later than requested.

| Arm | Window | Waits | Woken | Timed out | Already done | Other | Sum ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 578 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 |
| SN | 598 | 597 | 0 | 0 | 0 | 0 | 168.699 | 1.799 |
| N | 539 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 |
| E | 575 | 575 | 129 | 442 | 4 | 0 | 139.621 | 1.305 |
| NE | 501 | 501 | 117 | 381 | 3 | 0 | 121.776 | 1.353 |
| SN2 | 584 | 584 | 0 | 0 | 0 | 0 | 167.933 | 2.412 |

E recorded 129 notifications, 442 timeouts and four already-completed races in 575 waits. NE had 117, 381 and three respectively in 501 waits. Only 246/1,076 waits returned on a wake. Wait expiry is separate from missing the full-frame deadline. Notification follows encoder call return, later than hardware IRQ.

## Full calls and playback

The call spans preparation, submission, hardware, notification, dequeue, copy and requeue. The primary cutoff is over 16.67 ms. Strict 60 uses 1/60 s. Hardware spans command to IRQ. P1 follows any actual IDR. Presentation uses presentedFrames deltas, with minima over five browser intervals.

| Arm | Miss rate | Late | All P | P95 ms | Peak ms | HW alone late | Exact 60 late |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 1.37% | 52 | 3788 | 16.403 | 20.737 | 0 | 53 |
| SN | 0.77% | 29 | 3781 | 16.349 | 20.160 | 0 | 31 |
| N | 0.74% | 28 | 3786 | 16.345 | 20.481 | 0 | 30 |
| E | 1.13% | 43 | 3789 | 16.349 | 20.825 | 0 | 43 |
| NE | 1.01% | 38 | 3776 | 16.378 | 20.133 | 0 | 40 |
| SN2 | 0.74% | 28 | 3780 | 16.357 | 19.010 | 0 | 28 |

| Arm | Start | Periodic | Other request | Scheduled | All P1 | Ordinary P | All P |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 1/1 | 0/2 | 1/20 | 0/17 | 2/40 | 50/3748 | 52/3788 |
| SN | 1/1 | 0/2 | 0/23 | 0/14 | 1/40 | 28/3741 | 29/3781 |
| N | 0/1 | 0/2 | 1/22 | 0/15 | 1/40 | 27/3746 | 28/3786 |
| E | 1/1 | 0/2 | 3/23 | 2/14 | 6/40 | 37/3749 | 43/3789 |
| NE | 0/1 | 0/2 | 2/22 | 0/15 | 2/40 | 36/3736 | 38/3776 |
| SN2 | 1/1 | 0/2 | 1/22 | 1/15 | 3/40 | 25/3740 | 28/3780 |

| Arm | P1 max ms | Ordinary max ms | Present fps | Min ~5 s fps | Path p95 ms | Live text | Mean Mbps |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 17.510 | 20.737 | 59.79 | 59.31 | 111.28 | 84.194% | 2.781 |
| SN | 16.711 | 20.160 | 59.73 | 59.41 | 110.87 | 84.695% | 2.775 |
| N | 16.827 | 20.481 | 59.66 | 58.99 | 112.36 | 84.352% | 2.783 |
| E | 19.467 | 20.825 | 59.76 | 59.28 | 120.41 | 84.413% | 2.772 |
| NE | 16.941 | 20.133 | 59.54 | 58.81 | 103.71 | 84.524% | 2.774 |
| SN2 | 16.906 | 19.010 | 59.62 | 58.61 | 110.58 | 84.536% | 2.767 |

The common encoded indices [720,3600) exclude startup. Source alignment can still differ with drops and IDRs. Sequential short runs cannot establish sustained performance.

| Arm | Aligned all P | P1 | Ordinary P | p95 ms | Peak ms |
|---|---:|---:|---:|---:|---:|
| R | 48/2845 | 1/35 | 47/2810 | 16.445 | 20.737 |
| SN | 21/2845 | 0/35 | 21/2810 | 16.373 | 20.160 |
| N | 26/2845 | 1/35 | 25/2810 | 16.375 | 19.986 |
| E | 39/2845 | 5/35 | 34/2810 | 16.380 | 20.535 |
| NE | 28/2845 | 2/35 | 26/2810 | 16.394 | 20.133 |
| SN2 | 25/2845 | 2/35 | 23/2810 | 16.383 | 19.010 |

N had 24 fewer misses than R and E had nine fewer. NE had ten more than N at the same nice setting. NE had the lowest path P95 at 103.71 ms but also the lowest mean presentation rate. Over common indices SN and SN2 missed 21 and 25 respectively, compared with 28 for NE. No arm met every full-call deadline.

## QBUF, M2M and worker dispatch

There is only one in-flight OUTPUT in the lab. From userspace QBUF, measure driver entry, then the VB2 buf_queue callback, then return from v4l2_m2m_buf_queue. Two overlapping paths follow.

- M2M runs from ready to the device_run marker before queue_work, including remaining VB2 work. Dispatch includes enqueue and runs until venc_work entry. Worker to core uses a microsecond-resolution kprobe.
- The ioctl tail from ready through driver return includes M2M work. Exit ends in userspace. Early counts workers entering before userspace return. Never add the two paths. Every P frame is checked for duration consistency. Exit includes tracing overhead.

Values below show P95 / maximum in µs.

| Arm | Entry | To VB2 callback | Ready list | M2M | Dispatch | Worker to core |
|---|---:|---:|---:|---:|---:|---:|
| R | 29.3/3381.0 | 23.3/295.1 | 1.2/65.5 | 7.3/95.5 | 133.8/429.0 | 14.2/88.0 |
| SN | 29.2/401.0 | 23.8/334.0 | 1.3/100.0 | 7.3/89.1 | 138.6/364.5 | 14.3/97.6 |
| N | 30.2/722.8 | 23.9/272.9 | 1.2/37.0 | 7.3/97.5 | 136.9/3656.0 | 15.2/160.1 |
| E | 29.3/1975.6 | 23.2/398.6 | 1.3/88.0 | 7.2/85.9 | 139.6/2807.5 | 14.5/92.4 |
| NE | 30.6/526.6 | 23.0/253.9 | 1.3/81.9 | 7.6/126.3 | 139.0/465.6 | 15.5/96.5 |
| SN2 | 29.4/468.6 | 24.2/336.7 | 1.3/75.0 | 7.3/92.0 | 138.7/609.4 | 14.6/87.5 |

| Arm | QBUF | Ready to ioctl return | Exit | Submit to worker | Early | QBUF >500 µs | Dispatch >500 µs |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 706.4/5252.3 | 47.4/340.8 | 626.3/5195.8 | 188.7/3468.3 | 2950 | 450 | 0 |
| SN | 720.7/4775.6 | 45.8/226.7 | 647.7/4729.5 | 195.8/510.5 | 2767 | 426 | 0 |
| N | 726.7/5574.4 | 46.5/172.9 | 649.8/5511.3 | 191.5/3690.9 | 2781 | 455 | 1 |
| E | 732.0/4365.7 | 47.3/248.1 | 655.3/4299.4 | 194.0/2841.5 | 2830 | 458 | 1 |
| NE | 693.5/4585.2 | 46.9/208.4 | 624.0/4522.9 | 195.8/719.0 | 2780 | 442 | 0 |
| SN2 | 713.3/5415.2 | 46.4/240.8 | 641.0/5355.7 | 194.8/696.5 | 2762 | 431 | 2 |

Among already late P calls, count each segment over 500 µs. The last two columns independently subtract overlapping intervals as a sensitivity check. They cannot predict a speedup.

| Arm | Late P | QBUF | M2M | Dispatch | To worker | Still late less time to worker | Still late less QBUF |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 52 | 13 | 0 | 0 | 2 | 32 | 26 |
| SN | 29 | 5 | 0 | 0 | 1 | 19 | 14 |
| N | 28 | 9 | 0 | 1 | 2 | 16 | 10 |
| E | 43 | 7 | 0 | 1 | 2 | 19 | 18 |
| NE | 38 | 11 | 0 | 0 | 1 | 25 | 16 |
| SN2 | 28 | 7 | 0 | 1 | 1 | 14 | 8 |

Each column shows the worst frame index / stage ms / same full call ms.

| Arm | QBUF | M2M | Dispatch | To worker |
|---|---:|---:|---:|---:|
| R | 3493 / 5.252 / 17.711 | 790 / 0.095 / 16.150 | 544 / 0.429 / 15.991 | 1398 / 3.468 / 20.737 |
| SN | 1650 / 4.776 / 16.433 | 972 / 0.089 / 16.289 | 498 / 0.364 / 15.617 | 1 / 0.510 / 16.711 |
| N | 2184 / 5.574 / 15.808 | 930 / 0.098 / 16.227 | 3154 / 3.656 / 19.642 | 3154 / 3.691 / 19.642 |
| E | 2631 / 4.366 / 16.068 | 882 / 0.086 / 16.466 | 2558 / 2.808 / 18.787 | 2558 / 2.841 / 18.787 |
| NE | 2918 / 4.585 / 15.547 | 3109 / 0.126 / 15.643 | 3024 / 0.466 / 16.546 | 3701 / 0.719 / 16.974 |
| SN2 | 2936 / 5.415 / 16.277 | 3026 / 0.092 / 15.669 | 3054 / 0.609 / 16.079 | 3054 / 0.697 / 16.079 |

Slow QBUF exceeds 500 µs. Early means the worker entered before QBUF returned. Also slow start counts those same calls with over 500 µs from submission to worker. The two counts can overlap.

| Arm | Slow QBUF | Early | Also slow start | Slow QBUF in late calls | Early | Also slow start |
|---|---:|---:|---:|---:|---:|---:|
| R | 450 | 450 | 2 | 13 | 13 | 2 |
| SN | 426 | 426 | 0 | 5 | 5 | 0 |
| N | 455 | 454 | 1 | 9 | 8 | 1 |
| E | 458 | 458 | 1 | 7 | 7 | 1 |
| NE | 442 | 441 | 1 | 11 | 10 | 1 |
| SN2 | 431 | 431 | 2 | 7 | 7 | 1 |

Workers started early in 2,660 of 2,662 slow QBUF calls. Only seven also had a slow start. QBUF peaked at 5.574 ms, exit at 5.511 ms and M2M at 0.126 ms. Dispatch peaked at 3.656 ms. Four exceeded 0.5 ms and three of those missed the full deadline. Even subtracting submission through worker entry leaves 125 misses. Among 218 late calls the largest non-hardware interval was completion to poll return in 100, IRQ to encoder return in 67 and dispatch in ten. Next separate notification, runnable wait and poll processing.

## Background contexts during the wake wait

For missed P calls, sum ms between first encoder wake and first switch-in. Require the same CPU, complete coverage, duration conservation and agreement with independent scheduling events within 25 µs. Hard IRQ and softirq take precedence. Each following table splits the preceding last column. Only tasks outside the earlier prefix classes are split by PID namespace depth and thread-group leadership. Nested namespaces are a proxy. Host-PID containers can appear in the host buckets. No names, PIDs or container paths are retained.

| Arm | Paired | SW JPEG | VDEC thread | Engine rest | Controller | Other Python | SSH | Other tasks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 48 | 0.919 | 0.000 | 0.527 | 0.232 | 0.531 | 1.299 | 13.535 |
| SN | 27 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.443 | 7.722 |
| N | 24 | 3.340 | 0.000 | 1.233 | 0.000 | 0.239 | 0.000 | 4.820 |
| E | 42 | 2.035 | 0.000 | 2.271 | 1.322 | 0.000 | 0.000 | 13.095 |
| NE | 36 | 1.222 | 0.000 | 0.263 | 0.000 | 0.000 | 0.000 | 7.685 |
| SN2 | 26 | 0.587 | 0.000 | 0.000 | 1.570 | 0.000 | 0.000 | 3.734 |

| Arm | Paired | Runtime | Services | Monitoring | Network | Storage | Unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 48 | 1.065 | 1.312 | 0.000 | 0.000 | 0.000 | 11.158 |
| SN | 27 | 0.050 | 0.000 | 0.000 | 0.000 | 0.000 | 7.671 |
| N | 24 | 0.294 | 0.628 | 0.000 | 0.049 | 0.000 | 3.849 |
| E | 42 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 13.095 |
| NE | 36 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 7.685 |
| SN2 | 26 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 3.734 |

| Arm | Paired | Nested leader | Nested thread | Host leader | Host thread | Unknown |
|---|---:|---:|---:|---:|---:|---:|
| R | 48 | 0.000 | 4.238 | 4.843 | 2.077 | 0.000 |
| SN | 27 | 0.000 | 1.409 | 3.359 | 2.903 | 0.000 |
| N | 24 | 0.000 | 1.246 | 1.743 | 0.860 | 0.000 |
| E | 42 | 0.000 | 2.381 | 10.011 | 0.703 | 0.000 |
| NE | 36 | 0.000 | 0.737 | 5.633 | 1.315 | 0.000 |
| SN2 | 26 | 0.000 | 0.503 | 3.155 | 0.076 | 0.000 |

203 of 218 misses were paired. Of 47.193 ms previously unclassified by the prefix scheme, host leaders accounted for 28.745 ms, other host threads 7.934 ms and nested nonleaders 10.514 ms. Host categories contributed about 77.7%. CPU JPEG separately accounted for 8.103 ms. These overlaps identify execution contexts during the wait. They cannot name a service or establish recoverable latency.

## Quality, bitrate and latency

Text retention measures signed contrast over 6,302 edge pairs. P1–60 uses both Chrome decode preferences in the earlier window. Live values use sparse aligned samples. Top detection covers the known bright stripe. H.264 rates exclude transport headers.

| Arm | Mean Mbps | Peak 1 s | P1–60 text | Live text | PSNR dB | SSIM | Bright top / frames |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 2.781 | 4.422 | 85.081% | 84.194% | 28.284 | 0.95356 | 0/3828 |
| SN | 2.775 | 4.367 | 85.511% | 84.695% | 28.345 | 0.95469 | 0/3821 |
| N | 2.783 | 4.371 | 85.216% | 84.352% | 28.321 | 0.95364 | 0/3826 |
| E | 2.772 | 4.442 | 85.478% | 84.413% | 28.321 | 0.95436 | 0/3829 |
| NE | 2.774 | 4.456 | 85.864% | 84.524% | 28.462 | 0.95618 | 0/3816 |
| SN2 | 2.767 | 4.439 | 85.316% | 84.536% | 28.318 | 0.95393 | 0/3820 |

Continuous FFmpeg replay uses two 1,440-frame windows including IDRs. Counts below 85% cover the stress window only.

| Arm | Pre text | Burst text | Burst P | Burst IDR | Frames below 85% | Burst PSNR | Burst SSIM |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 85.24% | 85.19% | 85.19% | 85.33% | 513 | 28.297 | 0.95419 |
| SN | 85.66% | 85.36% | 85.36% | 85.34% | 575 | 28.359 | 0.95443 |
| N | 85.38% | 85.50% | 85.50% | 85.48% | 393 | 28.357 | 0.95500 |
| E | 85.63% | 85.17% | 85.16% | 85.27% | 653 | 28.301 | 0.95397 |
| NE | 86.05% | 84.99% | 84.99% | 85.20% | 764 | 28.287 | 0.95370 |
| SN2 | 85.47% | 85.42% | 85.42% | 85.62% | 293 | 28.337 | 0.95535 |

| Arm | Injected | Max gate ms | Pre Mbps | Burst IDRs | IDR Mbps | Burst Mbps | Burst late P |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 120 | 1500 | 2.738 | 19 | 0.809 | 2.848 | 22/1421 |
| SN | 120 | 1500 | 2.742 | 19 | 0.807 | 2.846 | 9/1421 |
| N | 120 | 1500 | 2.748 | 19 | 0.805 | 2.825 | 10/1421 |
| E | 120 | 1500 | 2.732 | 19 | 0.807 | 2.827 | 18/1421 |
| NE | 120 | 1500 | 2.741 | 19 | 0.806 | 2.835 | 19/1421 |
| SN2 | 120 | 1500 | 2.726 | 19 | 0.809 | 2.831 | 9/1421 |

The path ends at clock-aligned expected presentation and excludes panel response time.

| Arm | Encode fps | Receive | Decode | Present | Path P95 ms | Dropped | Freezes |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 59.92 | 59.90 | 59.90 | 59.79 | 111.3 | 0 | 0 |
| SN | 59.84 | 59.82 | 59.82 | 59.73 | 110.9 | 0 | 0 |
| N | 59.77 | 59.73 | 59.71 | 59.66 | 112.4 | 0 | 0 |
| E | 59.89 | 59.88 | 59.88 | 59.76 | 120.4 | 0 | 0 |
| NE | 59.70 | 59.68 | 59.66 | 59.54 | 103.7 | 0 | 0 |
| SN2 | 59.78 | 59.75 | 59.76 | 59.62 | 110.6 | 0 | 0 |

| Arm | Receive Mbps | Sync half ms | Samples | Path p50 ms | Path p95 ms | NACK | Lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 2.754 | 6.05 | 59 | 97.77 | 111.28 | 0 | 0 |
| SN | 2.752 | 5.85 | 59 | 97.50 | 110.87 | 0 | 0 |
| N | 2.757 | 5.85 | 59 | 99.39 | 112.36 | 0 | 0 |
| E | 2.740 | 5.90 | 59 | 98.14 | 120.41 | 0 | 0 |
| NE | 2.748 | 5.90 | 59 | 97.51 | 103.71 | 0 | 0 |
| SN2 | 2.746 | 6.00 | 58 | 97.47 | 110.58 | 0 | 0 |

Early P1–60 averages all exceeded 85%. NE averaged 84.99% under refresh pressure with 764/1,440 pictures below 85%. Live samples ranged from 84.194% to 84.695%. Stable 85% retention remains unproven. The known top stripe was absent. Average payload met budget while rolling one-second peaks reached 4.367–4.456 Mbps. Chrome reported no dropped frames or freezes. The highest presentation average was 59.79 fps and every minimum window fell below 60 fps.

## CMA and restoration

100% process CPU denotes one core. Global CMA headroom is sampled in KiB. Peak allocation comes from the session ledger.

| Arm | Process CPU % | Peak RSS MiB | Max °C | Jitter buffer ms | Decode ms | Freeze ms |
|---|---:|---:|---:|---:|---:|---:|
| R | 125.5 | 61.6 | 49.0 | 15.66 | 0.29 | 0 |
| SN | 126.6 | 62.2 | 51.0 | 18.96 | 0.28 | 0 |
| N | 126.0 | 61.8 | 52.0 | 17.54 | 0.31 | 0 |
| E | 126.7 | 62.0 | 52.0 | 20.21 | 0.27 | 0 |
| NE | 126.0 | 62.0 | 53.0 | 18.93 | 0.26 | 0 |
| SN2 | 126.6 | 62.2 | 54.0 | 17.01 | 0.27 | 0 |

| Arm | Start free | Min free | Peak allocated | Zero samples | Workspace ms | All released ms | Final free |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 100616 | 53828 | 47016 | 0 | 68.5 | 107.7 | 98752 |
| SN | 99372 | 53716 | 47016 | 0 | 67.8 | 157.5 | 94268 |
| N | 100416 | 53844 | 47016 | 0 | 80.4 | 160.4 | 93776 |
| E | 95140 | 53852 | 47016 | 0 | 65.6 | 109.9 | 85668 |
| NE | 99856 | 52776 | 47016 | 0 | 69.2 | 126.8 | 82188 |
| SN2 | 82436 | 33576 | 47016 | 0 | 69.7 | 153.1 | 62536 |

The final two columns count late calls where completion to poll return or IRQ to encoder return was the largest non-hardware stage. Scheduler and ready-queue drops happen before browser reception.

| Arm | Encoded | Schedule drop | Decode drop | Ready drop | RTP drop | Errors | Retry | To poll | IRQ return |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 3828 | 2 | 0 | 4 | 0 | 0 | 0 | 28 | 16 |
| SN | 3821 | 5 | 1 | 5 | 0 | 0 | 0 | 14 | 10 |
| N | 3826 | 5 | 2 | 9 | 0 | 0 | 0 | 14 | 5 |
| E | 3829 | 2 | 2 | 4 | 0 | 0 | 0 | 16 | 16 |
| NE | 3816 | 10 | 1 | 9 | 0 | 0 | 0 | 14 | 12 |
| SN2 | 3820 | 6 | 2 | 7 | 0 | 0 | 0 | 14 | 8 |

All 26 allocations per arm matched releases, peaking at 47,016 KiB with no busy retries or allocation failures. The global sampled minimum was 33,576 KiB. A post-cleanup /proc/meminfo snapshot showed 74,544 KiB. Headroom varies and cannot be guaranteed. Two early attempts lost viewer reports, rolled back automatically and were excluded. Signaling then used a separate SSH loopback forward after continuous preflight. All three valid pairs ran under a 180 s limit each, restored stock drivers and MJPEG 1080p30 and logged no kernel warnings. OneKVM 0.2.9 stayed unchanged with no restart. The forward and temporary directories were removed.
