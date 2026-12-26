# N1 GXL · software scheduling, competing tasks and encoder latency

[P1 protection, adaptive deferral and OUTPUT dequeue timing](HCODEC-PHASE.md)

[中文](HCODEC-YIELD.zh-CN.md) · [Kernel timing](hcodec-yield/kernel.patch) · [Software candidates](hcodec-yield/engine.patch) · [Harness](hcodec-yield/lab.patch) · [Verification](hcodec-yield/README.md) · [Summary](hcodec-yield/summary.json)

**Both combinations missed fewer deadlines than both controls, but P1 regressed and the worst call got slower. Retain R by default.** The two controls missed 71/7,416 (0.957%) versus 54/7,562 (0.714%) combined, a 25.4% relative reduction. Ordinary misses fell from 70/7,336 to 48/7,482. P1 misses increased from 1/80 to 6/80. Both combinations missed the startup P1. Excluding startup still gives 1/78 versus 4/78. Neither S nor N alone beat the initial control. These short runs describe one scene. Successive pictures are not independent trials.

![Encoder timing and presentation](hcodec-yield/yield.svg)

## Controls and sequence

Phicomm N1, S905D/GXL, Linux 6.18.65-ophub. D high priority workqueue and SCHED_OTHER encoder at nice −5, all four CPUs allowed. Q 1 ms slice read back at both ends. [Combined CMA settings](HCODEC-CMA.md) retain the 17 MiB workspace and early parent descriptor close. Three shared slots, vmalloc CAPTURE, eight RTP queue slots, both ME thresholds 320, P QP ceiling 50, P1 ramp enabled and IDR lookahead disabled. Mode 3 uses VDEC and two CPU workers without luma correction. Every arm uses the [previous R guard](HCODEC-PRESSURE.md) and jitterBufferTarget 0. Browser buffering still exists.

A dense 12-picture synthetic MJPEG 4:2:2 loop ran at 1080p60 on N1 through real decoding, HCODEC encoding and LAN WebRTC to isolated Windows Chrome. About a minute per arm. Planned requests every 90 encoded frames at indices 720 through 3600 plus 120 coalescible requests every 12 frames during [2160, 3600). Same module, executable and input. Actual IDRs and dropped pictures can vary. No live HDMI input.

Order was R → S, N → SN, then SN2 → R2 in reverse. The last pair adds previous-task grouping only after streaming ends. Kernel and engine binaries are identical. An earlier incomplete browser disconnect triggered automatic restoration and was excluded. All reported arms used the same replacement loopback forwarding method.

- **R** observes software starts without deliberate pauses.
- **S** requests a single 180 µs sleep if a software job arrives between 12.50 ms inclusive and 16.67 ms exclusive after the start of a still active encode call. No shared surface has been acquired. The rule does not interrupt a running JPEG decode. Actual pauses can be longer.
- **N** changes only the two CPU decode threads from nice 0 to +3, with readback. No pinning, real-time scheduling or system-wide policy changes.
- **SN** combines S and N. Compare individual changes against R, then compare the combination to each arm.

| Arm | SW jobs | In window | Total pause ms | Max pause ms | CAPTURE dominant | OUTPUT dominant |
|---|---:|---:|---:|---:|---:|---:|
| R | 2088 | 522 | 0.000 | 0.000 | 1 | 1 |
| S | 2122 | 565 | 154.469 | 0.725 | 2 | 1 |
| N | 2117 | 525 | 0.000 | 0.000 | 1 | 1 |
| SN | 2135 | 533 | 156.955 | 3.466 | 0 | 0 |
| SN2 | 2124 | 516 | 152.216 | 3.625 | 0 | 0 |
| R2 | 2113 | 535 | 0.000 | 0.000 | 0 | 1 |

Final columns count late calls where the respective dequeue was the largest non-hardware stage. Observational arms also count window hits.

## Whole calls and stage timing

Complete calls cover submission, queueing, execution, notification, DQBUF, copies and requeue. Misses exceed 16.67 ms. Exact 60 uses 1/60 s. Hardware alone covers command to interrupt. P1 follows actual IDRs of all types. Fractions give misses over frames.

| Arm | Miss rate | Late | All P | P95 ms | Peak ms | HW alone late | Exact 60 late |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 0.89% | 33 | 3699 | 16.285 | 20.609 | 0 | 33 |
| S | 1.19% | 45 | 3767 | 16.323 | 19.872 | 0 | 46 |
| N | 0.98% | 37 | 3768 | 16.320 | 20.606 | 0 | 37 |
| SN | 0.72% | 27 | 3775 | 16.284 | 22.753 | 0 | 27 |
| SN2 | 0.71% | 27 | 3787 | 16.319 | 18.791 | 0 | 27 |
| R2 | 1.02% | 38 | 3717 | 16.322 | 20.045 | 0 | 38 |

| Arm | Start | Periodic | Other request | Scheduled | All P1 | Ordinary P | All P |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 0/1 | 0/2 | 1/23 | 0/14 | 1/40 | 32/3659 | 33/3699 |
| S | 0/1 | 0/2 | 2/24 | 0/13 | 2/40 | 43/3727 | 45/3767 |
| N | 1/1 | 0/2 | 1/23 | 1/14 | 3/40 | 34/3728 | 37/3768 |
| SN | 1/1 | 0/2 | 0/20 | 1/17 | 2/40 | 25/3735 | 27/3775 |
| SN2 | 1/1 | 0/2 | 3/22 | 0/15 | 4/40 | 23/3747 | 27/3787 |
| R2 | 0/1 | 0/2 | 0/21 | 0/16 | 0/40 | 38/3677 | 38/3717 |

| Arm | P1 p95 | P1 peak | Ordinary p95 | Ordinary peak | HW late | Exact 60 late |
|---|---:|---:|---:|---:|---:|---:|
| R | 16.590 | 20.609 | 16.272 | 19.757 | 0 | 33 |
| S | 16.635 | 16.902 | 16.319 | 19.872 | 0 | 46 |
| N | 16.952 | 20.606 | 16.308 | 20.303 | 0 | 37 |
| SN | 16.570 | 16.826 | 16.278 | 22.753 | 0 | 27 |
| SN2 | 16.765 | 17.038 | 16.298 | 18.791 | 0 | 27 |
| R2 | 16.525 | 16.558 | 16.314 | 20.045 | 0 | 38 |

### Interrupt, monitor and worker

Paired values give p95 / maximum in µs. IRQ return covers interrupt to encoder worker return. Tasklet measures interrupt to tasklet entry. Monitor and worker queue time spans wakeup to first switch-in. Worker tail spans first switch-in to return. Thread and frame windows constrain matching. Missing pairs are excluded. Intervals overlap.

| Arm | IRQ return | To tasklet | Monitor queue | Worker queue | Worker tail | Monitor n | Worker n |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 183/1131 | 30/191 | 38/343 | 39/1005 | 21/179 | 3698 | 3698 |
| S | 187/1734 | 31/198 | 36/521 | 42/1625 | 21/897 | 3767 | 3767 |
| N | 184/3316 | 30/250 | 38/404 | 39/3246 | 21/155 | 3767 | 3767 |
| SN | 179/793 | 30/184 | 37/321 | 38/670 | 21/120 | 3775 | 3775 |
| SN2 | 195/1155 | 30/178 | 53/616 | 33/1033 | 21/139 | 3786 | 3786 |
| R2 | 197/1364 | 31/256 | 51/317 | 33/1242 | 22/145 | 3717 | 3717 |

### DQBUF and userspace

Again p95 / maximum in µs. CAPTURE comprises entry to the driver callback, callback execution and exit to userspace. OUTPUT returns the input. Off-CPU time sums paired switch-out to switch-in intervals during CAPTURE and overlaps other stages. Interruptions can occur even without switch-out.

| Arm | Entry | Callback | Exit | CAPTURE | OUTPUT | CAPTURE off-CPU | Calls off-CPU |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 31/481 | 10/102 | 18/415 | 61/512 | 13/701 | 0/414 | 19 |
| S | 30/264 | 10/212 | 18/850 | 61/889 | 13/3282 | 0/779 | 22 |
| N | 31/602 | 10/90 | 19/252 | 62/717 | 13/3426 | 0/559 | 19 |
| SN | 31/281 | 10/202 | 18/823 | 61/856 | 13/155 | 0/777 | 20 |
| SN2 | 31/193 | 10/108 | 19/140 | 61/220 | 13/139 | 0/131 | 16 |
| R2 | 32/632 | 10/122 | 19/383 | 63/665 | 14/274 | 0/592 | 25 |

Number of P frames above 0.5 ms per stage. Columns may overlap.

| Arm | IRQ return | Monitor wait | Worker wait | User wait | CAPTURE | OUTPUT |
|---|---:|---:|---:|---:|---:|---:|
| R | 3 | 0 | 2 | 15 | 1 | 1 |
| S | 6 | 1 | 2 | 18 | 1 | 1 |
| N | 2 | 0 | 1 | 17 | 1 | 1 |
| SN | 2 | 0 | 1 | 15 | 1 | 0 |
| SN2 | 6 | 1 | 1 | 14 | 0 | 0 |
| R2 | 7 | 0 | 4 | 20 | 1 | 0 |

| Arm | IRQ frame | IRQ ms | Worker wait ms | CAPTURE frame | CAPTURE ms | Off CPU ms | OUTPUT frame | OUTPUT ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 1447 | 1.131 | 1.005 | 3562 | 0.512 | 0.414 | 878 | 0.701 |
| S | 2439 | 1.734 | 1.625 | 3220 | 0.889 | 0.779 | 737 | 3.282 |
| N | 3499 | 3.316 | 3.246 | 276 | 0.717 | 0.559 | 2943 | 3.426 |
| SN | 903 | 0.793 | 0.670 | 2276 | 0.856 | 0.777 | 1178 | 0.155 |
| SN2 | 1538 | 1.155 | 1.033 | 2482 | 0.220 | 0.131 | 3637 | 0.139 |
| R2 | 2104 | 1.364 | 1.242 | 1836 | 0.665 | 0.592 | 1633 | 0.274 |

In N frame 3499, worker queueing accounted for 3.246 ms of a 3.316 ms IRQ return. In S frame 3220 CAPTURE took 0.889 ms, including 0.779 ms off CPU and about 0.009 ms in the callback. OUTPUT alone took 3.426 ms in N frame 2943. Only the outer OUTPUT interval was instrumented. Neither the CAPTURE callback nor cache synchronization can be blamed for that spike.

## CPU context during waits

Per-CPU rings partition the first sched_wakeup to first switch-in interval for the userspace encoder. Require same CPU, no gaps, exact accounting and agreement within 25 µs of independent scheduler tracing. Hard IRQs override softirqs and both override task categories. These totals cannot establish system-wide utilization or prove causality.

Engine categories distinguish mjpeg-cpu, VDEC submission and remaining threads. External categories distinguish the test controller, other Python tasks (potentially including replay), SSH and remaining user tasks. Controller matching uses the thread group. Fixed prefixes are best effort for task labels during a rename. Only aggregate classes are retained. Task context can include system calls and architecture interrupts outside the generic IRQ hooks.

Milliseconds across all matched waits

| Arm | Paired | SW JPEG | VDEC thread | Engine rest | Controller | Other Python | SSH | Other tasks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 3625 | 2.845 | 0.307 | 0.040 | 0.000 | 0.310 | 1.178 | 15.821 |
| S | 3699 | 0.064 | 0.000 | 0.394 | 0.124 | 0.000 | 2.017 | 17.793 |
| N | 3701 | 3.404 | 0.000 | 0.152 | 0.000 | 0.009 | 0.523 | 17.033 |
| SN | 3699 | 4.721 | 0.000 | 0.161 | 1.419 | 0.153 | 0.465 | 27.501 |
| SN2 | 3710 | 0.018 | 0.641 | 0.440 | 0.608 | 0.000 | 1.538 | 14.045 |
| R2 | 3651 | 4.475 | 0.000 | 0.355 | 0.000 | 0.009 | 3.690 | 14.937 |

Milliseconds across late matched waits only

| Arm | Paired | SW JPEG | VDEC thread | Engine rest | Controller | Other Python | SSH | Other tasks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 29 | 2.446 | 0.000 | 0.000 | 0.000 | 0.302 | 0.713 | 12.753 |
| S | 41 | 0.044 | 0.000 | 0.289 | 0.000 | 0.000 | 1.724 | 12.314 |
| N | 35 | 3.377 | 0.000 | 0.000 | 0.000 | 0.000 | 0.443 | 10.963 |
| SN | 24 | 4.711 | 0.000 | 0.130 | 1.383 | 0.142 | 0.465 | 23.316 |
| SN2 | 24 | 0.000 | 0.000 | 0.035 | 0.575 | 0.000 | 0.611 | 10.346 |
| R2 | 34 | 4.460 | 0.000 | 0.324 | 0.000 | 0.000 | 3.050 | 9.128 |

Number of matched late frames touching each category, allowing overlap

| Arm | SW JPEG | VDEC | Engine rest | Controller | Other Python | SSH | Other tasks |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 1 | 0 | 0 | 0 | 1 | 2 | 12 |
| S | 1 | 0 | 1 | 0 | 0 | 2 | 19 |
| N | 1 | 0 | 0 | 0 | 0 | 1 | 12 |
| SN | 2 | 0 | 1 | 1 | 1 | 1 | 12 |
| SN2 | 0 | 0 | 1 | 1 | 0 | 2 | 11 |
| R2 | 5 | 0 | 2 | 0 | 0 | 5 | 10 |

Corresponding late wait totals in milliseconds. The detailed categories above are already included in same and other task columns.

| Arm | Paired | All P | Late paired | Total wait | Hard | Net | Other soft | Worker | Kernel | Same | Other task | Idle |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 3625 | 3699 | 29 | 18.548 | 0.390 | 0.096 | 0.214 | 1.607 | 0.018 | 2.446 | 13.768 | 0.009 |
| S | 3699 | 3767 | 41 | 17.936 | 0.406 | 0.591 | 0.164 | 2.299 | 0.084 | 0.334 | 14.038 | 0.020 |
| N | 3701 | 3768 | 35 | 18.409 | 0.806 | 0.273 | 0.576 | 1.776 | 0.163 | 3.377 | 11.406 | 0.032 |
| SN | 3699 | 3775 | 24 | 33.137 | 0.827 | 0.474 | 0.292 | 1.298 | 0.089 | 4.841 | 25.306 | 0.010 |
| SN2 | 3710 | 3787 | 24 | 14.813 | 0.494 | 1.032 | 0.323 | 1.230 | 0.131 | 0.035 | 11.532 | 0.036 |
| R2 | 3651 | 3717 | 34 | 20.465 | 0.679 | 0.798 | 0.163 | 1.654 | 0.177 | 4.784 | 12.177 | 0.033 |

| Arm | Longest wait frame | User wait ms | HW ms | Call ms | Other task ms | Late |
|---|---:|---:|---:|---:|---:|---:|
| R | 1180 | 3.938 | 15.202 | 19.734 | - | 1 |
| S | 3139 | 2.722 | 15.687 | 18.994 | 2.633 | 1 |
| N | 2071 | 3.885 | 16.096 | 20.606 | 0.000 | 1 |
| SN | 1264 | 6.095 | 16.139 | 22.753 | 5.656 | 1 |
| SN2 | 3080 | 2.467 | 15.743 | 18.791 | 2.056 | 1 |
| R2 | 1631 | 2.778 | 15.812 | 19.262 | 1.716 | 1 |

Of 22,513 P calls, 207 missed and 187 misses had valid attribution. Accumulated SW JPEG time was 15.039 ms, SSH 7.006 ms, controller 1.958 ms and remaining user contexts 78.820 ms. SN frame 1264 took 22.753 ms including 16.139 ms hardware and a 6.095 ms runnable delay, with 5.656 ms in other user contexts. Removing the entire first wait would still leave 88 paired misses. The longest software pauses reached 3.466 and 3.625 ms in the combinations despite the 180 µs request.

In the reversed pair, 21 matched misses included other user time. The task immediately preceding switch-in was classified as another system service 8 times, network management twice, container context once, engine-related once and another group once. Eight were gone or unavailable. This post-run label uses fixed prefixes and available group metadata. It cannot assign the whole delay to the adjacent task or implicate OneKVM.

## Quality, bandwidth and playback

H.264 mean and rolling one-second peak exclude transport headers. Two offline Chrome decoding preferences cover 720–2159, selecting P1–60 after actual IDRs. Text scores measure signed luma contrast over 6,302 edge pairs. Live scores use sparse aligned samples. PSNR and SSIM are sampled luma metrics. The first-row brightness check targets the previous stripe symptom.

| Arm | Mean Mbps | Peak 1 s | P1–60 text | Live text | PSNR dB | SSIM | Bright top / frames |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 2.779 | 4.749 | 85.403% | 84.398% | 28.321 | 0.95458 | 0/3739 |
| S | 2.775 | 4.475 | 85.445% | 84.426% | 28.330 | 0.95386 | 0/3807 |
| N | 2.765 | 4.503 | 85.289% | 84.449% | 28.324 | 0.95334 | 0/3808 |
| SN | 2.772 | 4.432 | 85.433% | 84.405% | 28.341 | 0.95486 | 0/3815 |
| SN2 | 2.775 | 4.374 | 85.326% | 84.596% | 28.307 | 0.95380 | 0/3827 |
| R2 | 2.785 | 4.389 | 85.811% | 84.489% | 28.418 | 0.95527 | 0/3757 |

Continuous FFmpeg decoding covers 720–3599 in two 1,440-picture windows including IDRs. The below-85% count covers the burst only.

| Arm | Pre text | Burst text | Burst P | Burst IDR | Frames below 85% | Burst PSNR | Burst SSIM |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 85.55% | 85.20% | 85.20% | 85.20% | 679 | 28.297 | 0.95343 |
| S | 85.61% | 85.25% | 85.25% | 85.41% | 576 | 28.312 | 0.95435 |
| N | 85.44% | 85.21% | 85.21% | 85.40% | 692 | 28.342 | 0.95507 |
| SN | 85.58% | 85.20% | 85.20% | 85.34% | 705 | 28.270 | 0.95378 |
| SN2 | 85.48% | 85.48% | 85.48% | 85.47% | 429 | 28.394 | 0.95585 |
| R2 | 85.99% | 85.40% | 85.39% | 85.48% | 483 | 28.318 | 0.95455 |

| Arm | Injected | Max gate ms | Pre Mbps | Burst IDRs | IDR Mbps | Burst Mbps | Burst late P |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 120 | 1500 | 2.725 | 19 | 0.804 | 2.826 | 13/1421 |
| S | 120 | 1500 | 2.733 | 19 | 0.809 | 2.831 | 21/1421 |
| N | 120 | 1500 | 2.731 | 19 | 0.807 | 2.832 | 19/1421 |
| SN | 120 | 1500 | 2.722 | 19 | 0.806 | 2.830 | 7/1421 |
| SN2 | 120 | 1500 | 2.745 | 19 | 0.809 | 2.835 | 9/1421 |
| R2 | 120 | 1500 | 2.746 | 19 | 0.810 | 2.849 | 9/1421 |

Presentation uses Chrome presentedFrames deltas. Path latency ends at clock-aligned expected display, excluding panel response. Sync half is half the median clock exchange round trip. A near-60 mean cannot establish steady 60 fps.

| Arm | Encode fps | Receive | Decode | Present | Path P95 ms | Dropped | Freezes |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 59.74 | 59.73 | 59.73 | 59.62 | 110.8 | 0 | 0 |
| S | 59.73 | 59.71 | 59.73 | 59.62 | 111.8 | 0 | 0 |
| N | 59.75 | 59.75 | 59.74 | 59.63 | 110.7 | 0 | 0 |
| SN | 59.73 | 59.71 | 59.69 | 59.65 | 113.7 | 0 | 0 |
| SN2 | 59.91 | 59.87 | 59.87 | 59.65 | 115.6 | 0 | 0 |
| R2 | 59.87 | 59.81 | 59.81 | 59.74 | 116.1 | 0 | 0 |

| Arm | Receive Mbps | Sync half ms | Samples | Path p50 ms | Path p95 ms | NACK | Lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 2.751 | 6.10 | 58 | 97.46 | 110.80 | 0 | 0 |
| S | 2.752 | 6.30 | 59 | 97.27 | 111.83 | 0 | 0 |
| N | 2.741 | 5.45 | 59 | 94.70 | 110.70 | 0 | 0 |
| SN | 2.738 | 5.15 | 59 | 101.18 | 113.67 | 0 | 0 |
| SN2 | 2.748 | 6.30 | 59 | 102.09 | 115.62 | 0 | 0 |
| R2 | 2.759 | 5.40 | 58 | 101.41 | 116.10 | 0 | 0 |

All six mean and burst rates stayed under 3 Mbps, with one-second peaks above 4 Mbps. The combinations averaged 85.20% and 85.48% burst contrast but 705 and 429 frames fell below 85% respectively. Live samples reached only 84.405% and 84.596%. No stripe was detected in 22,753 decoded pictures. Minimum five-interval presentation was 59.18 and 58.78 fps in the combinations. Chrome reported no drops or freezes, but upstream drops remained. Stable 60 fps and the live text target remain open.

## Resources and restoration

One CPU equals 100%. CMA in KiB. Minimum free is global. Peak allocation comes from the experiment ledger. Release times start at stream stop.

| Arm | Process CPU % | Peak RSS MiB | Max °C | Jitter buffer ms | Decode ms | Freeze ms |
|---|---:|---:|---:|---:|---:|---:|
| R | 125.1 | 61.8 | 53.0 | 17.11 | 0.27 | 0 |
| S | 126.3 | 61.4 | 55.0 | 18.11 | 0.27 | 0 |
| N | 125.4 | 61.5 | 55.0 | 17.09 | 0.30 | 0 |
| SN | 126.5 | 61.7 | 55.0 | 20.79 | 0.26 | 0 |
| SN2 | 126.1 | 62.3 | 56.0 | 18.08 | 0.26 | 0 |
| R2 | 126.1 | 62.2 | 57.0 | 20.81 | 0.26 | 0 |

| Arm | VDEC frames | CPU frames | HW ms | SW ms | Alloc | Busy retries | Fail | Requests | Granted |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 1660 | 2088 | 32.44 | 29.15 | 26 | 0 | 0 | 154 | 37 |
| S | 1694 | 2121 | 32.43 | 29.63 | 26 | 0 | 0 | 154 | 37 |
| N | 1700 | 2116 | 32.37 | 29.40 | 26 | 0 | 0 | 154 | 37 |
| SN | 1687 | 2134 | 32.37 | 29.57 | 26 | 0 | 0 | 154 | 37 |
| SN2 | 1705 | 2124 | 32.37 | 29.51 | 26 | 0 | 0 | 154 | 37 |
| R2 | 1651 | 2109 | 32.46 | 29.17 | 26 | 0 | 0 | 154 | 37 |

| Arm | Start free | Min free | Peak allocated | Zero samples | Workspace ms | All released ms | Final free |
|---|---:|---:|---:|---:|---:|---:|---:|
| R | 71720 | 25024 | 47016 | 0 | 74.1 | 110.7 | 71068 |
| S | 71192 | 25024 | 47016 | 0 | 79.9 | 126.1 | 65172 |
| N | 72156 | 25060 | 47016 | 0 | 74.4 | 123.2 | 69712 |
| SN | 69712 | 25060 | 47016 | 0 | 82.6 | 121.1 | 65960 |
| SN2 | 71344 | 25212 | 47016 | 0 | 78.9 | 131.6 | 70272 |
| R2 | 71140 | 25092 | 47016 | 0 | 82.4 | 132.5 | 66452 |

| Arm | Encoded | Schedule drop | Decode drop | Ready drop | RTP drop | Errors | Retry | To poll | IRQ return |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R | 3739 | 8 | 0 | 9 | 0 | 0 | 0 | 17 | 6 |
| S | 3807 | 9 | 1 | 8 | 0 | 0 | 0 | 22 | 14 |
| N | 3808 | 8 | 1 | 8 | 0 | 0 | 0 | 16 | 7 |
| SN | 3815 | 11 | 1 | 6 | 0 | 0 | 0 | 17 | 8 |
| SN2 | 3827 | 5 | 0 | 2 | 0 | 0 | 0 | 15 | 9 |
| R2 | 3757 | 2 | 4 | 3 | 0 | 0 | 0 | 21 | 6 |

No encode errors, retries or RTP queue drops in completed arms. Global free CMA reached 25,024 KiB. All pairs verified stock driver restoration, MJPEG 1080p30 and unchanged OneKVM 0.2.9 with no kernel warnings. Temporary hardware files were cleaned up. Candidates remain undeployed. Next measure OUTPUT callback and off-CPU intervals separately, then test suppressing deferral near P1 in isolation.
