# Independent N1 video service architecture

[VB2 completion and software decoder readiness](HCODEC-HANDBACK.md)

[QBUF timing and event deferral](HCODEC-EVENT.md)

[P1 protection, adaptive deferral and OUTPUT dequeue timing](HCODEC-PHASE.md)

[Software decode scheduling, task contention and encoder latency](HCODEC-YIELD.md)

[CPU contention, IRQ time and adaptive refresh under pressure](HCODEC-PRESSURE.md)

[All-P traces, completion wakeups, epoll and scheduler slices](HCODEC-NOTIFY.md)

[CMA lifetime and P-frame deadlines under dual priority](HCODEC-CMA.md)

[From IRQ to encoder wakeup, N1 workqueue and CPU affinity tests](HCODEC-WAKE.md)

[P1 tail latency, keyframe pacing and Chrome presentation](HCODEC-PACE.md)

[IDR budget forecasting and the P1 QP transition](HCODEC-LOOK.md)

[Macroblock control, static recoding and text quality](HCODEC-MB.md)

[H.264 overshoot, playback latency and CMA](HCODEC-RATE.md)

[Bright top edge and QP 50 guard](HCODEC-EDGE16.md) · ME 320 throughout, with frame-by-frame reconstruction checks.

[Five ordinary P thresholds and the bright top edge](HCODEC-ORDINARY-SWEEP.md) · P1 fixed at 320, continuous P1 through P60 quality and Chrome playback.

[ME 320 on ordinary P pictures](HCODEC-ALLP320.md) · Timing, text sharpness and Chrome presentation on identical replay input.

[ME 320 under load](HCODEC-TAIL320.md) · Dequeue, worker and RTP timing with separate P1 and ordinary P results.

[P1 threshold and scheduling tests](HCODEC-ME-SCHED.md) · ME 160–320, affinity and nice with vmalloc and an eight-frame RTP queue.

[ME 160 copy and RTP stall study](HCODEC-EGRESS.md) · With vmalloc CAPTURE, mean P1 user copy fell from 2.90 to 0.25 ms.

[P1 motion estimation sweep](HCODEC-ME-SWEEP.md) · At 160, camera P1 averaged 15.48 ms from command to IRQ and 18.28 ms per call, still over the 60 fps budget.

[HCODEC macroblock progress and ME tests](HCODEC-INSIDE.md) · P1 command to IRQ fell by 7.07 ms in the sampled pair and remained above the 60 fps budget.

[Five forced IDR QPs and a P1 transition](HCODEC-QP-SWEEP.md) · QP 40 was the lowest passing setting on the fixed fixture. Includes QP replay and browser quality.

[Adaptive IDR protection and one retry](HCODEC-ADAPTIVE-IDR.md) · All ten camera stalls recovered. Ordinary scenes kept QP 32. P1 still exceeded budget. Opt-in only.

[Forced IDR timeouts and optional guard](HCODEC-EIO.md) · Two live failures stalled at state 5. QP 44 passed the reproducer with quality and playback trade-offs. Off by default.

[P1 motion estimation, macroblock and Skip trials](HCODEC-ME.md) · Combined mean 22.36 → 19.63 ms, still over 16.67 ms. Experimental switches default off.

[Forced IDR cap 34 → 32](HCODEC-FORCE32.md) · P1 peaked at 26.53 ms and missed all 33 deadlines. IDR luma PSNR gained 1.68 dB with zero CMA allocation failures.

[Forced IDR cap trial](HCODEC-FORCED.md) · P1 took 30.7% less time on average but missed all 33 deadlines. IDRs improved and overall latency increased.

[IDR quality and on-demand refresh](HCODEC-IDR.md) · The standalone engine presented 59.61 fps at 28.7% lower receive bitrate. P1 still exceeded budget. Opt-in only.

[First P frame QP experiment](HCODEC-P1.md) · Keep disabled. P1 output shrank 65.7%, P2 missed all 62 deadlines and median browser latency rose 26.80 ms.

[1080p60 live capture and WebRTC](VDEC-PSCALE-LIVE.md) · Mode 3 with raw CPU output presented 59.43 fps and gained 10.09 dB in sampled luma PSNR. Receive bitrate and latency rose. Every first P after a periodic IDR exceeded budget.

[中文](ARCHITECTURE.zh-CN.md) · [Independent service source bundle](n1-codec-source.tar.gz)

**[Direct camera switch and UI preview](UVC-CONSOLE.md)** · Off by default, for 1080p30 hardware mode. The `ea3fae1` bundle passed idle checks on one N1. Live streaming on that build remains unverified.

[Hybrid sharpness experiment and encoder wait analysis](VDEC-PSCALE-SHARP.md) · [PSCALE desktop test · +8.21 dB Y PSNR and 12.09% less encode time with alternating uncorrected inputs](VDEC-PSCALE-ABA.md) · Off by default.

[HCODEC workspace candidate and offline tests (20 → 17 MiB, off by default)](HCODEC-WORKSPACE.md)

**[Direct UVC hardware path](UVC-DIRECT.md)** · [Standalone patch](uvc-direct.patch)

With exclusive access to an idle camera, VDEC and HCODEC processed all 1,440 frames at 1080p30. Chrome presented 29.99 fps. This experiment bypasses the OneKVM input path described below. The installed service is unchanged.

**[Adaptive luma and 30-minute Chrome capture test](ADAPTIVE-60.md)** · [Candidate patch](hcodec-adaptive-luma.patch) · [Timeline](hcodec-adaptive-30min.svg)

On 2026-12-20, the direct 1080p60 experiment averaged 57.22 fps presented in Chrome and 59.81 fps in the last 20 minutes. The report covers lower frame rates and quality in the first ten minutes. Filtering defaults to off. OneKVM and the installed service remain unchanged.

Stock OneKVM owns USB capture, KVM controls, and authentication. A separate service on the N1 takes the compressed MJPEG already available over loopback, transcodes it with the GXL hardware, and sends H.264 to a viewer over WebRTC. The control panel and transcoder have their own deployment lifecycle.

![Independent N1 video pipeline and module responsibilities](pipeline.svg)

![Monitoring view on the Phicomm N1](console-demand.png)

The screenshot shows the idle monitor on the physical N1. CPU and memory come from the host. Transcoding metrics populate while the engine is running.

## Live 1080p30 capture to Chrome

Stock OneKVM 0.2.9 was signed in on the same hostname and left in MJPEG mode. Both saved settings and active UVC readback were 1920×1080 at 30 fps. The operator selected hardware decode on the independent console, started transcoding and connected playback. From startup to idle took about 130 seconds. All 101 polls from 24.15 to 129.20 seconds showed RTP delivery. After Stop, the broker reported restoration, the stock decoder was back and the encoder module had unloaded. No live images were recorded.

| Stage | Mean of the sampled rates and timings during delivery |
| --- | --- |
| OneKVM MJPEG over loopback | 29.94 fps, 65.43 Mbps |
| GXL VDEC | 29.93 fps, 29.50 ms per frame, CPU decoding 0 fps |
| DMA-BUF → HCODEC | 29.94 fps encoded, 13.83 ms per frame, 4.04 Mbps video payload |
| WebRTC | 29.82 fps sent, 4.07 Mbps RTP, 0.295 ms per frame to packetize |
| N1 host | Mean CPU usage 29.58% including OneKVM and other services |

The [sample summary](oneKVM-webrtc-1080p30.json) uses arithmetic means of rates read roughly once a second, including the first partial second of transmission. H.264 video payload was about 93.8% smaller than MJPEG. The CPU still handles USB, loopback I/O, scheduling and networking. The independent service cgroup peaked at 31.17 MiB and measured 14.07 MiB after Stop. This excludes OneKVM and some kernel allocations. The run did not compare whole-host memory under matched load. Close redundant stock previews to avoid sending MJPEG to the same desktop in parallel.

Three foreground samples in Windows Chrome showed 30.4, 29.3 and 30.4 fps presented. The final sample reported zero cumulative packet loss, frame drops and freezes. Jitter buffer residence ranged from 30.6 to 38.5 ms and RTT was 1 ms in all three samples. This short run did not establish HDMI-to-display latency, the HDMI source model, or sustained 60 fps.

### Encoded frames but a black player

When encoded output is near 30 fps but packetization and transmission stay at zero, check that playback was requested. The original systemd unit allowed only UNIX, IPv4 and IPv6 sockets. Local interface enumeration failed with Linux error 97. The same N1 relay and synthetic signaling returned zero host ICE candidates under the original rules and 26 with `AF_NETLINK` added, including the LAN address. The count will vary by system.

The bundled `systemd/on-demand.conf` now adds `RestrictAddressFamilies=AF_NETLINK` to the existing allowlist. On an older installation, stop transcoding and add the line under `[Service]` in a separate systemd drop-in. Preserve the existing IP restrictions, LAN allowlist and device isolation. Reload the systemd configuration, restart only `n1-codec.service` and refresh the console. The player distinguishes a missing candidate, a connection timeout and a connected session with no first frame. For interrupted input check that OneKVM is still in MJPEG mode.

## 1080p30 decoder comparison and 1080p60 hybrid test

The 30 fps runs used the same capture and Chrome playback settings in consecutive sessions. The 60 fps test was separate, with stock OneKVM in MJPEG mode. CPU is the sum of cgroup CPU time for the independent service and OneKVM, normalized to 100% per core. PSS sums proportional process memory. The exported DMA-BUF total is system-wide and can overlap with PSS.

| Metric | 1080p30 CPU decode | 1080p30 Hardware decode | 1080p60 Hybrid |
| --- | ---: | ---: | ---: |
| Polling span after the first RTP sample | 70 s | 67 s | 46 s |
| Mean MJPEG arrival | 30.00 fps | 29.98 fps | 57.66 fps |
| Mean H.264 output | 29.99 fps | 29.97 fps | 40.39 fps |
| Mean time per H.264 encode | 13.41 ms | 13.51 ms | 24.66 ms |
| Chrome foreground presentation | 29.90 fps | 29.95 fps | 40.61 fps |
| Combined CPU | 122.90% | 54.96% | 166.25% |
| Combined mean PSS | 122.65 MiB | 122.13 MiB | 125.04 MiB |
| System-wide exported DMA-BUF | 11.97 MiB | 15.94 MiB | 27.91 MiB |

At 30 fps, hardware decode cut combined CPU time by 55.3%. Mean video payload fell from 56.51 Mbps MJPEG to 3.52 Mbps H.264, a 93.8% reduction. The browser's P95 frame interval was 37 ms in both 30 fps runs. Their longest observed intervals were 84.9 ms with hardware and 102.9 ms with CPU decoding. Process memory fell slightly while exported DMA-BUF grew by about 4 MiB. These counters do not establish a reduction in total physical memory.

At the 60 fps setting, active UVC readback was 60 fps and arrival peaked at 60.09 fps. One interval showed 29.9 fps hardware and 26.9 fps CPU decoding. The CPU handles distinct input JPEGs. H.264 encoding averaged 24.66 ms against a 16.67 ms frame budget. Transcoding dropped 17.23 frames per second on average. The RTP send queue reported zero drops. The test ended with stock drivers and 1080p30 MJPEG restored. Sustained 1080p60 output remains unverified.

The browser now reports foreground presentation cadence from consecutive video callbacks, counts skipped callbacks separately and measures no interval across a visibility change. The JPEG reader uses bounded HTTP chunk hints for preallocation and cross-checks framing against the MIME delimiter. On a synthetic N1 loopback test with 200 KiB parts, traced Python allocations peaked at 424.65 KiB, down from 520.31 KiB. Reader CPU time stayed similar. This excludes pixel decoding and DMA allocations.

[30 fps decoder comparison](comparison-1080p30.json) · [60 fps hybrid measurements](hybrid-1080p60.json)

A second 1080p60 trial assigned a stable encoder input index to each DMA-BUF set so V4L2 could reuse its imports. The driver and firmware were the same. This trial averaged 39.64 fps for H.264 output and 39.60 fps for Chrome presentation. Encoder submission, including QBUF, averaged 0.164 ms. From submission to both dequeue completions took 24.81 ms. That interval includes driver scheduling and hardware processing. The two runs had different content and input timing. Reusing imports did not get this setup closer to 60 fps, so the experimental engine was reverted.

An opt-in hybrid-mode build gives two software JPEG workers a shared pool of three I420 frames. A worker holds each frame until it is discarded or returned by HCODEC. At 1080p the requested software-buffer capacity drops from 11.95 to 8.96 MiB. The console reports the pool size and counts frames that could not obtain a buffer. The queue model uses averaged timing from both live 60 fps inputs. With the new pool it produced essentially the same number of encoded frames as the four-buffer configuration across the tested speeds. This candidate passed ARM64 build and offline tests. The change in physical memory and actual output cadence still require a device measurement. [Queue model results](hybrid-cpu-pool-replay.json) · [Source and anonymized timing inputs](hybrid-cpu-pool-source.tar.gz).

A separate diagnostic measures whether the GXL decoder can begin processing a new compressed buffer sooner when two inputs are queued. It tests queue depths 1, 2 and 1 on the same VDEC stream, using the same two compressed input slots and four firmware-required capture slots. It validates input indices, output timestamps and plane metadata and measures both throughput and per-frame wait. The ARM64 build and offline result checks passed. Device testing is pending. [VDEC diagnostic source and fixtures](vdec-queue-diagnostic-source.tar.gz).

### VDEC segment timings · 2026-12-19

The N1 processed three synthetic 1080p workloads with one MJPEG buffer in flight. The diagnostic paired 64 V4L2 completions with the kernel events in each workload after eight warm-up frames. Entries are medians in milliseconds. Each stage was summarized independently.

| Interval | Desktop 4:2:0 | Desktop 4:2:2 | Heavy texture 4:2:2 |
| --- | ---: | ---: | ---: |
| Userspace submission to decoded dequeue | 22.61 | 28.22 | 47.87 |
| Userspace submission to parser entry | 0.56 | 0.58 | 1.36 |
| ESParser entry to return | 0.79 | 0.83 | 2.36 |
| ESParser return to VDEC completion interrupt | 20.84 | 26.27 | 43.40 |
| VDEC interrupt to IRQ-thread entry | 0.10 | 0.11 | 0.11 |
| IRQ-thread entry to userspace dequeue | 0.26 | 0.26 | 0.29 |
| Dequeue to firmware buffer recycle | 5.24 | 5.24 | 5.81 |
| Dequeue to firmware buffer recycle P95 | 9.71 | 9.45 | 9.47 |

The ESParser-return-to-interrupt interval accounts for roughly 93% of the 4:2:2 desktop result. This interval brackets the remaining decoder and firmware work, including any device-side waiting. It does not separate entropy decoding, chroma processing, memory access or firmware scheduling. No separate JPEG-header preparation timing passed alignment, so input copy, preparation and submission remain grouped. The sample sets are synthetic and explain the dominant stage under the tested conditions. The earlier live 32.29 ms result was a separate measurement. The kernel clock framework reported `vdec_1` enabled at 666.67 MHz during all three runs. The recycle timer appeared after dequeue in the single-input test. Its effect when all four output slots are occupied still needs a coupled decode-and-encode test.

The successful run took 10.44 seconds. The locally verified MJPEG module was temporarily loaded, the original module was restored, all test probes were removed and OneKVM 0.2.9 health passed. [Numeric results](vdec-segments-1080p.jsonl) · [Diagnostic overlay and synthetic inputs](vdec-segments-source.tar.gz).

### VDEC JPEG complexity and four-slot pressure · 2026-12-19

The Phicomm N1 (`6.18.65-ophub`, ARM64) decoded three baseline 1920×1080 4:2:2 JPEGs made from identical RGB pixels. The generator varied only Pillow's JPEG quality setting, using fixed default Huffman tables. Each case matched 64 frames after eight warm-up frames, with one JPEG in flight. The kernel clock framework reported `vdec_1` enabled at 666.67 MHz throughout. Each interval was summarized independently.

| JPEG quality | File bytes | Submit to decode dequeue P50 / P95 (ms) | ESParser entry to return P50 (ms) | ESParser return to VDEC IRQ P50 (ms) |
| --- | ---: | ---: | ---: | ---: |
| 25 | 184,642 | 27.93 / 28.75 | 0.74 | 26.22 |
| 55 | 315,597 | 34.56 / 35.80 | 1.16 | 32.21 |
| 90 | 622,750 | 47.20 / 48.92 | 2.19 | 43.40 |

Q90 added 19.28 ms to the median submit-to-dequeue interval over Q25. The post-parser interval accounted for 17.18 ms of that increase. The IRQ-to-thread median stayed near 0.10 ms. With a slot available, that post-parser interval tracks JPEG complexity. The quality setting changes quantization and the compressed stream together. These traces give no separate timing for entropy decoding, IDCT, chroma scaling or firmware-side memory access.

The DMA-BUF VDEC → HCODEC test held three, four, then three of the same four allocated VDEC capture slots, using Q55 in all phases. In each iteration it submitted the next JPEG while sending the oldest held frame to HCODEC. It returned that slot with `QBUF` only after dequeuing the consumed encoder input and encoded output. Each phase matched 40 frames after eight warm-up frames. HCODEC used a 60 fps setting, requested 3 Mbps, GOP 30 and initial IDR QP 32 throughout. The 60 fps value is an encoder setting. Values below are in milliseconds unless shown as counts.

| Interval or count | Three held, before | Four held | Three held, after |
| --- | ---: | ---: | ---: |
| Submit to decode dequeue P50 / P95 | 34.83 / 35.97 | 59.88 / 61.11 | 34.53 / 35.42 |
| ESParser entry to return P50 | 1.30 | 1.25 | 1.31 |
| ESParser return to VDEC IRQ P50 | 32.06 | 57.36 | 32.06 |
| HCODEC start to return initiation P50 | 18.49 | 18.63 | 17.98 |
| Slot return initiation to recycle callback P50 / P95 | 4.35 / 8.97 | 6.55 / 9.62 | 5.01 / 9.28 |
| ESParser entry to recycle callback P50 | 21.89 | 25.21 | 23.51 |
| Recycle callback to VDEC IRQ P50 | 11.49 | 33.37 | 9.83 |
| Decodes using the slot just returned | 0/40 | 40/40 | 0/40 |

With all four slots held, median decode latency increased by about 25.20 ms over the mean of the two three-slot medians. ESParser ran while HCODEC held the oldest slot. In the full case, the median 33.37 ms from the recycle callback to the VDEC IRQ was close to the 33.36 ms from parser entry to IRQ with a spare slot. The recycle trace marks the driver's callback entry just before it writes the firmware mailbox. Both three-slot runs used the already-available slot, so their recycle-to-IRQ entries describe overlap with the older slot's return.

Keeping one slot available to the firmware is the larger latency opportunity when backpressure occurs. Release any superseded frame the encoder never acquired and keep encoder-owned surfaces until its input dequeue. The driver recycle thread sleeps 5–10 ms between polls and checks that the mailbox is clear before recycling. Waking it on a return, with a retry for a busy mailbox, is a separate candidate to measure for tail latency. Even Q25 took 27.93 ms per serial decode, above the 16.67 ms budget for 1080p60. A slot-recycle change alone is therefore insufficient for 60 fps on this fixture.

The successful maintenance run took 19.90 seconds. An earlier attempt stopped at an encoder buffer error and restored the baseline. The successful rerun set the same QP floor for all coupled phases. Both attempts used only synthetic inputs and the previously verified modules. The original decoder was restored, the encoder was unloaded, and OneKVM 0.2.9 reported healthy with its container identity, start time and restart count unchanged. Temporary files and probes were removed. [Numeric results](vdec-complexity-occupancy.jsonl) · [Diagnostic source overlay and fixtures](vdec-complexity-occupancy-source.tar.gz).

For reproduction, extract [the service source archive](n1-codec-source.tar.gz) and overlay the diagnostic archive at its root. The overlay includes the exact JPEGs, their generator, the trace tests and the ARM64 build helper used in this run. `run_complexity.py` expects the verified N1 broker installation from this experiment. It checks the broker, executable, fixtures, drivers and firmware, takes the production hardware lock, and restores the original module before releasing it.

### Reserving a slot and waking the recycle worker · 2026-12-19

**Under sustained slot pressure, reserving one VDEC slot produced the largest gain.** On the Phicomm N1, this change alone raised synthetic H.264 output from 16.69 to 28.48 fps. Adding immediate wakeup brought output to 28.73 fps. Two short passes give limited evidence for a sustained gain of that last 0.25 fps.

| Held slot limit and recycling | Decode P50 / P95 (ms) | Return to recycle P50 / P95 (ms) | Same-frame JPEG to H.264 P50 (ms) | Decode fps | H.264 fps |
| --- | ---: | ---: | ---: | ---: | ---: |
| Four, polling | 59.83 / 60.83 | 6.86 / 9.07 | 258.85 | 16.67 | 16.69 |
| Three, polling | 34.69 / 35.80 | 5.33 / 9.10 | 124.01 | 28.43 | 28.48 |
| Four, immediate wake | 53.24 / 55.75 | 0.14 / 0.30 | 236.78 | 18.63 | 18.63 |
| Three, immediate wake | 34.66 / 35.48 | 0.13 / 0.28 | 123.75 | 28.66 | 28.73 |

Relative to four held slots with polling, reserving one slot saved 25.13 ms per decode, wakeup alone saved 6.59 ms, and the combination saved 25.17 ms. Both four-slot cases reused the slot just returned in 80/80 frames. Both three-slot cases did so in 0/80. A spare surface lets the decoder overlap work with the previous slot's return, explaining why the savings do not add up. Even with both changes the parser-return-to-IRQ interval was about 32.06 ms, above the 16.67 ms interval for 60 fps.

**Timing boundaries.** All cases allocated four capture surfaces and started a new VDEC submission alongside HCODEC processing the oldest held DMA-BUF. Each phase prefilled four frames. Reserve mode returned the fourth at prefill. The harness then retained each replacement after both the new decode and the earlier encode completed. This deliberately sustained a three- or four-frame backlog. Decode spans iteration submission to decoded dequeue. Return spans QBUF initiation to the recycle callback entry. Same-frame time tracks the original JPEG submission through the corresponding H.264 packet, including the artificial queue. The combined saving of 135.10 ms in this measure includes a shorter queue and faster turnover. Capture, OneKVM, transport and browser latency are outside this test.

**Controls.** All phases used the same 315,597-byte 1920×1080 Q55 4:2:2 JPEG. The sampled VDEC clock was 666.67 MHz. HCODEC settings were 60 fps, requested 3 Mbps, GOP 30 and initial QP 32. The same candidate module ran the four cases in table order and then in reverse. Each phase measured 40 frames after eight warm-up frames, for 320 measurements. Each P50 and P95 entry averages the corresponding two phase percentiles. Rates divide 80 actual completions by the two elapsed intervals combined, starting at the last warm-up completion. The optional JPEG preparation probe remained unaligned. All required decode, recycle and encode timings were present.

**Candidate patches and reproduction.**

- Apply the [reserve-one patch](vdec-reserve-one.patch) at the root of the extracted [service source](n1-codec-source.tar.gz). The hardware worker retains at most three decoded surfaces. At capacity it returns the newly decoded, unsubmitted frame and counts a drop. Encoder-owned frames follow the existing lifetime rules. The isolated patch passed native and ARM64 tests. The pressure harness used the same slot accounting. Live drop rate and saturation frequency remain unmeasured.
- Apply the [wakeup patch](vdec-recycle-wake.patch) after the [MJPEG patch](n1-gxl-mjpeg-decoder-experimental.patch) on the [ophub kernel revision](https://github.com/ophub/linux-6.18.y/commit/2d02d0ce29a1672d9326f865dd9be8006cd03e91). The module parameter `mjpeg_recycle_wake` defaults to 0. Setting it to 1 wakes the worker on MJPEG capture returns and retains a 5 ms timeout for a busy firmware mailbox. The N1 build used the matching 6.18.65-ophub headers and passed MODPOST, architecture, dependency and version checks.
- Recompute the [eight phase records](vdec-wake-bench.jsonl) with `python3 summary.py vdec-wake-bench.jsonl` from the [diagnostic archive](vdec-wake-bench-source.tar.gz). Extract this overlay at the root of a fresh service source tree for the benchmark including the reservation logic. The kernel build helper expects the patched `vdec/` sources, the ARM GCC 15.3 toolchain and a readable reference module. The hardware runner checks the specific deployed broker and firmware and takes the hardware lock.

An initial run stopped on incomplete recycle pairing and restored the original driver. Bounding each match by the next dequeue of that slot excluded ambiguous teardown returns. The complete rerun took 26.32 seconds. The stock decoder was restored, the temporary encoder unloaded, and probes and staging files removed. OneKVM 0.2.9 passed its health check with the same container ID, start time and restart count. Both changes are published as candidates.

### Live 1080p60 capture comparison · 2026-12-19

**Neither candidate produced a consistent frame-rate gain under live capture.** The Phicomm N1 read 1920×1080 MJPEG 4:2:2 directly from USB device `345f:2109`. Hardware decoding averaged 59.91 fps in and 31.14 fps out. Hybrid decoding averaged 59.86 fps in and 41.66 fps out. The 16 phases received 4,800 frames and produced 2,922 H.264 frames. UVC sequence gaps, invalid frames and encoder errors were all zero. Input counts measure delivered frames. Image uniqueness was not tested.

| Decode | Candidate | MJPEG kB/frame | H.264 fps | Latency P50 / P95 (ms) | Process CPU | Host CPU | Transcode drops |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hardware | Baseline | 301.9 | 32.55 | 71.28 / 83.82 | 29.15% | 23.41% | 45.83% |
| Hardware | Reserve only | 347.2 | 30.26 | 74.93 / 87.13 | 33.52% | 21.13% | 49.67% |
| Hardware | Wake only | 338.4 | 30.61 | 77.18 / 84.13 | 33.71% | 22.28% | 49.00% |
| Hardware | Both | 327.7 | 31.13 | 77.49 / 83.74 | 33.06% | 20.80% | 48.17% |
| Hybrid | Baseline | 342.3 | 41.87 | 90.48 / 104.21 | 112.34% | 35.05% | 29.83% |
| Hybrid | Reserve only | 347.7 | 42.01 | 89.27 / 104.95 | 111.71% | 34.81% | 29.50% |
| Hybrid | Wake only | 335.5 | 41.09 | 91.04 / 104.36 | 109.40% | 33.57% | 31.00% |
| Hybrid | Both | 327.4 | 41.68 | 89.28 / 103.77 | 109.71% | 32.47% | 30.00% |

**Input complexity matters.** The first hardware baseline averaged 257.2 kB per JPEG and 34.69 fps out. Its second pass averaged 346.5 kB and 30.40 fps. Mean input sizes across all eight reverse-order phases were closer, at 343.7–348.5 kB per frame. In that pass, hardware baseline → both gave 30.40 → 30.32 fps, 74.96 → 82.09 ms P50 and 152 → 151 packets. Hybrid gave 41.65 → 42.09 fps, 90.83 → 88.60 ms and 209 → 213 packets. Short samples with changing content limit attribution of small differences to either patch.

**Where frames dropped.** The maximum number of outstanding userspace surfaces sampled before a hardware decode was three. All reservation phases reported zero `reserve_drops`. The full ring forced in the preceding experiment was absent at these sample points. All 1,156 hardware-mode losses occurred at scheduling. VDEC averaged 32.34 ms and HCODEC averaged 14.61 ms. In hybrid mode, VDEC decoded 1,160 frames and two CPU workers decoded 1,230. The pipeline emitted 1,678. Of the 722 losses, five were at scheduling, five at decode and 712 at the ready queue where a newer frame superseded a pending one or a late timestamp was discarded. Hybrid HCODEC averaged 24.03 ms per frame, close to the output interval at 41.66 fps. Encoder wait, completion order across decoders and ready-frame replacement are the next useful measurements.

**Method.** The same candidate module and engine independently toggled [slot reservation](vdec-reserve-one.patch) and [immediate wakeup](vdec-recycle-wake.patch) under natural load. Both were off for baseline. Each combination in each mode ran for 300 input frames in forward order and another 300 in reverse, including startup and drain. HCODEC used a 60 fps setting, requested 3 Mbps, GOP 60 and DMA import reuse. Rates pool first-to-last completion intervals across passes. Latency spans UVC dequeue to availability of the corresponding H.264 packet at the engine. Each percentile averages the two phase percentiles. Process CPU sums capture and engine user and kernel time divided by elapsed time, with 100% representing one core. Host CPU uses four-core /proc/stat totals including other services, counting I/O wait as idle. Transcode drop rate is one minus encoded frames divided by valid captured frames.

**Reproduction and restoration.** Run `python3 summarize_live.py vdec-live60.jsonl` from the [live diagnostic archive](vdec-live60-source.tar.gz) on the [16 phase records](vdec-live60.jsonl). Extract the [service sources](n1-codec-source.tar.gz), [preceding benchmark overlay](vdec-wake-bench-source.tar.gz) and live overlay in that order. Follow the preceding module and engine build procedure. Build capture with `aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -static -o uvc-pipe uvc-pipe.c`. This diagnostic engine emits only timestamps, sizes and keyframe flags on its output pipe. The isolated run held the hardware lock for the test and completed in 87.94 seconds. Video stayed in memory on the N1. The runner restored 1080p30 and the stock decoder, and unloaded the temporary encoder. Staging files were removed. OneKVM 0.2.9 passed its health check with matching container identity, start time and restart count. Measurements end at local H.264 output.

### HCODEC timing by source and switching pattern · 2026-12-19

**Most of the extra hybrid time falls between encoder command entry and the completion interrupt.** The preceding live run averaged 14.61 ms with hardware decode and 24.03 ms with hybrid decode. Its counters give 0.252 and 0.147 ms for submission, then 14.104 and 23.635 ms waiting for completion. The new instrumented engine and kernel probes reproduced a similar 9.38 ms total gap. Live JPEGs averaged 415–417 kB across phases with changing content. Times below are arithmetic means per encoded frame in ms.

| Live 1080p60 | Outputs | Output fps | Total encode | Input QBUF | Dequeue wait | Command entry to IRQ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hardware, stable slots | 281 | 27.95 | 15.88 | 0.281 | 15.23 | 14.31 |
| Hybrid, stable slots | 399 | 39.46 | 25.26 | 0.200 | 24.72 | 24.44 |
| Hybrid, one slot rebound | 395 | 39.07 | 25.50 | 0.450 | 24.70 | 24.42 |

**Source split.** In hybrid mode with stable slots, 136 VDEC outputs averaged 25.31 ms and 263 CPU outputs averaged 25.23 ms. Excluding keyframes yielded 25.15 and 25.52 ms respectively. None of the 391 P frames finished below 16 ms. The 275 hardware-only P frames averaged 15.73 ms with a 17.27 ms P95. Even the 125 hybrid P frames following another CPU frame averaged 25.63 ms. The current frame's origin alone cannot explain the delay.

**DMA-BUF and cache handling.** Across both hybrid passes, assigning one encoder input index per producer buffer averaged 0.0067 ms per frame inside attach and map callbacks combined. Rebinding a single slot raised this to 0.1824 ms plus 0.0306 ms for unmap and detach. Reuse saved about 0.25 ms in QBUF and 0.24 ms overall. With reuse, three-plane CPU write synchronization averaged 0.019 ms for START and 0.233 ms for END over 351 software decodes, before encoder submission. The encoder thread spent another 0.009 ms per input in vb2_dc_prepare callbacks. These intervals include software and probe overhead. Import and preparation are nested in QBUF. The command interval overlaps dequeue wait.

**One synthetic Q55 JPEG.** V denotes VDEC output, C denotes libyuv output, and X is an exact copy of the three V planes in independent CMA buffers. Decode and copying finished before measurement. Each pattern used a fresh encoder session with eight warm-up frames and 48 measured P frames, giving 96 measurements across both passes. HCODEC requested 3 Mbps and GOP 60. The synthetic initial IDR QP floor was 38 with subsequent QP selected by rate control.

| Repeated sequence | Total ms | Command to IRQ ms | Mean bytes/frame | Mean QP |
| --- | ---: | ---: | ---: | ---: |
| V, hardware only | 18.31 | 17.00 | 3,409 | 28.48 |
| C, software only | 18.94 | 17.70 | 4,613 | 28.60 |
| VX, identical pixels across buffers | 18.26 | 17.01 | 3,410 | 28.48 |
| VC, switch every frame | 25.25 | 23.28 | 31,520 | 43.58 |
| CX, different pixels in two CMA buffers | 25.93 | 24.06 | 32,748 | 43.58 |
| VVCC, switch every two frames | 23.59 | 21.83 | 20,286 | 42.62 |
| VC, one slot rebound | 25.91 | 23.28 | 31,544 | 43.58 |
| VY, substitute only software luma on alternate frames | 25.25 | 23.30 | 28,179 | 42.62 |
| VU, substitute both software chroma planes on alternate frames | 20.24 | 18.86 | 9,679 | 41.58 |

VC cost 6.99 ms more than VX. Changing luma alone reproduced nearly the entire difference. Within VVCC, the second frame from each source averaged 21.43 ms while the first after a switch averaged 25.74 ms, a 4.31 ms difference. Sampled mean absolute differences across the visible Y, U and V planes were 6.19, 2.08 and 2.57 levels on an 8-bit scale. The results support higher inter-frame prediction and rate-control costs when reconstructed pixels differ between decoders. The probes include command setup, device execution and interrupt latency. They cannot attribute the full live gap to a specific firmware operation. Even VX averaged over 16 ms in the command interval. Sustained sub-16 ms hybrid encoding remains unachieved.

**Verification and reproduction.** Live tests ran hardware reuse, hybrid reuse and hybrid rebinding, then repeated in reverse with 300 inputs per phase and two CPU workers for hybrid. The 1,800 inputs had zero UVC sequence gaps, invalid frames or encoder errors. Userspace timings cover all 1,075 live and 864 synthetic outputs. Kernel averages exclude six live first frames and one synthetic chroma-control frame without unique event pairs. A synthetic C first IDR failed once each at floors 32 and 38. The runner restored the baseline both times. The table uses complete phases at 38, with the outstanding C and V repeats completed after the plane tests. Each run restored 1080p30 and the original decoder, unloaded the temporary encoder and verified OneKVM 0.2.9 container identity, start time and restart count. Probes and staging files were removed.

Download the [per-frame numbers](hcodec-source-switch.jsonl.gz) and [diagnostic overlay with fixture](hcodec-source-switch-bench.tar.gz), then run `python3 summarize.py hcodec-source-switch.jsonl.gz`. Extract the overlay at the root of the clean [service source](n1-codec-source.tar.gz) and use the preceding capture and engine build steps. The runner verifies the specific N1 broker, modules and firmware. Its default path runs live and sequence tests. The `--controls-only` path runs the supplemental plane tests plus C and V. Frame intervals are in nanoseconds. Only timing and QP are retained from driver events. Live media remained in memory on the N1.

### Hybrid luma matching and the 16 ms target · 2026-12-19

**Result.** In two short 1080p60 runs with the N1 directly reading a capture card, hybrid HCODEC time averaged **13.855 ms** with a **15.341 ms** P95 after matching. Of 596 outputs, 575 finished below 16 ms. The two passes delivered 299 and 297 frames from 300 inputs each. Strict alternation on a synthetic image with dense texture still averaged **23.448 ms**. The candidate softens horizontal detail. It defaults to off and was left out of the installed service.

#### What differs between the decoders

We predicted VDEC luma from CPU output at 135,324 interior points in a synthetic 4:2:2 Q55 JPEG. Fitting only gain and offset gave a root mean square error of 12.66 luma levels. A 5×5 neighborhood reduced that to 0.475. The left, center and right coefficients on the current row were 0.2504, 0.5002 and 0.2503 with an intercept near 0.42. This describes the observed response. The exact firmware stage responsible remains unknown.

After libyuv produces I420, before edge padding and DMA-BUF write completion, the candidate applies `Y' = (left + 2×center + right + 2) >> 2` in place. It replicates edge pixels and preserves flat fields. Only visible CPU luma changes. Chroma and VDEC frames stay untouched. AArch64 NEON processes 16 pixels at a time, retaining the original preceding vector, with a scalar tail and no extra frame buffer. Smaller edge changes between alternating frames could reduce inter-frame coding work. The measurements support that explanation, though we did not count internal search operations.

#### Consistency and fidelity

| Same JPEG | CPU vs VDEC Y MAE, raw → matched | Pair PSNR, dB | Pair SSIM | CPU vs pre-JPEG PSNR, dB | CPU vs pre-JPEG SSIM |
|---|---:|---:|---:|---:|---:|
| Q55 texture, fit | 6.094 → 0.410 | 25.00 → 51.87 | 0.9403 → 0.9994 | 29.78 → 25.06 | 0.9846 → 0.9375 |
| Same scene Q25 | 5.435 → 0.179 | 25.63 → 55.19 | 0.9454 → 0.9996 | 24.89 → 23.82 | 0.9524 → 0.9171 |
| Same scene Q90 | 6.007 → 0.819 | 25.44 → 48.67 | 0.9427 → 0.9993 | 41.34 → 25.46 | 0.9987 → 0.9431 |
| Desktop Q80 without noise patch | 2.178 → 0.122 | 30.40 → 56.54 | 0.9809 → 0.9996 | 38.48 → 30.21 | 0.9969 → 0.9799 |
| Capture card, 6 paired frames | 2.928 → 0.144 | 26.66 → 52.10 | 0.9682 → 0.9990 | Unavailable | Unavailable |

The live pair's luma MAE fell **95.1%**, while desktop PSNR against the original fell **8.27 dB**. Fine text and vertical edges may soften. The synthetic reference is Pillow Y from the RGB image before JPEG compression. Metrics cover the full visible 1920×1080 luma plane. PSNR uses peak 255 and pooled MSE. SSIM averages non-overlapping uniform 8×8 windows with population moments. Each live JPEG was decoded twice in a separate quality pass outside the timed stream. Final H.264 reconstruction quality and browser appearance remain unmeasured.

#### Fixed-picture alternation

V denotes VDEC and C denotes CPU. Each session reused predecoded Q55 buffers. VC alternates strictly. We ran the sequence forward and in reverse, opening a fresh encoder each time and measuring 48 P frames after eight warm-ups. The initial IDR QP floor was 38, with subsequent QP chosen by rate control. Requested rate was 3 Mbps with GOP 60.

| Input | HCODEC mean / P95, ms | Command to IRQ, ms | Below 16 ms | Bytes / P frame | Mean QP |
|---|---:|---:|---:|---:|---:|
| V | 17.909 / 20.148 | 17.006 | 26/96 | 3,409 | 28.48 |
| VC raw | 25.109 / 27.090 | 23.294 | 0/96 | 31,532 | 43.58 |
| VC matched | 23.448 / 25.408 | 21.737 | 0/96 | 10,028 | 43.56 |

Matching saved **1.661 ms** and reduced bytes per P frame by **68.2%**. Repeating the same V frame already exceeded 16 ms on average with this noise patch. Chroma differences and rounding residuals remain after matching Y.

#### Live capture

Phicomm N1, S905D/GXL, Linux 6.18.65-ophub. Each pass captured 300 UVC MJPEG 4:2:2 inputs over about five seconds. The order was hardware, hybrid raw, hybrid matched, then the reverse. All used stable DMA-BUF slots, no extra reserved VDEC slot and two CPU workers in hybrid mode. Matching was the only configuration change between hybrid arms. Each pass sampled a new live interval, so scene content could vary.

| Mode | HCODEC mean / P95, ms | Command to IRQ, ms | Below 16 ms | Output fps | Drops / 600 | Process CPU | Bytes / frame | H.264 Mbps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Hardware | 14.602 / 15.712 | 12.931 | 310/324 | 32.39 | 276 (46.00%) | 32.44% | 8,279 | 2.146 |
| Hybrid raw | 23.243 / 28.638 | 22.525 | 6/432 | 42.86 | 168 (28.00%) | 108.43% | 17,921 | 6.145 |
| Hybrid matched | 13.855 / 15.341 | 13.169 | 575/596 | 59.95 | 4 (0.67%) | 112.57% | 8,983 | 4.308 |

- HCODEC time fell **9.388 ms (40.4%)**, including a 9.356 ms reduction from command to IRQ. Hybrid VDEC P frames fell from 23.442 to 13.885 ms and CPU P frames from 23.271 to 13.715 ms. Of 586 matched P frames, 578 followed a switch in source. Mean QP fell from 48.08 to 21.39 with rate control active. Bytes per output fell 49.9%, with 7,741,666 vs 5,354,101 bytes across the two passes per arm. Payload rate fell 29.9% and remained above the requested rate.
- Across 303 corrections, thread CPU time averaged **2.017 ms** with a **2.456 ms** P95. Elapsed time averaged **2.074 ms** with a **2.630 ms** P95. Matching alone consumed 5.87% of one core. Combined capture and engine CPU rose 4.14 percentage points with 100% representing one core. System busy time rose from 33.33% to 34.87%. Correction and encoding can overlap.
- UVC dequeue to local receipt of a complete H.264 packet fell from 88.72 / 87.16 to 47.33 / 47.18 ms at the median in the two passes. P95 fell from 102.50 / 101.71 to 64.25 / 60.80 ms. The raw hybrid arm dropped 168 ready frames. The matched arm dropped three ready frames and one at scheduling. All performance passes had zero UVC sequence gaps, invalid inputs and encode errors.
- HCODEC time includes submission, waiting and completion, including live keyframes. Command to IRQ is a subinterval with 1,346 complete pairs among 1,352 live outputs. All frames contribute to total times. Output fps divides summed output intervals by summed first-to-last packet spans. Payload rate uses mean bytes × 8 × fps. Scaling input cadence by the retained fraction gives about 59.52 fps with matching. Including process startup and shutdown gives 57.28 fps. Sustained 60 fps, network delivery and browser playback remain unverified.

#### Candidate and reproduction

[Standalone patch](hcodec-match-vdec-y.patch) · [Per-frame and quality data](hcodec-luma.jsonl.gz) · [Diagnostic overlay and synthetic fixtures](hcodec-luma-bench.tar.gz) · [Base service](n1-codec-source.tar.gz)

1. From the extracted base root, run `git apply --check /path/hcodec-match-vdec-y.patch` then `git apply /path/hcodec-match-vdec-y.patch`. Set `N1_MATCH_VDEC_Y=1` only for the experimental engine process. The flag is cached on first use. Restart that process without the variable to disable it. It affects all frames on this software decode path. We recommend testing in hybrid mode only. The isolated patch passed 11 native tests, 11 ARM64 QEMU tests, a separate WebRTC loopback test and the static ARM64 build.
2. To reproduce the analysis, unpack the diagnostic archive and run `python3 fit.py hcodec-luma.jsonl.gz` with NumPy and `python3 summarize_luma.py hcodec-luma.jsonl.gz` alongside the data. The first row contains synthetic fit statistics. Quality arrays contain absolute error sum, signed error sum, squared error sum and mean SSIM. Cost arrays contain elapsed nanoseconds and thread CPU microseconds.
3. For hardware reproduction, overlay the diagnostic archive on a separate clean base. It already contains matching. Use the build environment described above, `bash build-engine.sh` and `aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -static -o uvc-pipe uvc-pipe.c`. The diagnostic build passed 12 native and 12 QEMU tests plus the loopback test. Use only an idle lab unit with the verified modules, firmware and matching installation. Run `python3 -EB run_sources.py ENGINE_SHA256 BROKER_SHA256 UVC_SHA256` with trusted hashes for the engine, hardware.py and capture binary. Use `--fit` for calibration alone or `--controls-only` for synthetic tests. The default includes live capture. We used a transient service with a 115 s runtime limit and core dumps disabled. Temporary module changes carry a risk of disconnection.
4. Calibration and comparison ran for 3.13 and 48.29 seconds. Live media stayed in N1 memory. Only numeric observations and source labels were exported for live inputs. Both runs restored the stock decoder, unloaded the test encoder and returned to 1080p30 MJPEG. Temporary probes and staging files were removed. The separate service remained active. OneKVM 0.2.9 passed health checks with unchanged container ID, start time and restart count.

### HCODEC isolation experiment · 2026-12-12

On the same N1, the already verified driver lease was used for a 17.6-second synthetic test, without opening the USB capture device or streaming any video. Two deliberately complex, alternating 1080p JPEGs were predecoded once into I420 DMA-BUFs. At each encoder rate setting (30 and 60 fps, requested 3 Mbps, GOP 30), 64 frames were measured in each phase after four warm-up frames, using the same encoder instance. In the middle phase a separate VDEC context continuously decoded the same fixtures.

| Encoder setting | VDEC idle before | VDEC active | VDEC idle after | Parallel minus mean idle non-key wait |
| --- | ---: | ---: | ---: | ---: |
| 30 fps | 34.438 ms | 34.349 ms | 34.523 ms | −0.132 ms |
| 60 fps | 34.422 ms | 34.174 ms | 34.431 ms | −0.252 ms |

Entries are median submission-to-dequeue waits for non-key frames. VDEC completed 52 independent decodes in each parallel phase. At the 60 fps setting, measured encoder work averaged 36.07–37.55 ms per frame, equivalent to 26.63–27.72 fps for these intentionally difficult fixtures. These are not capture or browser rates. Encoded byte counts considerably exceeded the requested bitrate on this artificial workload; this is not a demonstration of 3 Mbps rate control. The result does not identify a significant additional delay from VDEC under this load. The encoder alone exceeds the 16.67 ms budget, so the next optimization needs to measure hardware execution and per-frame reconfiguration independently, rather than adding more CPU JPEG workers. Different motion and texture can have very different timings; this does not establish a universal hardware ceiling.

The original modules and OneKVM container identity, start time, restart count and health were checked after the experiment; the independent service returned to idle. No production change was made. [Summary](hcodec-isolation-1080p.json) · [Raw numerical records](hcodec-isolation-1080p.jsonl) · [Diagnostic source overlay and synthetic JPEGs](hcodec-isolation-source.tar.gz). The optional kernel timing trace was not enabled for these measurements.

**Frame-type analysis of the same recorded test.** The 60 fps setting contains six observed IDRs and 186 P pictures. Median IDR queue-completion wait was 14.431 ms (17.191 ms for the whole encode call); P pictures took 34.348 ms (37.130 ms total). The host planar rate-control algorithm starts at P-QP 28, updates after every eight P pictures, and clamps at 51. Replaying it with bounds for the unrecorded warm-up byte counts places 157 measured P pictures at the requested ceiling, starting at index 34 of the first phase. Their median wait remained 34.292 ms. This is a model of the driver's requested QP, not a direct measurement of the firmware's applied quantization. It rules out simply raising the requested P-QP as a sufficient explanation or fix for this synthetic workload. The short IDR waits motivate an explicitly experimental shorter-GOP comparison; all-intra could increase stream bandwidth or reduce quality and is not a verified 60 fps solution. [Frame-type results](hcodec-frame-type-analysis.json) · [Reproduce the analysis](analyze-hcodec-rate-control.py).

The experimental short-GOP diagnostic compares GOP 1 and GOP 30 on fixed synthetic texture and desktop patterns. It verifies Annex-B picture types and parameter sets and reports throughput and payload bitrate. An optional phase produces 32 synthetic pictures per setting after the performance measurement. Offline analysis decodes these samples and compares luma PSNR, error around text and edges, error in changing regions, and frame order. The ARM64 build, local WebRTC test and software H.264 quality calibration passed. Hardware throughput, bitrate and reconstructed quality await N1 verification. [Short-GOP diagnostic source and fixtures](hcodec-gop-diagnostic-source.tar.gz).

### HCODEC CAPTURE buffer A/B/A · 2026-12-19

The diagnostic used the same module, synthetic 1080p I420 inputs, 60 fps encoder setting, 3 Mbps request and GOP 30. For each workload, three fresh V4L2 sessions used DMA-contiguous, vmalloc, and DMA-contiguous CAPTURE in that order. Each session measured 64 frames after eight warm-up frames. The table uses the mean of the two control statistics.

| Metric | Desktop control → vmalloc | Heavy texture control → vmalloc |
| --- | ---: | ---: |
| Median userspace packet copy | 0.097 → 0.023 ms | 2.510 → 0.255 ms |
| Median submit-to-dequeue wait | 15.958 → 16.032 ms | 34.549 → 34.595 ms |
| Median complete encode call | 16.447 → 16.482 ms | 37.520 → 35.260 ms |
| Complete encode call P95 | 17.365 → 17.896 ms | 40.858 → 36.661 ms |
| CMA per CAPTURE slot | 1 → 0 MiB | 1 → 0 MiB |

Linux CMA trace events confirmed one paired 1 MiB allocation and release in each control and none of that size in the vmalloc sessions. The synthetic input plane allocations were identical. The driver still writes H.264 to its private hardware bitstream workspace and copies it to the CAPTURE queue. The option selects the allocator at open, defaults off, and uses CAPTURE MMAP when enabled. The encoded stream digest matched 64/64 frames against the first control for both workloads. Against the last control, 64/64 desktop frames and 42/64 texture frames matched. Desktop throughput was similar, while the heavy-texture median encode call fell by 2.26 ms. The CMA result measures the allocation source. Total physical memory and live playback cadence need a separate test.

The test used a temporary candidate built for the running 6.18.65-ophub kernel with Arm GNU 15.3.Rel2. The 15.35-second successful run left the stock decoder loaded and verified candidate encoder unload and OneKVM 0.2.9 health. The patch applies after the experimental planar-input patch. [Candidate patch](n1-hcodec-capture-vmalloc-experimental.patch) · [Timing summary](hcodec-capture-ab.json) · [Raw numerical data](hcodec-capture-ab.jsonl) · [Diagnostic overlay and synthetic inputs](hcodec-capture-ab-source.tar.gz).

## Synthetic chart playback comparison

![Windows Edge playing the synthetic 1080p chart sent by the N1 with WebRTC receive statistics](webrtc-chart.png)

This test covered transport and playback. The ARM64 engine on the N1 looped 24 pre-encoded H.264 access units at 1080p30. Windows Edge received the chart over LAN WebRTC. The isolated test had no camera access or OneKVM session, so the upstream fields are empty. The screenshot shows one refresh. The table summarizes separate sampling windows.

| Observation point | Result |
| --- | --- |
| Last second on the N1 | Packetization and transmission both at 30.06 fps, 0.091 ms per frame to packetize, about 0.348 Mbps RTP |
| Edge over 8.125 seconds | 1920×1080, 29.91 fps decoded, 30.03 fps presented, about 0.344 Mbps received |
| Edge receive quality | Mean decode time 0.336 ms, mean jitter buffer residence 10.05 ms, connection RTT 2 ms, zero reported packet loss, frame drops and freezes |

WebRTC decoder counters and browser video presentation callbacks have different sampling boundaries. The counts differed by one frame in this run. Background tabs suspend the presentation rate display. RTT measures the connection only. Measuring HDMI-to-display latency requires a separate test. Expect different bitrates on a moving desktop.

### Startup and reader CPU cost

After validating the first JPEG, the controller keeps draining the stream while it waits for devices and the engine. Once the local signaling socket is available it forwards fresh frames. The console reports skipped startup frames separately from runtime drops.

The reader now uses larger chunks and passes on the assembled JPEG buffer. On the N1 a mock HTTP server sent padded 200 KiB synthetic JPEGs at 60 fps. The reader checked every payload in four 90-frame runs in old, new, new, old order. Mean reader thread CPU time fell from **5.73 to 4.79 ms per frame** (16.3%). Two separate 16-frame runs reported **848.22 and 520.25 KiB** peak Python allocations including the mock sender thread. The benchmark excludes pixel decoding, host memory, CMA and hardware load.

[Samples and test conditions](transport-1080p30.json) · [Source and replay script](n1-codec-source.tar.gz). After unpacking, run `python3 -B compare_loopback.py` to repeat the reader benchmark offline. It contacts only its own loopback server.

## Live capture and on-demand operation · 2026-12-12

**Using the console.** Sign in to stock OneKVM 0.2.9, select MJPEG, and start with 1920×1080 at 30 fps. Close redundant MJPEG previews to avoid streaming the original feed to your desktop as well. In the same browser use the same hostname on port 3390. Select hardware decode (硬件解码), start transcoding (启动转码), then connect playback (连接播放). Stop (停止) releases devices and requests driver restoration. Disconnecting playback alone leaves transcoding running. Keep this HTTP service on a trusted LAN.

The preset, stored OneKVM configuration, UVC parameters and observed arrival rate have separate fields. This N1 had 60 fps saved but reported 30 fps while idle. The controller reads parameters again after capture starts. Hardware-only mode samples faster input at up to 30 fps. Hybrid mode accepts up to 60 fps. Sustained 1080p60 remains unverified.

| UVC test mode | Hardware / CPU frames | H.264 output | Capture + engine CPU | Combined PSS | P50 / P95 latency | MJPEG → H.264 payload |
| --- | --- | --- | --- | --- | --- | --- |
| Hardware | 100 / 0 | 100/100 | 18.66% | 11.99 MiB | 43.33 / 48.29 ms | 49.068 → 2.214 Mb/s |
| Hybrid | 99 / 1 | 100/100 | 18.72% | 12.37 MiB | 43.75 / 50.28 ms | 49.532 → 2.268 Mb/s |
| CPU | 0 / 100 | 100/100 | 87.74% | 12.65 MiB | 40.68 / 50.29 ms | 49.368 → 2.537 Mb/s |

[All three runs including failures](live-1080p30.json) used a `345f:2109` USB card, 1080p30 baseline 4:2:2 JPEG and a 3 Mb/s H.264 target. Each mode ran for about 3.3 seconds. Content could change between runs. One core is 100%. The final run verified four SPS/PPS/IDR sets per mode. Hardware decode averaged 26.53 ms and hardware encode 13.63 ms, with a maximum output gap of 46.43 ms. The two processes used about 79% less CPU and 0.66 MiB less PSS than the software path. Host-wide CMA fluctuations prevent a whole-device memory savings claim.

**Measurement boundary.** The local `uvc-pipe.c` harness read the idle camera directly. Timing starts at UVC dequeue and ends at receipt of a complete Annex B packet. Frames stayed in memory on the N1. The measured 95.5% payload reduction excludes protocol overhead. This test bypassed OneKVM loopback HTTP, packetization, networking and browser decoding. Direct capture, synthetic chart playback and authenticated Chrome playback were three separate tests.

### What changed

- Waiting for VDEC could delay the previous H.264 packet. Independent workers now handle decode and encode with a single pending compressed frame. The capture harness uses two UVC buffers instead of four. Hardware output went from 98/100 with 63.35 ms median latency to 100/100 on both subsequent runs.
- HCODEC initially returned three consecutive `-EIO` failures with CPU-produced I420. Raising the IDR QP floor on recovery gave 96/100 on the second run. Starting at QP 32 instead of 26 for CPU-only 1080p decode gave 100/100 on the final run. This can cost keyframe detail. Three consecutive encoder errors still stop the task.
- `control.py` reads video configuration, stream mode and device parameters through authenticated GET requests. A validated JPEG is required before it requests a hardware lease. The local `hardware.py` helper checks the peer against the console's main PID and permits only fixed modes. It checks the board, versions, hashes, temperature and occupancy, swaps modules temporarily, then passes open file descriptors to the isolated service. Hardware mode needs no CPU DMA heap. The helper verifies the original formats on release and never forces removal.
- The console retains `PrivateDevices=yes`. The startup handshake loads no modules. Under normal frame flow, about 90 seconds without an authenticated control page refresh stops the task. Check for restoration warnings when stopping. Kernel hangs can prevent userspace recovery.

**Version scope.** The root driver remains the original N1 port. Apply the experimental [planar encoder patch](n1-gxl-h264-planar-input-experimental.patch) to this repository and the [decoder patch](n1-gxl-mjpeg-decoder-experimental.patch) to the matching ophub kernel tree. Each retains its source license. Direct capture used engine `b347193af90b`. Deployed engine `97448899d24c` adds inherited descriptors and passed native tests, emulated ARM64 tests, an idle control handshake and the authenticated hardware playback test in Chrome above. The upgrade and benchmark scripts are pinned to specific layouts, hashes and boot conditions. This system starts with the stock decoder and no encoder loaded. Keep these guards intact.

## From HDMI to the browser

The USB descriptors read through sysfs advertise two formats on video streaming interface 1 of the tested `345f:2109` card. At 1920×1080, MJPEG offers 60, 50, 30, 20 and 10 fps. Uncompressed YUY2 (YUYV in Linux) offers 10 and 5 fps. The card advertises no H.264 output, so the N1 decodes MJPEG before encoding it in HCODEC. These are advertised settings. Actual frame arrival rates are in the live measurements above. The descriptor read did not open a video node. [Linux UVC descriptor definitions](https://github.com/torvalds/linux/blob/master/include/uapi/linux/usb/video.h)

| Stage | Components | Data and responsibility |
| --- | --- | --- |
| HDMI capture | Mac mini or another HDMI source, USB UVC capture card | The card produces MJPEG. Linux `uvcvideo` provides the host video device. The tested `345f:2109` card enumerated over 480 Mb/s USB 2.0. |
| Capture and access control | Stock OneKVM v0.2.9, `mjpeg_source.py` | OneKVM owns UVC. The independent service uses an existing session to consume multipart JPEG from its loopback `/api/stream/mjpeg` endpoint, including parts without a length header. |
| Hardware decoding | `meson_vdec`, GXL VDEC, `vmjpeg_mc` | The tested decoder module accepts `MJPG` and exports the validated three-plane YUV420M layout. The stock decoder on the tested kernel lacks this MJPEG interface. |
| Software decoding | `libyuv`, ARM CPU, Linux CMA DMA Heap | Workers use `MJPGToI420` to decode into encoder-importable Y, U and V allocations. CPU access is synchronized, and the buffer pool reuses mapped planes and fills padding. |
| Scheduling and sharing | Rust engine, V4L2 M2M, DMA-BUF | The hardware decoder exports its `YM12` planes as file descriptors. HCODEC imports the same allocations, avoiding a CPU copy of decoded pixels. The earlier loopback transfer still copies compressed JPEGs. |
| Hardware encoding | `amvenc_avc`, GXL HCODEC | A dedicated encode thread produces Annex B H.264. It handles bitrate and keyframe requests and tags SPS metadata. The tested encoder accepts `YM12`; the stock module enumerates NV12/NV21 and their multi-planar variants. |
| Transport and playback | WebRTC, RTP, browser H.264 decoding | The same engine uses one 90 kHz RTP timestamp per frame and FU-A fragmentation for large NAL units. The browser decodes the received video. The service supports one direct LAN playback session. |
| Control and telemetry | Python, systemd, browser UI | The independent unit serves mode selection and performance monitoring. Signaling reaches the engine through a local Unix socket. Running tasks keep their supplied login session in memory. |

## How the three modes work

**Hardware** sends JPEG to VDEC and passes its buffers to HCODEC. The CPU handles framing, scheduling and networking. VDEC and HCODEC handle pixel decode and encode.

**Software** distributes JPEG frames among libyuv workers and keeps HCODEC for encoding. This is also a useful CPU baseline at the same frame rate.

**Hybrid** sends a frame to VDEC first. If the hardware is busy, free CPU workers decode other original frames. The default is two workers. Decode dispatch continues while a dedicated HCODEC thread encodes a preceding frame. Pending data is bounded and stale results can be discarded. The pipeline does not synthesize frames.

The encoder uses the GXL Baseline profile. The engine raises the minimum SPS level when the configured processing rate or bitrate requires it. A typical 1080p30 setting uses Level 4.0, and 1080p60 uses Level 4.2. The capture target is separate from encoded and received frame rates.

## How to read the dashboard

- **System CPU and memory** are host measurements. CPU decoding in core equivalents is CPU-worker time divided by the sampling interval. Two workers can be active while using less than one full core in total.
- **Average stage time** is measured independently for VDEC, libyuv, HCODEC and RTP packetization. The stages overlap, so these numbers cannot be added to obtain glass-to-glass latency.
- **Frame rates** count arriving MJPEG frames, H.264 submissions, completed encodes, packetized frames, sent frames and browser-decoded frames separately.
- **Bitrates** distinguish compressed MJPEG, elementary H.264, outbound RTP and receiver statistics. Those counters have different coverage from NIC traffic.
- **Memory** reported as process PSS excludes driver CMA/DMA allocations. A whole-pipeline memory claim requires both measurements.

## Validation and compatibility

The physical N1 is a Phicomm N1 with an Amlogic S905D/GXL, ARM64 and Linux `6.18.65-ophub`. All three modes produced H.264 on the N1 using a generated 4:2:2 color chart, with the same 3 Mb/s encoder target and sampling windows of about 1.5 seconds per mode.

| 1080p input | Decode mode | Output frames | Wall-clock fps | Timestamp fps | Engine CPU, one core = 100% | Engine PSS | Encoded payload |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 fps | Software | 46/46 | 29.38 | 30.00 | 76.1% | 4.36 MiB | 0.197 Mb/s |
| 30 fps | Hardware | 46/46 | 28.46 | 30.00 | 7.8% | 3.83 MiB | 0.389 Mb/s |
| 60 fps | Hardware | 76/94 | 45.59 | 48.39 | 9.0% | 3.88 MiB | 0.516 Mb/s |
| 60 fps | Hybrid | 92/94 | 55.23 | 59.32 | 70.6% | 4.48 MiB | 1.873 Mb/s |

Wall-clock fps includes startup and drain. These payload rates depend on the color-chart content. Independent WebRTC playback was verified with a synthetic 1080p chart on a desktop browser. Sustained live capture and playback on the Mac remain separate validation cases.

Selecting WebRTC and V4L2 M2M in stock OneKVM chooses the H.264 encoder. JPEG still needs a decode stage. When the kernel lacks the MJPEG decoder interface, this stage can remain in software even while HCODEC is in use.

To supply the independent transcoder, OneKVM v0.2.9 must have its built-in stream mode set to MJPEG. The stock multipart endpoint returns HTTP 503 while OneKVM's built-in WebRTC mode is active. The standalone service transcodes that local MJPEG feed to H.264 and supplies its own WebRTC stream. The monitor's configured target is separate from the active USB camera setting.

The production monitoring service and candidate codec modules are deployed separately. Before a temporary hardware test, check the kernel identity, module hashes and version magic, enumerate the required `MJPG` and `YM12` formats, and confirm exclusive access to the codec nodes. The tested rollback restored the stock drivers while OneKVM continued running.

The tested system assigned `/dev/video1` to UVC, `/dev/video0` to VDEC and `/dev/video3` to HCODEC. Recheck node identities through sysfs and query the V4L2 formats for other boots or device layouts. The monitor can be installed independently with `install-monitor.sh LAN_ADDRESS LAN_CIDR`; it starts on TCP port 3390 under systemd. Engine activation is a separate operation and requires both compatible kernel modules and access to the video nodes and DMA Heap.

References: [Linux DMA-BUF](https://docs.kernel.org/driver-api/dma-buf.html) · [V4L2 M2M](https://docs.kernel.org/userspace-api/media/v4l/dev-mem2mem.html) · [RFC 6184](https://www.rfc-editor.org/rfc/rfc6184) · [WebRTC H.264 requirements](https://www.rfc-editor.org/rfc/rfc7742)

The service bundle contains the Rust engine, the Python controller, UI assets, deployment files and tests. The engine is AGPL-3.0-only under `engine/LICENSE`. Its bundled dependencies keep their respective licenses. The repository's kernel driver retains its GPL-2.0 license. The bundle does not include kernel modules, firmware or device credentials.
