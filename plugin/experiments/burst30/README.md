# N1 1080p30 on-demand CPU assistance and adaptive IDR protection

[中文](README.zh-CN.md) · [17 completed trials](results.json) · [Incomplete attempts](incomplete.json) · [Scheduler patch](assist.patch) · [IDR patch](guard.patch) · [Offline checks](verify.py)

**Both complex sequences delivered 330/330 frames. Minimum text contrast retention reached 92.26% on the fixed fixture. Continuous 30-minute playback failed acceptance.** Three separate sessions ended early. The longest lost USB capture at about 28 minutes 12 seconds. The candidate remains outside the default release.

![First 28 complete minutes of the last session, with presentation, received video bitrate and receive-to-expected-display delay](playback.svg)

## Three independent live sessions

The isolated pipeline took MJPEG from USB capture through VDEC or temporary CPU assistance, DMA-BUF, HCODEC and RTP to headless Chrome 159 on Windows. The receiver used H.264 only, wired LAN, temporary UDP forwarding, isolated signaling and a zero extra jitter-buffer target. A 12-second preview presented 360 frames. Each row stops at the last complete browser interval before the stream stopped, excluding stale time. These sessions cannot be pooled to pass a continuous test.

| Attempt | Active sample | Presented | Mean received | Mean receipt to expected display | Interruption |
|---|---:|---:|---:|---:|---|
| 1 | 11:55 | 21,450 | 2.551 Mbps | 54.14 ms | BrokenPipe writing to the engine, exit cause unknown |
| 2 | 20:03 | 36,088 | 2.484 Mbps | 54.46 ms | Five UVC -71 statuses, USB disconnect, URB submit -19 |
| 3 | 28:12 | 50,760 | 2.535 Mbps | 53.67 ms | Another USB disconnect, -71 and -19, device re-enumeration |

- After the first interruption we added error classification and failure snapshots to the harness only. After the second, the camera returned and passed 60 seconds of idle checks before a fresh run. Both USB events preceded teardown. These logs cannot distinguish power, connection, device and controller causes.
- **Last session.** The final periodic engine snapshot at 1,694.272 seconds had 50,824 inputs, 50,810 VDEC and 13 CPU decodes, 50,822 encoded frames, 29.996 fps and 2.531 Mbps. Mailbox, scheduler, decode and ready drops and encoder errors all read zero. Frames were still in flight. Local reads reached 50,828 at failure without a normal drain. The last visible IDR at index 50,827 returned 0 at QP 40 with no retry. No HCODEC -EIO was observed in available records. This cannot rule out future failures.
- Last cumulative system CPU sample at a 900-frame boundary was 22.73%, peak 30-second temperature sample 54°C and minimum sampled free CMA 7,824 KiB. Chrome presented about 30 fps with mean decode 0.38 ms and jitter buffering 23.82 ms. Orange marks show peak roughly one-second throughput, reaching 9.475 Mbps in the first 28 minutes. All sessions reported zero receiver frame drops and lost packets but saw no new frames for over five seconds at termination. Attempt two had a 133.3 ms callback gap. A zero freeze counter does not prove continuity.
- The interrupted runs never reached post-run quality scoring or complete local latency aggregation. The **separate 24-second C capture** averaged 42.30 dB luma PSNR, 0.98621 SSIM and 93.06% whole-frame edge retention across 28 timestamp-matched samples. Local P95 was 83.20 ms. These measures cannot establish sustained text quality or glass-to-glass latency.
- During the third rollback the camera returned first and claimed video0. The stock decoder took video2. With devices idle, we rebound only the camera's UVC interface and reloaded the hash-verified stock driver. Final checks showed the system decoder at video0, MJPEG 1080p30 at video1, candidate encoder absent and OneKVM 0.2.9 healthy with unchanged container start and restart count. Check USB stability under the stock driver before another acceptance run.

## Controlled comparisons

All arms started from [combined candidate F](../tail30/README.md) and used the same instrumented module and engine. Phicomm N1, S905D/GXL, Linux 6.18.65-ophub, 1920×1080 MJPEG 4:2:2 at 30/1, VDEC filter 3, poll first, four decoded slots and 768 KiB compressed input. HCODEC targets 3 Mbps with GOP 120, a 16.75 MiB workspace and a 1 MiB bitstream area. Deadlines, controlled same-frame retry and rate control stayed fixed. Installed services stayed unchanged.

| Arm | n1_risk_flags | N1_BURST_CPU | Change |
|---|---:|---:|---|
| F | 7 | 0 | Previous combination measured again |
| B | 7 | 1 | On-demand CPU assist only |
| R | 15 | 0 | IDR risk policy only |
| C | 15 | 1 | Combined |

### CPU scheduling

Normally only VDEC decodes. If a JPEG waited at least 10 ms from engine receipt to VDEC submission and that job is still outstanding on the next arrival, one CPU worker may decode the new input. The software surface must be available. A VDEC completion or one CPU submission disarms the trigger. At most two tickets preserve input order for HCODEC. This neither interpolates frames nor decodes a JPEG twice.

Even when idle, the worker reserves one set of I420 DMA planes and a fifth encoder input descriptor. In the short live runs the observed system CMA minima differed by 2,772 KiB for F vs B and 3,064 KiB for R vs C. Other allocations affect these system samples taken every five inputs.

### IDR protection

The original policy used a 300 KiB threshold for startup and periodic refreshes and QP 40 for requested IDRs. A previous 256,977-byte frame stalled at QP 34. The candidate evaluates the following flags at startup, periodic and requested IDRs. Any flag selects QP 40. Otherwise it requests 34, subject to the existing control bounds.

| Bit value | Condition |
|---:|---|
| 1 | Missing JPEG hint or fewer than four bytes |
| 2 | JPEG at least 245,760 bytes (240 KiB) |
| 4 | Accumulated rate-control debt at least 96,000 bytes, eight controller credits for this configuration |
| 8 | Requested refresh only 1–12 frames after the last IDR, excluding startup |

The old failure size triggers this protection. The original live image was never saved and cannot be replayed. Size, budget history and refresh spacing provide indirect evidence of risk and do not measure pixel complexity.

## Device comparisons

Each input ran once per arm. All short tests request a refresh at index 45. Times in the tables are milliseconds, CMA is KiB and CPU covers the whole system. Dispatch spans receipt to hardware worker pickup in complete batches of 30. Local latency spans input timestamp to the completed local H.264 pipe read. Dropped inputs can shift subsequent encoder indices even with identical sources.

### Text followed by high complexity

The first 202 frames repeat a text desktop, followed by 128 Q55 stress inputs. B and C delivered all 330. F and R missed six each. C cut local P95 by 19.57 ms relative to F. VDEC P95 still exceeded 33.33 ms. Parallel work and less waiting explain the improvement.

| Arm | Out/In | CPU_frames | Replaced | Dispatch_P95 | VDEC_P95 | Local_P95 | Mbps | CPU% | Min_CMA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| F | 324/330 | 0 | 6 | 27.945 | 34.751 | 83.525 | 2.913 | 16.09 | 5448 |
| B | 330/330 | 14 | 0 | 9.547 | 34.651 | 64.608 | 2.942 | 17.93 | 6016 |
| R | 324/330 | 0 | 6 | 26.206 | 34.743 | 82.270 | 2.883 | 17.65 | 9568 |
| C | 330/330 | 14 | 0 | 9.023 | 34.619 | 63.954 | 2.979 | 17.39 | 6880 |

### Refresh during high complexity

The Q55 segment moves to input indices 30–157 surrounded by the same desktop. Both sequences index the 12 Q55 frames by input number modulo 12. C at index 45 showed risk 6 (size and debt). On return to the desktop, index 165 still showed risk 4, then index 285 returned to QP 34. This precaution can affect sharpness briefly after switching back to text.

| Arm | Out/In | CPU_frames | Replaced | Dispatch_P95 | VDEC_P95 | Local_P95 | Mbps | CPU% | Min_CMA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| F | 323/330 | 0 | 7 | 29.472 | 34.763 | 84.266 | 2.508 | 16.82 | 9284 |
| B | 330/330 | 13 | 0 | 9.533 | 34.638 | 64.853 | 2.592 | 17.88 | 6528 |
| R | 324/330 | 0 | 6 | 29.335 | 34.636 | 85.053 | 2.570 | 18.42 | 9684 |
| C | 330/330 | 13 | 0 | 9.866 | 34.592 | 65.084 | 2.631 | 16.39 | 6884 |

### Text

Each run used 180 inputs. At encoded indices 0, 45 and 165, [text.c](../risk30/text.c) measured the IDR and the next three frames. It measures directional contrast across 91,051 strong luma edges in seven text regions. The passing count covers the 12 samples with a threshold of 90%. PSNR is averaged across the same samples. This metric cannot establish OCR accuracy. B replaced one pending input in the second reporting interval. Brief scheduling noise can trigger assistance even with simple content.

| Arm | Out/In | CPU_frames | Forced_QP | Forced_IDR | Next_P1 | Mean | Min | ≥90%_count | PSNR/dB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| F | 180/180 | 0 | 40 | 85.31% | 84.19% | 91.60% | 84.19% | 8 | 34.85 |
| B | 179/180 | 1 | 40 | 85.31% | 84.06% | 91.57% | 84.06% | 8 | 34.84 |
| R | 180/180 | 0 | 34 | 92.49% | 92.23% | 94.02% | 92.23% | 12 | 36.52 |
| C | 180/180 | 2 | 34 | 92.49% | 92.26% | 94.01% | 92.26% | 12 | 36.50 |

### Short live runs on an idle capture card

Each run used 720 inputs. The display changed naturally. Average JPEG bytes per input indicate different loads. Changes between live runs cannot be attributed solely to individual switches.

| Arm | Out/In | CPU_frames | JPEG_bytes | Dispatch_P95 | VDEC_P95 | Local_P95 | Mbps | CPU% | Min_CMA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| F | 720/720 | 0 | 241676 | 0.808 | 28.369 | 80.456 | 2.090 | 19.79 | 9336 |
| B | 720/720 | 1 | 245407 | 0.767 | 28.646 | 80.730 | 2.137 | 20.27 | 6564 |
| R | 720/720 | 0 | 255559 | 1.086 | 29.351 | 81.962 | 2.607 | 21.82 | 9864 |
| C | 720/720 | 1 | 262807 | 1.194 | 30.160 | 83.200 | 2.674 | 21.08 | 6800 |

## Verification and limitations

```sh
python3 -IB plugin/experiments/burst30/verify.py
```

- Using the pinned sources in the repository, Git and Python, the [offline check](verify.py) reconstructs F and applies [guard.patch](guard.patch) and [assist.patch](assist.patch) in a temporary directory. It checks hashes, frame accounting, risk bits, fixed-input byte totals and playback counters without network or module access. See [risk30](../risk30/README.md) and [tail30](../tail30/README.md) for the build chain and fixtures. Keep the F environment switches at 1/2/1. Assisted arms also need a managed DMA heap descriptor. The measurement patch writes to a local video pipe for isolated testing only.
- The driver passed compilation and MODPOST on N1 with matching config and Module.symvers. The ARM64 release passed 40 tests under QEMU, one ignored. An initial synthetic preflight ended before metrics were collected. Rollback was verified. Incomplete error output prevented a diagnosis. The same guards remained in place on repeat. The incomplete preflight is excluded from the completed trial count.
- In [results.json](results.json), each idr_rows entry lists encoder index, age, forced flag, QP, JPEG bytes, encoded bytes and risk bits. Timing arrays use microseconds and list count, mean, P50, P95, P99, maximum and count above 33,333. For scores and browser intervals the final two columns are minimum and maximum. Active cpu_windows list interval end ms, CPU frames and average JPEG bytes. Browser minutes list minute, presented fps, received Mbps, mean receive-to-expected-display ms, peak interval Mbps and maximum callback gap ms.
- Each trial checked idle devices and hashes and took an exclusive lease. Kernel warnings, reset, temperature at least 70°C or free CMA below 2 MiB trigger a stop. Exit checks covered paired workspace allocation and release, stock meson_vdec, OneKVM container identity and service health. No video, login material or device addresses are published.
