# N1 · QP transition on the first P after a periodic IDR

[IDR quality and on-demand refresh](HCODEC-IDR.md) · The standalone engine presented 59.61 fps at 28.7% lower receive bitrate. P1 still exceeded budget. Opt-in only.

[中文](HCODEC-P1.zh-CN.md) · [Candidate patch](hcodec-p1/hcodec-p1-midpoint.patch) · [Offline reproduction and source](hcodec-p1/README.md) · [Previous diagnosis](VDEC-PSCALE-LIVE.md) · 2026-12-26

**The 16.67 ms goal was missed. Keep smoothing off.** The first P frame (P1) shrank by 65.7% while command-to-interrupt time did not fall. Much of the output moved to the second P frame, which missed all 62 deadlines. The first five P frames together took 17.54 ms longer. Browser receive bitrate barely changed and median latency rose by 26.80 ms.

![Mean encode time and output size for the first five P frames](hcodec-p1/comparison.svg)

[Complete comparison](hcodec-p1/summary.json) · [Frame data](hcodec-p1/live.jsonl.gz) · [Separate interruption audit](hcodec-p1/audit.json)

## Single controlled setting

Both arms loaded the same candidate HCODEC module. Only `smooth_p1` changed, from 0 in A to 1 in B. Both used PSCALE mode 3, unfiltered CPU decode, two CPU workers, full-range BT.601, reused I420 DMA-BUF imports and unchanged recycling. Direct UVC capture supplied 1920×1080 4:2:2 MJPEG at 60 fps. H.264 requested 3 Mbps and GOP 60. LAN WebRTC fed headless Chrome 159 on Windows, bypassing 3390 and OneKVM. A ran before B using the current live input without controlling the source or replaying fixed footage. Content, temperature, actual bitrate and QP feedback can differ.

P1 means the first predicted frame after a periodic IDR. With three-plane rate control enabled, when the periodic IDR request exceeds the ordinary P request, B raises P1 to their midpoint rounded up within the QP limit. An IDR request of 48 and an ordinary P request of 21 give P1 a QP of 35. P2 resumes the ordinary estimate. Startup, forced IDRs and recovery keep their original behavior. The unchanged eight-P rate controller still accounts for P1 bytes, so later QPs can change indirectly.

The exact deadline is 1/60 second. Positions follow driver keyframe flags and exclude the starting GOP. Browser sampling rotates through P1–P5 across GOPs and matches the same JPEG by RTP timestamp. The reference is unfiltered libyuv luma. Sampled blocks measure detail relative to that reference. HDMI ground truth is unavailable. Latency runs from capture dequeue to expected browser display, excluding input devices, acquisition before dequeue and scanout.

## Smaller P1 output, more P2 misses

Columns show A → B. Times are milliseconds. Values are means unless marked as maxima or counts. Command to IRQ is nested inside the encode call.

| Position | Encode call | Maximum | Late | Command to IRQ | Output bytes | Requested QP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P1 | 34.85 → 33.31 | 39.70 → 37.62 | 64/64 → 62/62 | 31.61 → 31.87 | 245,013 → 84,066 | 18.28 → 37.19 |
| P2 | 14.33 → 26.28 | 18.93 → 31.86 | 2/64 → 62/62 | 13.40 → 24.03 | 27,555 → 157,095 | 19.03 → 23.77 |
| P3 | 13.91 → 16.89 | 17.21 → 31.56 | 1/64 → 18/62 | 13.13 → 15.92 | 8,403 → 24,584 | 19.78 → 24.45 |
| P4 | 13.85 → 15.89 | 16.56 → 30.92 | 0/64 → 9/62 | 13.17 → 15.21 | 6,118 → 9,152 | 20.53 → 25.13 |
| P5 | 13.57 → 15.68 | 16.84 → 30.72 | 1/64 → 9/62 | 13.04 → 15.13 | 4,005 → 5,452 | 21.28 → 25.81 |

- Periodic IDRs averaged 11.87 ms in both arms with zero misses. P1 command to IRQ increased by 0.26 ms. Time outside the measured core interval fell from 2.98 to 1.18 ms. Smaller output may have reduced copying costs. The probes did not isolate copying, motion estimation or residual processing inside the firmware.
- P1 contributed 1.929 → 0.623 Mbps. P2 grew by roughly 130 kB on average. P1 through P5 together shrank from 291,094 to 280,350 bytes but took 90.51 → 108.05 ms, exceeding the five-frame budget of 83.33 ms in both arms. A coarser P1 followed by a finer P2 is consistent with deferred detail restoration.
- Replaying rate control matched every P request observed by the kernel probes. Of 62 periodic P1s in B, the first 57 received a higher QP. The final five already requested the ceiling of 51. Among the 57 adjusted cases, P1 averaged 33.36 ms and P2 averaged 25.83 ms. Each missed 57/57 deadlines. **A one-frame QP change did not remove the spike.**

## Browser quality

| Position | Samples A / B | Y PSNR, dB | SSIM | Strong-edge MAE | Y PSNR, first 56 periodic GOPs only, dB |
| --- | ---: | ---: | ---: | ---: | ---: |
| P1 | 11 / 11 | 47.94 → 30.58 | 0.99816 → 0.95031 | 2.13 → 15.20 | 47.88 → 33.34 |
| P2 | 6 / 11 | 46.11 → 33.08 | 0.99732 → 0.97741 | 2.19 → 7.12 | 46.11 → 43.11 |
| P3 | 8 / 11 | 48.27 → 32.06 | 0.99812 → 0.97137 | 1.79 → 8.77 | 48.27 → 44.68 |
| P4 | 12 / 11 | 48.24 → 33.19 | 0.99811 → 0.97595 | 1.85 → 6.80 | 47.92 → 44.77 |
| P5 | 11 / 11 | 49.19 → 33.26 | 0.99835 → 0.97691 | 1.66 → 6.50 | 49.05 → 45.71 |

In B, P2 requested at most 30 before periodic GOP 57, then jumped to 43 and subsequently reached 51. Larger errors near the end strongly affect pooled PSNR. A post hoc sensitivity check restricted both arms to periodic GOPs 1–56. P1 still fell from 47.88 to 33.34 dB. B recovered to 43.11 dB on P2 and 44.68–45.71 dB on P3–P5. P2 misses increased from 2/56 to 56/56 over that same interval. Matching positions cannot ensure identical content or attribute the late change entirely to the patch. Quality measurements are conditional on successful presentation, so drops or stalls can bias the samples.

## Encoding, transport and resources

| Metric | A · off | B · on |
| --- | ---: | ---: |
| UVC fps | 59.97 | 59.97 |
| Mean JPEG bytes | 296,025 | 300,621 |
| VDEC / CPU | 1,909 / 1,982 | 1,970 / 2,038 |
| H.264 fps / Mbps | 59.27 / 4.901 | 56.21 / 4.827 |
| HCODEC mean / p95 / max, ms | 13.66 / 15.09 / 39.70 | 15.54 / 28.47 / 39.03 |
| Late / encoded | 84 / 3,854 | 589 / 3,761 |
| Scheduler + ready drops + startup error / captured | 10 + 36 + 1 / 1.20% | 6 + 246 + 1 / 6.30% |
| Mean dequeue to WebRTC enqueue, ms | 48.61 | 55.97 |
| RTP queue drops | 162 | 0 |
| Browser window, seconds | 56.95 | 57.98 |
| Received / decoded / presented fps | 56.53 / 56.51 / 55.61 | 56.09 / 56.06 / 56.01 |
| Inbound Mbps | 4.797 | 4.832 |
| Dequeue to expected display p50 / p95, ms | 96.58 / 112.99 | 123.37 / 158.21 |
| Mean jitter buffer / browser decode, ms | 27.39 / 0.316 | 46.70 / 0.324 |
| Browser freezes / drops / packets lost | 3 / 0 / 0 | 0 / 0 / 0 |
| Capture plus engine CPU / system CPU | 127.00% / 42.51% | 126.43% / 42.01% |
| Combined mean / peak RSS, MiB | 48.07 / 52.13 | 47.55 / 53.30 |
| Minimum free CMA, MiB / peak °C | 8.29 / 54 | 8.34 / 55 |

A and B captured 3,901 and 4,014 frames over 65.03 and 66.91 seconds. Both had zero invalid JPEGs. UVC sequence gaps were one and zero. Encoded rates cover the full capture window. Browser rates use first-to-last valid WebRTC counter differences and compositor submissions. A had RTP queue drops while B dropped more ready frames before encoding. These are separate stages. B reported fewer freezes but exceeded the requested bitrate, gained only 0.39 presentation fps and had substantially higher latency and pre-encode drops.

The regular timing series contained 58 / 59 samples. Median half round trip for clock alignment was 3.45 ms in both arms. Jitter buffer residence increased by 19.31 ms and local pipeline time by 7.36 ms. Both moved in the direction of the latency increase. Time windows and percentiles are not directly additive. Process CPU uses 100% per core, system CPU uses 100% across all cores. RSS includes diagnostic history. Minimum free CMA was about 8 MiB and merits monitoring.

## Startup errors and USB interruption

The [interruption audit](hcodec-p1/audit.json) keeps three aborted attempts separate from any complete comparison.

- In the first two A attempts frame zero returned `-EIO`. The driver recreated the encoder and produced 521 and 523 successful frames. The original warning guard restored the system at 11.031 and 11.113 seconds. P1 smoothing was disabled.
- With explicit approval the revised guard accepts only the precise pair of frame-zero −5 and recreation after one error within four seconds of startup per arm. It also requires exactly one encoder error and at least 30 successful outputs beginning with a keyframe. Other new warnings or repeated failures stop the run.
- In the next attempt A completed. B had encoded 471 frames at 8.176 s with a maximum observed call of 35.07 ms. The kernel logged USB disconnection, UVC −71 and −19. Capture exited and restoration completed at 76.531 s. B ended before the frame trace export, so this peak has no known GOP position. The device disconnected and re-enumerated again after restoration. Logs establish the disconnection but leave its physical cause unresolved.

## Restoration and next step

The full comparison above followed more than 90 seconds of stable USB reconnection. Both arms encountered the known first-frame fault once and had delivered 169 and 167 frames at the three-second check. Only the four verified startup log lines were new. Stock decoding and 1080p30 MJPEG were restored at 137.215 seconds. The temporary HCODEC module was removed and probes were cleared. OneKVM 0.2.9 remained healthy with the same container, start time and restart count. No changes to 3390, the kernel or DTB. Temporary files and signaling were removed. Only numeric records were retained. No captured imagery was stored or published.

**Leave this transition disabled.** A useful next experiment would vary only the periodic IDR quality budget on a fixed source. Measure whether a better reference can reduce total P1 and P2 work. Monitor large IDRs and encoder errors while retaining startup safeguards. This comparison left IDR policy unchanged.
