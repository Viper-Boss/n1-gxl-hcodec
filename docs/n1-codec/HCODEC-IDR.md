# N1 · Better H.264 references and fewer post-IDR spikes

[Forced IDR cap trial](HCODEC-FORCED.md) · P1 took 30.7% less time on average but missed all 33 deadlines. IDRs improved and overall latency increased.

[中文](HCODEC-IDR.zh-CN.md) · [Driver patch](hcodec-idr/hcodec-idr-control.patch) · [Service engine patch](hcodec-idr/engine-refresh.patch) · [Reproduction, checks and source](hcodec-idr/README.md) · 2026-12-26

**The first P frame after a periodic IDR (P1) took 10.65 ms less on average. It still exceeded 16.67 ms.** Retaining more detail in the reference reduced the work needed to restore detail on P1. In a separate comparison, stretching the interval from 60 to 240 frames cut browser receive bitrate by 24.1% and P95 latency by 14.59 ms. Keep this option experimental for bandwidth-constrained use.

![Three paired trials](hcodec-idr/results.svg)

## The filter in the decoder

In [codec_mjpeg.c](n1-gxl-mjpeg-decoder-experimental.patch#L96-L120), `codec_mjpeg_init_scaler()` writes `filt_coef[]` to PSCALE. The first two entries use `0x20402000`, weighting adjacent pixels at 25% each and the center at 50%. [Mode 3](vdec-pscale-sharp-luma.patch) changes just these entries to `0x017e0100`, weighting the center at 126/128. This preserves more text edges and reduces the mismatch with CPU output. JPEG decode capacity remains limited. [Earlier hardware-only capture](UVC-DIRECT.md) processed 37.39 fps with 26.74 ms average VDEC time at 1080p60. Here VDEC and two CPU workers decode different source JPEGs. One HCODEC instance encodes the result. There is no interpolation or additional luma correction.

## 1 · Limit the QP of periodic IDRs

[Increasing P1 QP](HCODEC-P1.md) previously shifted the cost to P2. We removed that patch. Both arms set `protect_start=1`, requesting at least QP 38 at instance startup within the configured ceiling. Only `periodic_idr_cap=0/34` changed at GOP 60. Higher QP generally means coarser quantization. If the reference loses detail, the next P frame must restore it. The cap applies to planar rate control, respecting the I floor and leaving forced refresh and the P feedback algorithm alone.

| [Live results](hcodec-idr/idr/summary.json) | Cap off | Cap 34 |
|---|---:|---:|
| Mean requested periodic IDR QP | 50.80 | 34.00 |
| Mean IDR size / time | 37,914 B / 11.86 ms | 130,899 B / 12.36 ms |
| Mean P1 size / time | 284,997 B / 35.23 ms | 162,296 B / 24.58 ms |
| P1 command to IRQ | 31.45 ms | 22.23 ms |
| P1 late / total | 60 / 60 | 65 / 65 |
| P2 mean / late | 14.37 ms / 1 | 15.13 ms / 4 |
| P3 mean / late | 13.92 ms / 1 | 14.22 ms / 1 |
| IDR plus P1 | 47.09 ms | 36.94 ms |
| Late across run | 114 / 3658 | 121 / 3933 |
| Browser presentation / receive | 55.08 fps / 5.10 Mbps | 59.52 fps / 4.97 Mbps |
| Browser latency median / P95 | 97.47 / 102.24 ms | 103.58 / 126.87 ms |
| RTP queue drops / freezes | 162 / 3 | 0 / 0 |
| Sampled luma PSNR for IDR / P1 / P2 | 22.44 / 47.82 / 48.72 dB | 36.14 / 45.04 / 46.15 dB |
| Sample counts | 10 / 2 / 3 | 9 / 8 / 10 |

Most of the saving came from the hardware interval. IDRs grew and browser tail latency increased. P1 and P2 samples are too sparse to claim a uniform quality improvement. No startup encode errors occurred here. This does not establish a general startup fix.

## 2 · Extend the interval with refresh feedback

Both arms retained the cap, startup protection and the same feedback mechanism. Only GOP length changed. New viewers waiting for an IDR, RTCP PLI for the matching stream, queue overflow, packetization errors and send failures can request a refresh. Requests coalesce with a minimum gap of 120 ms after the first trigger and 500 ms thereafter. Startup and error recovery remain independent. The interval counts encoded frames and may take longer at lower throughput.

| [Live results](hcodec-idr/gop/summary.json) | 60 frames | 240 frames |
|---|---:|---:|
| Periodic / early IDRs | 62 / 3 | 15 / 1 |
| Requested / forced | 3 / 3 | 1 / 1 |
| Encode mean / P95 / max | 13.85 / 16.01 / 34.67 ms | 13.38 / 14.37 / 36.85 ms |
| Over 1/60 second | 146 / 3845 | 65 / 3910 |
| Periodic P1 mean / late | 24.64 ms / 62 | 24.88 ms / 15 |
| Input / encode / presented | 59.79 / 59.17 / 59.14 fps | 59.77 / 59.25 / 59.22 fps |
| Pipeline loss before output | 1.06% | 0.89% |
| Encode / browser receive | 5.09 / 5.12 Mbps | 3.86 / 3.88 Mbps |
| Browser latency median / P95 | 107.60 / 130.50 ms | 106.86 / 115.91 ms |
| RTP queue drops / freezes | 31 / 1 | 0 / 0 |
| Process / system CPU | 137.4% / 45.5% | 130.6% / 43.3% |
| Mean RSS / peak temperature | 49.36 MiB / 57 °C | 49.08 MiB / 57 °C |
| Ordinary P sampled luma PSNR | 47.40 dB, 56 frames | 50.17 dB, 57 frames |

**The largest spike followed an early IDR.** In the 240-frame arm, zero-based frame 453 was forced at requested QP 51. Frame 454 emitted 321,983 B and took 36.85467 ms, including 32.095 ms from command to IRQ. All three early refreshes in the 60-frame arm also preceded a P1 over 34 ms. The longer interval reduced spike frequency. The worst case remains. The counters cannot identify every request as packet loss. A viewer without working feedback may wait longer for the next periodic IDR.

## 3 · Standalone service engine check

We applied only the [engine patch](hcodec-idr/engine-refresh.patch) to the [service source](n1-codec-source.tar.gz) and tested the ARM64 engine without lab probes, the import reuse extension or quality sampling. Both arms used the same driver settings, hybrid mode and worker count. A omitted the option. B set `--refresh-seconds=4`. This changes both feedback and interval. Only the second experiment isolates interval. A temporary harness invoked the engine without modifying the 3390 UI or launch settings.

| [Complete repeat](hcodec-idr/accept/summary.json) | Default | 4 seconds |
|---|---:|---:|
| Input / encode / presented | 59.98 / 59.68 / 59.63 fps | 59.98 / 59.69 / 59.61 fps |
| Browser window | 57.59 s | 57.61 s |
| Browser receive / decoded keys | 5.18 Mbps / 58 | 3.69 Mbps / 15 |
| Mean HCODEC time / output | 13.74 ms / 5.09 Mbps | 13.45 ms / 3.69 Mbps |
| VDEC / CPU frames | 1872 / 1955 | 1942 / 2010 |
| VDEC / CPU mean decode | 30.51 / 32.59 ms | 30.54 / 32.50 ms |
| Pipeline losses / input | 20 / 3833 | 20 / 3957 |
| Browser drops / packet loss / freezes | 0 / 0 / 0 | 0 / 0 / 0 |
| Browser jitter buffer / decode | 32.86 / 0.28 ms | 32.11 / 0.25 ms |
| Process / system CPU | 123.75% / 39.70% | 120.44% / 37.60% |
| Mean RSS / minimum free CMA | 27.16 / 3.88 MiB | 26.15 / 3.90 MiB |
| Peak temperature | 58 °C | 58 °C |

Both windows presented 3,434 frames. Receive bitrate fell **28.7%** at similar presentation rates. The two CPU workers decoded 1,004 and 1,006 frames with the option enabled. Jitter buffer delay only describes receiver buffering. This pair did not measure full latency or image quality. Free CMA dipped below 4 MiB. Long sessions and concurrent loads deserve further checks.

The [first attempt](hcodec-idr/accept/interrupted.jsonl.gz) is separate. At capture shutdown in B the guard detected `uvcvideo: Failed to resubmit video URB (-1)` and rolled back before the second completion marker. No coincident USB re-enumeration was observed. The cause is unresolved. The table uses only the complete repeat with the same programs, settings and warning checks.

## Measurement scope

One Phicomm N1 on Linux 6.18.65-ophub, direct USB capture at 1920×1080 MJPEG 4:2:2, 60 fps, full-range BT.601. Actual bitrate exceeded the requested 3 Mbps. Rate control provides no hard ceiling here. Each pair ran A then B against live content without fixed replay. Content, temperature and network conditions can vary. Do not subtract across experiments or infer a sustained 60 fps guarantee on motion.

The first two pairs reused I420 DMA-BUF imports in a lab engine and matched kernel probes to individual queue calls. Only full call times are used for the first frame of each arm. Browser presentation uses the change in Windows headless Chrome 159 `presentedFrames`. Receive rates use byte deltas between the first and last valid video reports. Latency estimates run from UVC dequeue to expected browser display, with the shortest of five clock exchanges roughly every ten seconds. They exclude upstream HDMI, scanout and HID return. Quality samples use 2,040 blocks of 8×8 luma per frame against raw CPU decode of the same JPEG, matched by RTP timestamp with up to 1 ms frame skew. Quality groups include early refreshes. Periodic P1 timing excludes them. Sample mixes differ. Process CPU counts 100% per core. System CPU spans all cores.

The tests bypassed OneKVM and 3390 for capture, with SSH loopback signaling and LAN WebRTC media. All runs restored the stock driver and 1080p30. OneKVM 0.2.9 did not restart and the separate service remained idle. No candidate was installed persistently. No captured images were saved.
