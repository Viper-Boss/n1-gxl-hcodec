# N1 GXL · P1 protection, adaptive deferral and OUTPUT dequeue

[QBUF timing and event deferral](HCODEC-EVENT.md)

[中文](HCODEC-PHASE.zh-CN.md) · [Kernel timing](hcodec-phase/kernel.patch) · [Candidates](hcodec-phase/engine.patch) · [Harness](hcodec-phase/lab.patch) · [Review](hcodec-phase/README.md) · [Metrics](hcodec-phase/summary.json)

**The joint target remains open. Keep both changes experimental.** P had the fewest misses (21/3,783) but still missed the startup P1. PA missed 41/3,781 P calls, more than SN at 34/3,783 and SN2 at 27/3,786. PA reduced the peak to 18.984 ms but failed to meet every deadline. All arms averaged under 3 Mbps.

![P1 and OUTPUT peaks, deadline misses and displayed fps](hcodec-phase/phase.svg)

## Design

Phicomm N1 (S905D/GXL, Linux 6.18.65-ophub) decoded and encoded on real hardware with LAN WebRTC to isolated Windows Chrome. D uses a high priority workqueue and SCHED_OTHER encoder at nice −5 with all four CPUs allowed. Q 1 ms slice read back at both ends. [Combined CMA](HCODEC-CMA.md) retains a 17 MiB workspace and early parent descriptor close. Three shared slots, vmalloc CAPTURE, eight RTP queue slots, both ME thresholds 320, P QP ceiling 50, P1 ramp on and IDR lookahead off. Mode 3 uses VDEC plus two CPU workers without luma correction. [R adaptive rate guard](HCODEC-PRESSURE.md) active throughout. Browser jitterBufferTarget 0 still permits internal buffering.

Same dense 12-picture synthetic MJPEG 4:2:2 loop at 1080p60. Scheduled refresh every 90 frames from index 720 through 3600. Stress adds 120 coalescible requests every 12 frames in [2160, 3600). Identical device, binaries and input. Actual drops and IDR positions may vary. About a minute per arm in three pairs in table order. No HDMI capture, endurance or induced packet loss test.

| Arm | SW nice | IDR/P1 guard | Deferral | Purpose |
|---|---:|---|---|---|
| R | 0 | Off | None | Original reference |
| SN | +3 | Off | Fixed | [Previous combination](HCODEC-YIELD.md) |
| P | +3 | On | Fixed | Protection alone |
| A | +3 | Off | Adaptive | Adaptive timing and duration alone |
| PA | +3 | On | Adaptive | Combined |
| SN2 | +3 | Off | Fixed | Repeated reference for drift |

Compare each single change with SN. PA adds protection to A or adaptive deferral to P. R provides adoption context. All arms share a µs-resolution atomic snapshot and recheck the active call before sleeping. New instrumentation makes the earlier series unsuitable as a direct control.

### Software worker decision

- Check once at job start before acquiring a shared surface. Eligibility requires an active encode aged 12.50 ms inclusive to 16.67 ms exclusive. Fixed deferral requests 180 µs. Actual resumption can take longer.
- Protected arms skip voluntary sleeps during startup, requested or expected periodic keyframes and calls following an actual successful IDR. They cannot cancel previous sleeps or prevent scheduler preemption.
- Adaptive arms estimate return using a P call exponential mean initialized to 15,500 µs. Clip observations to 12,500–16,670 µs with weight 1/8. For predicted remaining time of 100–650 µs, request min(120, floor((remaining−60)/2)) µs. Otherwise skip the pause. No rate or quantizer changes.

| Arm | Hits | Guard hits | Guard pauses | All pauses | Requested ms | Actual ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 561 | 3 | 0 | 0 | 0.000 | 0.000 | 0.000 |
| SN | 542 | 5 | 5 | 541 | 97.380 | 153.198 | 1.089 |
| P | 589 | 5 | 0 | 584 | 105.120 | 177.545 | 5.303 |
| A | 520 | 3 | 0 | 132 | 14.564 | 27.267 | 0.635 |
| PA | 502 | 4 | 0 | 124 | 13.601 | 24.623 | 0.825 |
| SN2 | 523 | 1 | 1 | 523 | 94.140 | 153.021 | 1.041 |

Guard hits count software jobs inside the eligible window during IDR or P1 calls. They are distinct from P1 counts.

## Whole calls

Misses exceed 16.67 ms from before submission through return, including queueing, hardware, notification, dequeue, copies and requeue. Exact 60 uses 1/60 s. HW alone measures command to interrupt. Fractions show misses over frames. P1 follows actual IDRs of all types. Short minima span five browser statistics intervals.

| Arm | Miss rate | Late | All P | P95 ms | Peak ms | HW alone late | Exact 60 late |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 0.93% | 35 | 3781 | 16.369 | 20.242 | 0 | 35 |
| SN | 0.90% | 34 | 3783 | 16.343 | 20.874 | 0 | 35 |
| P | 0.56% | 21 | 3783 | 16.334 | 18.612 | 0 | 21 |
| A | 0.98% | 35 | 3586 | 16.356 | 19.398 | 0 | 36 |
| PA | 1.08% | 41 | 3781 | 16.357 | 18.984 | 0 | 41 |
| SN2 | 0.71% | 27 | 3786 | 16.326 | 19.526 | 0 | 27 |

| Arm | Start | Periodic | Other request | Scheduled | All P1 | Ordinary P | All P |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 0/1 | 1/2 | 0/23 | 0/14 | 1/40 | 34/3741 | 35/3781 |
| SN | 0/1 | 0/2 | 0/21 | 0/16 | 0/40 | 34/3743 | 34/3783 |
| P | 1/1 | 0/2 | 0/23 | 0/14 | 1/40 | 20/3743 | 21/3783 |
| A | 0/1 | 0/2 | 0/21 | 1/15 | 1/39 | 34/3547 | 35/3586 |
| PA | 1/1 | 0/2 | 1/21 | 1/16 | 3/40 | 38/3741 | 41/3781 |
| SN2 | 0/1 | 1/2 | 1/21 | 0/16 | 2/40 | 25/3746 | 27/3786 |

| Arm | P1 max ms | Ordinary max ms | Present fps | Min ~5 s fps | Path p95 ms | Live text | Mean Mbps |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 17.289 | 20.242 | 59.56 | 58.69 | 113.77 | 84.055% | 2.770 |
| SN | 16.602 | 20.874 | 59.58 | 58.83 | 115.34 | 84.551% | 2.771 |
| P | 17.126 | 18.612 | 59.80 | 59.17 | 114.21 | 83.985% | 2.777 |
| A | 16.726 | 19.398 | 59.63 | 59.05 | 108.66 | 84.314% | 2.798 |
| PA | 16.770 | 18.984 | 59.64 | 59.02 | 110.28 | 84.363% | 2.777 |
| SN2 | 16.845 | 19.526 | 59.86 | 59.39 | 109.55 | 84.406% | 2.786 |

A second check uses the same encoded indices [720, 3600) to reduce duration differences. This excludes startup. Drops can shift the underlying pictures.

| Arm | Aligned all P | P1 | Ordinary P | p95 ms | Peak ms |
|---|---:|---:|---:|---:|---:|
| R | 31/2845 | 0/35 | 31/2810 | 16.399 | 20.242 |
| SN | 26/2845 | 0/35 | 26/2810 | 16.366 | 20.874 |
| P | 17/2845 | 0/35 | 17/2810 | 16.368 | 18.612 |
| A | 31/2845 | 1/35 | 30/2810 | 16.379 | 19.398 |
| PA | 38/2845 | 2/35 | 36/2810 | 16.382 | 18.984 |
| SN2 | 24/2845 | 1/35 | 23/2810 | 16.350 | 19.339 |

P skipped all five eligible protected starts. SN already had zero misses in 35 aligned P1 calls, as did P. The lower count in P came mainly from ordinary pictures and cannot be credited to P1 protection. Even without protection, A made no adaptive sleep on three protected-window hits. PA skipped all four such starts. Relative to SN, PA cut cumulative pause from 153.198 to 24.623 ms while aligned misses rose from 26 to 38. A fixed sleep in P lasted as long as 5.303 ms. The control also varied. These short runs cannot establish causality or endurance.

## OUTPUT spikes

OUTPUT returns raw input. CAPTURE returns H.264. Split OUTPUT into userspace to callback entry, in-callback time and callback end to userspace. Match by sequence and verify each sum equals the measured duration. Off-CPU time spans switch-out to resumption. Inside off counts callback overlap. Runnable off requires a runnable switch-out. These intervals overlap the outer stages. Scheduler trace resolution is µs. Missing observations stay blank.

Pairs are p95 / maximum in µs. Switch counts are calls affected. OUTPUT above 0.5 ms is separate from a full deadline miss.

| Arm | Entry | Callback | Exit | Off CPU | Inside off | Runnable off | Switched | Inside switched | >0.5 ms | Also late |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 7/272 | 4/80 | 7/556 | 0/520 | 0/0 | 0/520 | 2 | 0 | 1 | 1 |
| SN | 7/345 | 4/116 | 7/266 | 0/327 | 0/0 | 0/327 | 5 | 0 | 1 | 1 |
| P | 7/96 | 4/70 | 7/1726 | 0/1673 | 0/0 | 0/1673 | 6 | 0 | 2 | 1 |
| A | 7/171 | 4/195 | 7/141 | 0/111 | 0/0 | 0/111 | 6 | 0 | 0 | 0 |
| PA | 8/328 | 4/229 | 7/474 | 0/366 | 0/0 | 0/366 | 9 | 0 | 0 | 0 |
| SN2 | 7/66 | 4/70 | 7/693 | 0/532 | 0/0 | 0/532 | 5 | 0 | 2 | 1 |

Slowest OUTPUT per arm, ms, all fields from the same frame

| Arm | Index | Total | Entry | Callback | Exit | Off CPU | Inside off | Runnable off | Call |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 909 | 0.563 | 0.004 | 0.003 | 0.556 | 0.520 | 0.000 | 0.520 | 16.892 |
| SN | 3259 | 0.525 | 0.216 | 0.043 | 0.266 | 0.292 | 0.000 | 0.292 | 17.138 |
| P | 3020 | 1.732 | 0.004 | 0.002 | 1.726 | 1.673 | 0.000 | 1.673 | 17.669 |
| A | 3097 | 0.232 | 0.004 | 0.195 | 0.033 | 0.000 | 0.000 | 0.000 | 16.514 |
| PA | 561 | 0.486 | 0.008 | 0.004 | 0.474 | 0.366 | 0.000 | 0.366 | 15.884 |
| SN2 | 1987 | 0.726 | 0.025 | 0.008 | 0.693 | 0.532 | 0.000 | 0.532 | 18.238 |

Only six of 22,500 P calls had OUTPUT over 0.5 ms, four also missed the full deadline. P frame 3020 took 1.732 ms in OUTPUT with a 0.002 ms callback, 1.726 ms exit and 1.673 ms runnable but off CPU. The largest callback was 0.229 ms across all arms with no observed switch-out inside it. The previous 3.426 ms spike did not recur. This does not establish its cause. Exit time includes the diagnostic marker.

## First wake and background activity

Cumulative first runnable wait in matched late calls, ms. Require same CPU, no gaps, exact time accounting and agreement with independent scheduler events within 25 µs. Generic IRQ handlers override softirqs, which override task context. The first wake to first switch-in interval is separate from off-CPU time during OUTPUT.

| Arm | Paired | SW JPEG | VDEC thread | Engine rest | Controller | Other Python | SSH | Other tasks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 32 | 2.289 | 0.000 | 0.114 | 0.000 | 0.000 | 0.000 | 18.764 |
| SN | 32 | 1.335 | 0.000 | 0.000 | 0.000 | 0.092 | 0.000 | 11.234 |
| P | 20 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 7.005 |
| A | 32 | 0.006 | 0.000 | 0.056 | 0.000 | 0.000 | 1.344 | 13.394 |
| PA | 38 | 1.267 | 0.000 | 0.990 | 0.000 | 0.739 | 0.489 | 7.315 |
| SN2 | 27 | 1.078 | 0.000 | 0.000 | 0.000 | 0.000 | 1.646 | 7.213 |

Subdivision of the last column above. Runtime refers to container management. Unclassified tasks can include containers. Fixed prefix classification is best effort under renaming, truncation and uninstrumented interrupts. Published records omit process names and IDs. These data cannot assign blame to a specific service.

| Arm | Paired | Runtime | Services | Monitoring | Network | Storage | Unknown |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 32 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 18.764 |
| SN | 32 | 0.000 | 1.949 | 0.000 | 0.195 | 0.000 | 9.090 |
| P | 20 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 7.005 |
| A | 32 | 0.028 | 0.000 | 0.000 | 2.813 | 0.000 | 10.553 |
| PA | 38 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 7.315 |
| SN2 | 27 | 0.000 | 0.767 | 0.000 | 0.000 | 0.000 | 6.446 |

Longest encoder user wait per arm, ms. Other tasks uses the full remaining task bucket before subdivision. A dash means unmatched.

| Arm | Longest wait frame | User wait ms | HW ms | Call ms | Other task ms | Late |
|---|---:|---:|---:|---:|---:|---:|
| R | 2650 | 3.879 | 15.840 | 20.242 | 3.775 | 1 |
| SN | 2365 | 4.511 | 15.795 | 20.874 | 4.239 | 1 |
| P | 321 | 2.781 | 14.827 | 18.221 | 2.445 | 1 |
| A | 35 | 2.717 | 15.531 | 18.855 | 2.612 | 1 |
| PA | 2661 | 2.590 | 15.120 | 18.984 | 2.344 | 1 |
| SN2 | 3363 | 2.687 | 16.087 | 19.339 | 2.627 | 1 |

IRQ to return, monitor and worker waits, p95 / max in µs. These overlap.

| Arm | IRQ return | To tasklet | Monitor queue | Worker queue | Worker tail | Monitor n | Worker n |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 202/735 | 31/287 | 53/516 | 37/430 | 21/182 | 3780 | 3780 |
| SN | 197/3169 | 31/283 | 53/375 | 34/3092 | 21/226 | 3783 | 3783 |
| P | 200/758 | 29/682 | 56/432 | 32/553 | 21/149 | 3781 | 3781 |
| A | 199/2138 | 30/201 | 54/540 | 35/1989 | 22/151 | 3586 | 3586 |
| PA | 188/1239 | 31/208 | 40/695 | 41/1113 | 21/149 | 3780 | 3780 |
| SN2 | 185/2854 | 30/237 | 37/477 | 36/2768 | 21/260 | 3786 | 3786 |

181 of 193 missed calls had valid attribution. Remaining user contexts accumulated 64.926 ms including 3.008 ms network management, 2.716 ms system services, 0.028 ms container runtime and 59.173 ms unclassified. Software decode and SSH separately accounted for 5.975 and 3.480 ms. SN frame 2365 waited 4.511 ms including 4.239 ms in other user contexts. Even subtracting the first wait arithmetically leaves 101 paired misses. No specific service was established. Next expand anonymous attribution for unknown tasks and isolate submission and worker queue delays.

## Bandwidth, quality and playback

H.264 payload excludes transport headers. Two offline Chrome preferences decode 720–2159, selecting P1–60 by actual IDRs. Text retention measures signed luma contrast over 6,302 edge pairs. Live results use sparse aligned samples. PSNR and SSIM use sampled luma tiles. The top check targets the previous first-row stripe symptom.

| Arm | Mean Mbps | Peak 1 s | P1–60 text | Live text | PSNR dB | SSIM | Bright top / frames |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 2.770 | 4.481 | 84.861% | 84.055% | 28.206 | 0.95152 | 0/3821 |
| SN | 2.771 | 4.450 | 85.376% | 84.551% | 28.317 | 0.95394 | 0/3823 |
| P | 2.777 | 4.474 | 85.514% | 83.985% | 28.353 | 0.95420 | 0/3823 |
| A | 2.798 | 4.441 | 85.178% | 84.314% | 28.285 | 0.95366 | 0/3626 |
| PA | 2.777 | 4.442 | 85.461% | 84.363% | 28.351 | 0.95430 | 0/3821 |
| SN2 | 2.786 | 4.399 | 85.609% | 84.406% | 28.354 | 0.95409 | 0/3826 |

Continuous FFmpeg decoding covers two 1,440-frame windows including IDRs. Below-85% counts cover the burst only.

| Arm | Pre text | Burst text | Burst P | Burst IDR | Frames below 85% | Burst PSNR | Burst SSIM |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 85.03% | 85.38% | 85.38% | 85.34% | 552 | 28.332 | 0.95449 |
| SN | 85.56% | 85.13% | 85.13% | 85.27% | 627 | 28.278 | 0.95370 |
| P | 85.66% | 85.20% | 85.19% | 85.41% | 621 | 28.290 | 0.95444 |
| A | 85.34% | 85.19% | 85.18% | 85.27% | 802 | 28.267 | 0.95383 |
| PA | 85.63% | 85.08% | 85.08% | 85.20% | 704 | 28.299 | 0.95396 |
| SN2 | 85.76% | 85.31% | 85.31% | 85.27% | 671 | 28.329 | 0.95332 |

| Arm | Injected | Max gate ms | Pre Mbps | Burst IDRs | IDR Mbps | Burst Mbps | Burst late P |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 120 | 1500 | 2.719 | 19 | 0.807 | 2.839 | 8/1421 |
| SN | 120 | 1500 | 2.741 | 19 | 0.806 | 2.850 | 12/1421 |
| P | 120 | 1500 | 2.738 | 19 | 0.808 | 2.841 | 7/1421 |
| A | 120 | 1500 | 2.723 | 19 | 0.805 | 2.831 | 14/1421 |
| PA | 120 | 1500 | 2.744 | 19 | 0.804 | 2.837 | 22/1421 |
| SN2 | 120 | 1500 | 2.746 | 19 | 0.808 | 2.863 | 11/1421 |

Presentation uses Chrome presentedFrames deltas. Path latency ends at clock-aligned expected display, excluding panel response. Sync half is half the median clock exchange round trip.

| Arm | Encode fps | Receive | Decode | Present | Path P95 ms | Dropped | Freezes |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 59.78 | 59.79 | 59.79 | 59.56 | 113.8 | 0 | 0 |
| SN | 59.70 | 59.72 | 59.72 | 59.58 | 115.3 | 0 | 0 |
| P | 59.91 | 59.89 | 59.89 | 59.80 | 114.2 | 0 | 0 |
| A | 59.80 | 59.76 | 59.78 | 59.63 | 108.7 | 0 | 0 |
| PA | 59.73 | 59.73 | 59.73 | 59.64 | 110.3 | 0 | 0 |
| SN2 | 59.98 | 59.95 | 59.95 | 59.86 | 109.5 | 0 | 0 |

| Arm | Receive Mbps | Sync half ms | Samples | Path p50 ms | Path p95 ms | NACK | Lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 2.745 | 5.50 | 59 | 99.89 | 113.77 | 0 | 0 |
| SN | 2.746 | 6.50 | 58 | 97.83 | 115.34 | 0 | 0 |
| P | 2.765 | 6.00 | 58 | 106.55 | 114.21 | 0 | 0 |
| A | 2.778 | 6.55 | 58 | 98.05 | 108.66 | 0 | 0 |
| PA | 2.753 | 5.95 | 59 | 98.54 | 110.28 | 0 | 0 |
| SN2 | 2.759 | 6.05 | 58 | 97.95 | 109.55 | 0 | 0 |

Mean text retention over the continuous stress replay reached 85.08–85.38%, but 704/1,440 PA frames fell below 85%. Sparse live sampling gave only 83.985–84.551% across arms. A consistent 85% is unproven. No known bright top stripe was detected. Average payload met the budget while rolling one-second peaks reached 4.399–4.481 Mbps. Chrome reported zero dropped frames and freezes. SN2 led presentation at 59.86 fps on average. Every arm had a short window below 60 fps.

## Resources and rollback

One CPU equals 100%. Free CMA counts are global in KiB. Peak allocation comes from the run ledger. The last two columns count late calls where completion to poll or IRQ return was the longest non-hardware stage.

| Arm | Process CPU % | Peak RSS MiB | Max °C | Jitter buffer ms | Decode ms | Freeze ms |
|---|---:|---:|---:|---:|---:|---:|
| R | 125.1 | 61.7 | 54.0 | 17.27 | 0.39 | 0 |
| SN | 126.1 | 61.5 | 55.0 | 18.38 | 0.33 | 0 |
| P | 126.2 | 62.1 | 55.0 | 18.93 | 0.34 | 0 |
| A | 125.8 | 61.6 | 56.0 | 18.57 | 0.34 | 0 |
| PA | 125.5 | 62.0 | 57.0 | 18.04 | 0.33 | 0 |
| SN2 | 126.1 | 61.6 | 57.0 | 16.00 | 0.31 | 0 |

| Arm | Start free | Min free | Peak allocated | Zero samples | Workspace ms | All released ms | Final free |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 18832 | 260 | 47016 | 0 | 80.3 | 122.6 | 44656 |
| SN | 44656 | 692 | 47016 | 0 | 72.6 | 125.2 | 47992 |
| P | 48736 | 1596 | 47016 | 0 | 81.1 | 131.8 | 39912 |
| A | 43260 | 64 | 47016 | 0 | 102.9 | 131.6 | 44072 |
| PA | 48836 | 520 | 47016 | 0 | 72.4 | 113.5 | 38104 |
| SN2 | 38104 | 24 | 47016 | 0 | 85.3 | 134.0 | 41140 |

| Arm | Encoded | Schedule drop | Decode drop | Ready drop | RTP drop | Errors | Retry | To poll | IRQ return |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 3821 | 6 | 2 | 7 | 0 | 0 | 0 | 19 | 7 |
| SN | 3823 | 11 | 1 | 8 | 0 | 0 | 0 | 14 | 9 |
| P | 3823 | 3 | 1 | 3 | 0 | 0 | 0 | 6 | 6 |
| A | 3626 | 7 | 1 | 5 | 0 | 0 | 0 | 17 | 7 |
| PA | 3821 | 7 | 2 | 9 | 0 | 0 | 0 | 13 | 15 |
| SN2 | 3826 | 1 | 0 | 1 | 0 | 0 | 0 | 12 | 8 |

All 26 allocations per arm matched releases. Peak allocation was 47,016 KiB with no failures. Global free CMA fell to 24 KiB in SN2. Starting headroom varied. A post-cleanup device check showed 87,024 KiB free. A low global sample alone does not establish a leak. Keep headroom checks. Each pair restored stock drivers and MJPEG 1080p30 with unchanged OneKVM 0.2.9, no restart and no kernel warnings. Patches and numeric evidence only. No production deployment.
