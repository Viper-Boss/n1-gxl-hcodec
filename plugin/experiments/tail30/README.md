# N1 live playback for 30 minutes · VDEC latency and frame loss

[中文](README.zh-CN.md) · [19 device trials](results.json) · [Candidate patch 1](01-timing-and-candidates.patch) · [Candidate patch 2](02-one-in-flight.patch) · [Offline checks](verify.py)

**Playback averaged nearly 30 fps within the mean bitrate target. Seven pending inputs were replaced in minute 29, and text contrast dropped below 90% around a requested IDR.** F remains experimental. Single-variable arm L also reproduced a recoverable encoder timeout.

![Browser fps, video throughput and receive-to-expected-display time per minute](playback.svg)

## Sustained playback with F

An isolated pipeline read the USB camera and sent MJPEG through VDEC, DMA-BUF, HCODEC and RTP to headless Chrome 159 on Windows. The wired LAN path used a temporary UDP relay, independent signaling, H.264 only and a zero extra jitter buffer target. A 12-second preview preceded a separate sustained run. Chrome measured 1,800.002 seconds from the first presentation callback. The device window included startup and drain for 1,815.187 seconds. Do not subtract counts across these different windows. Neither OneKVM nor the installed console handled the test media.

| Stage | Result |
|---|---|
| Capture and encoding | 54,450 valid JPEGs, no sequence gaps or invalid frames. 54,443 H.264 frames at 29.993 fps and 2.478 Mbps. Zero software decodes |
| Browser | 53,996 frames received, 53,995 decoded and 53,993 presented at about 29.996 fps. Zero browser drops, packet loss, freezes, PLI or NACK. Longest callback gap 66.7 ms |
| Bandwidth | Received video payload averaged 2.481 Mbps. Roughly one-second intervals had P95 4.210 and peak 10.127 Mbps. Excludes headers and link overhead |
| Timing | Decoder mean 29.884 ms, P95 32.358, P99 32.863, max 38.797 ms. 165 frames exceeded 33.333 ms. CAPTURE poll P95 31.653 ms, dequeue 0.096 ms and return 0.070 ms. P-frame encoding P95 14.918 ms |
| Latency | Capture timestamp to local H.264 pipe read averaged 79.176 ms, P95 85.722, max 126.976 ms. Chrome averaged 48.53 ms from receipt to expected display, 0.36 ms decoding, 29.76 ms in the jitter buffer and 2.33 ms RTT. Overlapping intervals cannot establish glass-to-glass latency |
| Resources | Mean system CPU 22.64%, temperature mean 49.74°C and peak 54°C. Minimum MemAvailable 476,760 KiB and CmaFree 11,244 KiB. No new CMA allocation failures |
| Stability | 455 IDRs including 363 at QP 34 and 92 at QP 40. No reset, retry, encode error, RTP queue drop or write error during this F run |

**Loss location.** Three consecutive engine windows between seconds 1,727.183 and 1,730.213 saw 1, 4 and 2 mailbox replacements, or 0.0129% of all inputs. Scheduler, decode and ready drops stayed at zero. Chrome averaged 29.883 fps in minute 29 with a low of 25.98 fps over roughly one second. The peak JPEG size rose from 347,463 to 461,219 bytes in the surrounding interval. Aggregates cannot pair individual replacements with specific JPEG sizes. Investigate complex-scene decode waits and short bursts before considering deeper queues.

**Live quality samples.** Matching the original JPEG and H.264 by input timestamp, the test took four consecutive frames at each of 12 IDRs spaced at least 4,300 outputs apart. The last group started at index 47,597, so sampling missed the loss window. Across 48 frames [luma scoring](../periodic30/score.c) averaged 43.36 dB PSNR, 0.99197 SSIM over 8×8 blocks and 95.13% whole-frame strong-edge retention. Minima were 30.37 dB, 0.94624 and 84.49%. The separate text test follows below.

Each chart column covers one minute. Browser minutes list minute number, presented fps, received Mbps, mean receive-to-expected-display ms, peak interval Mbps and maximum callback gap in ms. Drop windows list start and end ms, input and output frames, encoded bytes, scheduler drops, mailbox replacements and encode errors.

## Experimental controls

[Candidate E](../risk30/README.md) previously had only short runs. This experiment holds `n1_risk_flags=7`, the 16.75 MiB workspace, the 1 MiB bitstream area and the retry policy fixed. Startup and periodic IDRs use QP 34 below 300 KiB and 40 at or above the threshold or without a hint. Requested refreshes use 40. The Phicomm N1 runs Linux 6.18.65-ophub on S905D/GXL. All arms use 1920×1080 MJPEG 4:2:2 at 30/1, VDEC filter 3 and HCODEC at 3 Mbps with GOP 120. Both codecs use hardware.

We timed A, changed one variable at a time and combined V, S and M in J. J revealed a queuing penalty, so we followed with L and F.

| Arm | Poll first | Decoder submissions | JPEG mapping | Purpose |
|---|---|---|---:|---|
| A | No | Original | 1024 KiB | E with timing |
| V | Yes | Original | 1024 KiB | Skip speculative DQBUF, keep deadline and re-poll |
| S | No | Up to two | 1024 KiB | One decoding plus one queued |
| M | No | Original | 768 KiB | Reduce compressed input only |
| J | Yes | Up to two | 768 KiB | V + S + M |
| L | No | One | 1024 KiB | Keep just the newest waiting JPEG in the mailbox |
| F | Yes | One | 768 KiB | V + L + M for sustained playback |

### Same 330 inputs

Each arm received 202 copies of the text desktop followed by 128 frames cycling through the previous 12 Q55 stress frames by input index modulo 12. Each run used 82,014,678 input bytes with a refresh at index 45. One run per configuration. Percentiles use the available samples in that run, in milliseconds.

| Arm | Out | Scheduler | Mailbox | Dispatch_P95 | CAP_DQ_P95 | VDEC_P95 | Local_P95 | Min_CMA/KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 326 | 4 | 0 | 27.942 | 1.362 | 34.693 | 84.261 | 9852 |
| V | 325 | 5 | 0 | 28.456 | 0.159 | 34.713 | 85.447 | 10476 |
| S | 326 | 0 | 4 | 58.275 | 1.521 | 34.866 | 114.927 | 10480 |
| M | 325 | 5 | 0 | 27.068 | 1.314 | 34.921 | 84.65 | 11148 |
| J | 326 | 0 | 4 | 59.838 | 0.154 | 34.686 | 115.784 | 11144 |
| L | 325 | 0 | 5 | 26.277 | 1.482 | 34.732 | 82.713 | 10772 |
| F | 324 | 0 | 6 | 29.035 | 0.151 | 34.731 | 83.622 | 11232 |

**CAPTURE poll dominates the wait.** A measured P95 of 0.575 ms for staging, 0.374 for QBUF, 33.743 for CAPTURE poll, 1.362 for CAPTURE DQBUF, 0.050 for input DQBUF and 0.086 for recycling. Poll spans device work, kernel completion and scheduling. This measurement cannot separate their contributions. Percentiles do not add. V eliminated all 326 speculative EAGAINs but overall VDEC P95 remained 34.713 ms, exceeding the 33.33 ms frame budget.

S and J moved waiting into the queue. J added 31.52 ms to A's local P95 for the same output count. F cut 32.16 ms from J and delivered two fewer frames than A. **Keep F experimental.** Counting only scheduler drops would miss the mailbox replacements.

### Live UVC

Each arm targeted 720 frames with the actual display left uncontrolled. Rates use the full engine clock including startup and drain. A averaged 459,236 JPEG bytes per frame compared with about 249,567 in F. Different complexity prevents attributing the 85-frame difference to the changes.

| Arm | Out/In | fps | Mbps | VDEC_P95/ms | Local_P95/ms | CPU% | Min_CMA/KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 635/720 | 26.14 | 2.647 | 38.435 | 129.072 | 23.51 | 9868 |
| V | 720/720 | 29.76 | 2.570 | 29.722 | 82.84 | 20.5 | 10400 |
| S | 720/720 | 29.73 | 2.665 | 29.111 | 81.397 | 20.25 | 10424 |
| M | 720/720 | 29.72 | 2.687 | 29.651 | 82.959 | 21.45 | 11088 |
| J | 720/720 | 29.70 | 2.677 | 29.605 | 83.067 | 21.41 | 11068 |
| L | 528/531 | 29.42 | 2.591 | 28.940 | 81.662 | 19.77 | 10672 |
| F | 720/720 | 29.71 | 2.516 | 31.506 | 85.743 | 20.99 | 11168 |

**L includes a failed first attempt.** At frame 525, 120 frames after the last IDR, a 256,977-byte JPEG below the 307,200-byte threshold returned `-EIO` at QP 34. The snapshot recorded `cmd=3 wait=0 hw=3 status=5 mb=801303ea` and 21,918 of 1,048,576 bytes before reset. After rebuilding the encoder, the same frame at QP 44 produced 41,049 bytes. The guard ended this run and three ready frames were discarded. One UVC URB resubmission warning followed workspace release. This ordering cannot establish a cause. A zero outer error count can hide a recovered failure. A future controlled experiment should test content complexity independently of the size hint.

**CMA.** The negotiated JPEG mapping shrank by 256 KiB. The four decoded slots and the bitstream area stayed intact. System free CMA sampled every fifth frame includes other allocations, so the full observed difference cannot be attributed to this change. Reserving 1,543 parser bytes leaves a maximum JPEG size of 784,889 bytes. The test stops on oversize input without truncation. Use the original size for noisy sources and uncharacterized devices.

### Text contrast

The fixed desktop runs each fed 180 frames. [text.c](../risk30/text.c) measures signed contrast retention across 91,051 strong horizontal luma changes in seven text regions. Each run samples three IDRs and their next three frames, 12 samples total. This metric cannot establish OCR accuracy or text sharpness throughout the live session.

| Arm | Mean_PSNR/dB | Startup | Forced_45 | Periodic_165 | Mean | Min | ≥90%_count |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 34.87 | 92.49% | 85.31% | 92.49% | 91.62% | 84.09% | 8 |
| J | 34.86 | 92.49% | 85.31% | 92.49% | 91.56% | 84.17% | 8 |
| F | 34.85 | 92.49% | 85.31% | 92.49% | 91.58% | 84.18% | 8 |

## Verification and rollback

```sh
python3 -IB plugin/experiments/risk30/verify.py
python3 -IB plugin/experiments/tail30/verify.py
```

- [Offline verification](verify.py) applies the previous [engine patch](../risk30/engine.patch), [measurement output](../periodic30/measurement-only.patch), [timing and three switches](01-timing-and-candidates.patch) and [one-in-flight option](02-one-in-flight.patch) in order in a temporary directory. It checks both source manifests and the aggregate counters. See the previous experiment for the build environment. The ARM64 release passed 38 tests under QEMU with one ignored. The E kernel module was rebuilt and passed MODPOST. The installed service, kernel and DTB stayed unchanged.
- Experimental engine settings in `N1_TAIL_VDEC / N1_TAIL_DEFER / N1_TAIL_CMA` order are `000 / 100 / 010 / 001 / 111 / 020 / 121` for A, V, S, M, J, L and F. Use `1920 1080 30 3000 --mode=hardware --hardware-30 --jpeg-bt601-full-range`. The measurement patch writes video into a local pipe. Restrict it to controlled testing. Offline verification requires no device access or module loading.
- In [results.json](results.json), timing arrays contain count, mean, P50, P95, P99, maximum and count above 33,333 µs. Dispatch covers engine receipt to decoder pickup in complete batches of 30. Release measures decoded slot return, p covers P-frame encoding and ingest spans engine receipt to encode completion. Scores, output_windows, thermal_mc and browser intervals list count, mean, P50, P95, P99, minimum and maximum. Progress rows every 900 frames contain input and encoded counts, temperature in millidegrees Celsius, minimum free CMA in KiB, maximum JPEG bytes, cumulative CPU percent and latest RTP sent-frame count.
- Each trial checked idle devices, service and module hashes and took an exclusive lock. After the bounded process exited, we checked paired workspace allocations and frees, stock meson_vdec, OneKVM container identity, start time and health. Quality samples were decoded in N1 memory. Only counters were retained. No capture, session material or device addresses are published.
