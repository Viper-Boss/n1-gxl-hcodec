# H.264 overshoot, playback latency and CMA

[Macroblock control, static recoding and text quality](HCODEC-MB.md)

[中文](HCODEC-RATE.zh-CN.md) · [Previous stripe diagnosis](HCODEC-EDGE16.md) · [Summary](hcodec-rate/summary.json) · [Verifier](hcodec-rate/verify.py)

**Retain the three-slot pool for further testing.** The combined arm reduced the CPU decode plane pool from 12,256 to 9,192 KiB. Chrome presented 59.76 fps with no stripe detected in the stream. H.264 still averaged 4.236 Mbps. Neither playback P95 nor text contrast improved. The default driver and OneKVM remain unchanged.

![H.264 rate breakdown, Chrome presentation, P95 and quality](hcodec-rate/rate.svg)

## Experiment

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. The [same 12-frame desktop](hcodec-tail320/scene.bin.gz) loops dense text and animated charts at 1920×1080, 60 fps, MJPEG 4:2:2. Mode 3 VDEC and two CPU workers with original luma feed HCODEC through DMA-BUF, then WebRTC to Windows Chrome. Real hardware, synthetic input. The camera stream stayed closed. Scheduling and drops can change which frames get encoded.

Both P1 and later pictures use ME step 2 at 320, P QP capped at 50. No luma correction or reconstruction readback. Fixed vmalloc CAPTURE, eight-frame RTP queue and default scheduling. GOP 240, forced refresh every 90 encoded frames from 720 through 3600. Periodic IDR cap 34, requested forced cap 32 with guard floor 40 and controlled retry.

- A1 → W changes inter cost under pressure. A2 → F tests residual filtering instead. Both account for actual bytes including IDR headers, subtract 6,250 bytes per frame and clamp debt to 0–375,000 bytes. Enter above four frame budgets and exit at zero. Act only on ordinary P pictures at QP 50, leaving QP feedback intact. W lowers inter weight from 0x520 to 0x180. F uses the existing disabled IGNORE_CONFIG register pair and resets both on all other pictures.
- L raises the LAN RTP payload limit from 1,150 to 1,350 bytes only. M replaces two buffers per CPU worker with three shared slots only. Compare L and M separately against A1 on the same first build. They ran sequentially in another session, so cross-session noise applies. L versus M changes two variables. The second build changes the rate action and pins its new module hash.
- A3 → J repeats the control and combines F, L and M. Each pair took about 137 seconds with roughly a minute per arm. The three controls show run-to-run variation. Small differences need replication.

## Live playback

| Arm | H.264 Mbps | RX Mbps | Encode fps | View fps | P50 ms | P95 ms | Input loss |
|---|---:|---:|---:|---:|---:|---:|---:|
| A1 | 4.238 | 4.298 | 58.89 | 58.79 | 95.15 | 104.05 | 1.87% |
| W | 4.272 | 4.294 | 59.48 | 59.48 | 93.29 | 100.49 | 0.89% |
| L | 4.289 | 4.308 | 59.69 | 59.59 | 93.11 | 106.01 | 0.54% |
| M | 4.320 | 4.339 | 59.91 | 59.86 | 92.14 | 100.71 | 0.18% |
| A2 | 4.270 | 4.300 | 59.58 | 59.55 | 92.15 | 98.29 | 0.73% |
| F | 4.215 | 4.222 | 59.72 | 59.66 | 91.02 | 98.62 | 0.50% |
| A3 | 4.280 | 4.302 | 59.67 | 59.67 | 90.99 | 95.59 | 0.58% |
| J | 4.236 | 4.256 | 59.81 | 59.76 | 91.24 | 98.18 | 0.34% |

RX uses the Chrome inbound video byte delta over a different window from the elementary stream. Their difference cannot isolate protocol overhead. View fps counts presentation callbacks. Delay matches RTP timestamps from replay source to clock-aligned expected display, excluding designated quality samples. It omits physical HDMI capture and display scanout. Input loss includes all pre-encode drops.

## Why the 3 Mbps target is missed

At 60 fps the budget is 6,250 bytes per frame. The existing controller budgets four shares per IDR and one per P over GOP 240, about 6,172 bytes per P. It adjusts every eight P pictures with a dead band of 87–115%. IDRs cost much more and extra refreshes do not reduce that P allowance. In A1, P alone cost 3.636 Mbps and 3,147 of 3,787 P pictures reached the ceiling. Even eliminating keyframe bytes or transport overhead cannot close the gap at this P cost.

| Arm | IDR Mbps | P Mbps | P actual B | P budget B | P mean QP | At cap / P | Hits | Seconds over / total | 1 s P95 Mbps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 0.602 | 3.636 | 7794 | 5140 | 48.53 | 3147/3787 | 0 | 62/64 | 4.94 |
| W | 0.616 | 3.656 | 7758 | 5059 | 48.20 | 2973/3741 | 2942 | 61/63 | 4.95 |
| L | 0.631 | 3.658 | 7737 | 5011 | 48.50 | 3090/3810 | 0 | 60/64 | 4.89 |
| M | 0.631 | 3.688 | 7772 | 4991 | 48.28 | 3105/3825 | 0 | 63/64 | 4.91 |
| A2 | 0.614 | 3.656 | 7747 | 5056 | 48.35 | 3023/3751 | 0 | 61/63 | 4.93 |
| F | 0.615 | 3.600 | 7610 | 5042 | 48.41 | 3036/3756 | 3004 | 61/63 | 4.82 |
| A3 | 0.616 | 3.663 | 7750 | 5043 | 48.31 | 3021/3749 | 0 | 61/63 | 4.92 |
| J | 0.631 | 3.605 | 7608 | 5000 | 48.36 | 3091/3819 | 3058 | 62/64 | 4.87 |

P budget divides the remaining target bytes after all actual IDRs by the encoded P count. One-second bins begin at first PTS and exclude the incomplete tail. Hits come from the driver setup counter.

## Image quality and deadlines

| Arm | PSNR dB | Min dB | SSIM | Text | Stripe / all | P1 P95 ms | P P95 ms | Late P / P |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 25.703 | 25.43 | 0.94791 | 77.617% | 0/3824 | 17.69 | 16.82 | 254/3787 |
| W | 25.780 | 25.11 | 0.94912 | 77.878% | 0/3778 | 19.78 | 16.73 | 200/3741 |
| L | 25.717 | 25.19 | 0.94805 | 77.657% | 0/3848 | 17.50 | 16.63 | 177/3810 |
| M | 25.748 | 25.28 | 0.94844 | 77.551% | 0/3863 | 17.71 | 16.59 | 155/3825 |
| A2 | 25.882 | 25.46 | 0.95056 | 77.630% | 0/3788 | 18.00 | 16.66 | 184/3751 |
| F | 25.492 | 25.00 | 0.94710 | 77.570% | 0/3793 | 16.96 | 16.63 | 166/3756 |
| A3 | 25.812 | 25.28 | 0.94921 | 77.841% | 0/3786 | 18.07 | 16.64 | 177/3749 |
| J | 25.470 | 24.86 | 0.94751 | 77.273% | 0/3857 | 17.50 | 16.64 | 183/3819 |

Two WebCodecs acceleration preferences cross-check frames 720–2159. Scores cover 16 consecutive P1–P60 windows, 960 pictures per arm. PSNR pools squared errors over 130,560 luma samples per picture. SSIM uses the same grid after scalar FFmpeg decoding. Text is signed contrast retention across 6,302 static text gradients. Full-stream decoding separately tests row-zero peaks above 200 on this dark margin. Late means a full encode call over 1/60 second. Average throughput does not guarantee individual deadlines.

## Memory and sender

| Arm | CPU | RSS MiB | Pool KiB | CMA successes | Min free MiB | Median after 5 s MiB | Packets / IDR | Write ms | Jitter buffer ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 126.6% | 59.6 | 12256 | 29 | 29.230 | 29.36 | 112.8 | 18.65 | 18.93 |
| W | 126.2% | 59.8 | 12256 | 29 | 29.320 | 29.43 | 113.0 | 23.80 | 16.07 |
| L | 125.5% | 60.4 | 12256 | 29 | 1.344 | 28.84 | 96.1 | 19.79 | 14.84 |
| M | 126.5% | 59.4 | 9192 | 26 | 5.879 | 6.00 | 112.8 | 19.41 | 15.22 |
| A2 | 126.5% | 58.7 | 12256 | 29 | 0.391 | 1.95 | 112.5 | 17.99 | 14.77 |
| F | 125.9% | 58.9 | 12256 | 29 | 0.316 | 1.38 | 112.6 | 20.01 | 14.92 |
| A3 | 127.1% | 58.4 | 12256 | 29 | 1.996 | 2.00 | 112.7 | 18.18 | 14.91 |
| J | 125.5% | 59.9 | 9192 | 26 | 5.648 | 5.76 | 96.1 | 16.89 | 14.26 |

CPU includes replay and engine, with 100% per core. Write times and packets average the same 16 scheduled refreshes. Plane lengths are 2,088,960, 522,240 and 522,240 bytes, each rounded up to a 4 KiB page. One fewer slot saves 3,064 KiB, 25% of this pool. Only checkout is locked. Each frame holds its slot through encoder dequeue or discard. Free CMA samples at 4 Hz reflect system-wide activity including movable pages. Subtracting minima cannot measure the allocation. The 1,350-byte payload was tested only on this LAN.

## Decision and recovery

W used 0.8% more bandwidth than A1. F saved 1.3% versus A2 at a cost of 0.39 dB over P1–P60. L reduced packets per scheduled IDR without lowering playback P95. J saved 1.0% versus A3 and lost 0.568 percentage points of text contrast. P1 encode P95 improved by 0.57 ms but still exceeded 16.67 ms. Playback P95 rose 2.59 ms. With only 58–59 samples per arm and median clock calibration half-RTT of 3.2–3.65 ms, these small shifts are inconclusive. J had only six delay samples near refreshes. A follow-up should pair receive, decode and display timestamps continuously on identical frames.

Across 30,537 frames in eight complete arms there were zero stripes, encode errors, retries, kernel warnings, CMA allocation failures or RTP queue drops. Chrome reported no packet loss or freezes. Peak temperature was 58°C. J still averaged 7,608 bytes per P against roughly 5,000 available. That needs about a further 34% reduction. A hard ceiling warrants testing macroblock budgeting or reduced input complexity. Keep both rate actions off.

An earlier combined attempt tripped the 70°C or 128 MiB available-memory guard and restored stock at 119.587 seconds. The last host sample was 57°C and 132,516 KiB available, near the memory threshold. The triggering values were not logged. The entire attempt is retained as cutoff and excluded. Clearing experiment tmpfs files restored about 815 MiB available. Both arms then completed under unchanged guards. Stock meson_vdec was restored after each pair. Candidate modules, probes and temporary device directories were removed. Capture stayed MJPEG 1080p30. OneKVM 0.2.9 was healthy with unchanged start time and zero restarts. Services, kernel and DTB were untouched.

## Reproduction

Run `python3 -B docs/n1-codec/hcodec-rate/verify.py` from the repository on Linux. The offline verifier reconstructs the patch chain in a temporary tree, checks source digests, guard and rollback simulations, validates numeric traces and regenerates the summary and chart for comparison. No module loading. See [first build](hcodec-rate/budget.patch), [second build delta](hcodec-rate/filter.patch), [shared pool](hcodec-rate/pool.patch), [controller delta](hcodec-rate/lab.patch) and [second module binding](hcodec-rate/filter-lab.patch). Packet sizing reuses N1_TAIL_LAN. Pair choices were 600601, 602604, 600601 and 600607, switching to the second build for the last two. Each manifest describes its first pair. Repeats change only the choice file and its digest. Only experimental diffs and numeric records are published. No modules, raw video or credentials.
