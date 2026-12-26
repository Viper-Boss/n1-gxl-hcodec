# N1 measurements | Spending more of the budget just after a forced IDR

[P1 tail latency, keyframe pacing and Chrome presentation](HCODEC-PACE.md)

[中文](HCODEC-LOOK.zh-CN.md) · [Candidate patch](hcodec-look/look.patch) · [Verification](hcodec-look/README.md) · [Numeric results](hcodec-look/summary.json) · [Previous macroblock study](HCODEC-MB.md)

**Keep P for further testing. Both switches stay off by default.** The QP ramp alone raised mean text retention over P1–P60 from 82.099% to 85.546% and PSNR by 0.995 dB at 2.763 Mbps. Chrome presented 59.83 fps. Of 33 scheduled P1 calls, 30 finished within a frame. The slowest took 21.092 ms. No arm met all targets.

![Requested QP and text edge contrast after refresh with an 85% guide](hcodec-look/look.svg)

## Design

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. The [same 12 dense desktop pictures](hcodec-tail320/scene.bin.gz) loop at 1080p60 MJPEG 4:2:2. Mode 3 combines VDEC and two CPU workers using original luma with correction disabled. Three shared slots → DMA-BUF → HCODEC → WebRTC → Windows Chrome 159. Step 2 ME stays at 320 for P1 and ordinary P, P QP cap 50, vmalloc CAPTURE, eight-frame RTP queue and 1,150-byte payload limit. Real hardware processed synthetic input. The test never opened the capture card or sampled user content.

All four arms share the same binaries and the previous B settings including typed CBR tables, text regions, 0x180 inter weight, mb_trial=25 and mb_reserve=1. GOP 240, periodic and forced IDR caps 34 and 32, protective floor 40. The 33 refreshes scheduled every 90 encoded frames from 720 to 3600 had mean IDR QP 40. Each arm ran for about 63–65 seconds. A → L ran first, then a restore and P → J. A vs L and A vs P each change one switch. P vs J adds forecasting to the ramp. A and P span sessions. Frame losses, decoder assignments and browser refresh timing can vary. With one run per arm, small differences need replication.

- **A control**. Reserve 4% of the 6,250 bytes per picture at 3 Mbps and 60 fps. Add emitted bytes including IDR headers less 6,000 to debt, bounded to 0–192,000. Subtract 1/32 of debt from the P feedback target of 6,000 with a floor of 3,000.
- **L forecast**. look_ahead estimates the next cost from the previous IDR excess over 6,000 and observed spacing without reading future images. The window is two thirds of that interval, bounded to 48–160 pictures, typically 60 for a gap of 90. Advance 800 bytes per picture for P1–P12, then amortize the predicted excess and advance from P13 through the window. Charge 1/32 of any debt above the unpaid balance. Limit the target to 3,000–6,800. Feedback still runs every eight P pictures, so a higher allowance need not lower QP immediately.
- **P ramp**. look_ramp starts from the successful non-startup forced IDR QP and subtracts two per picture through P3. Here P1–P3 used 38, 36 and 34. Hold 34 through P6 and blend into live rate control over P7–P12, returning fully by P12. Existing protection and retry logic stay intact.
- **J combined**. Enable both switches. Compared with P, average rate fell about 30 kbps and PSNR rose 0.113 dB, but browser path P95 rose 7.19 ms and the rolling one-second peak increased.

## Throughput and browser latency

| Arm | H.264 Mbps | RX Mbps | Encode fps | Presented fps | Path P50 ms | Path P95 ms | Input loss |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 2.765 | 2.742 | 59.81 | 59.69 | 95.18 | 111.01 | 0.34% |
| L | 2.728 | 2.680 | 59.81 | 59.72 | 103.24 | 115.32 | 0.34% |
| P | 2.763 | 2.719 | 59.91 | 59.83 | 95.99 | 109.56 | 0.18% |
| J | 2.733 | 2.659 | 59.83 | 57.25 | 91.99 | 116.75 | 0.31% |

Latency spans the replay timestamp to Chrome's expected display time, excluding scheduled quality samples. Clock alignment contributes uncertainty. HDMI acquisition and physical scanout are outside the measurement. Input loss uses the difference between input and encoded counts. J received and decoded 59.84 fps. Splitting the active browser samples at 34.28 seconds gives 59.82 decoded / 59.64 presented before that point and 59.87 / 53.82 afterwards. The gap opens between decoded frames and presentedFrames despite zero reported drops and freezes. Its specific browser or system cause remains unresolved.

## Mean rate and bursts

| Arm | IDR share | P share | Seconds over 3 | Aligned P95 | Aligned peak | Rolling 1 s peak | Rolling 100 ms peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 0.617 | 2.149 | 37/63 | 3.473 | 3.984 | 4.422 | 19.682 |
| L | 0.617 | 2.112 | 37/63 | 3.471 | 4.472 | 4.472 | 21.305 |
| P | 0.631 | 2.132 | 37/64 | 3.405 | 3.973 | 4.431 | 19.638 |
| J | 0.631 | 2.103 | 37/64 | 3.436 | 4.406 | 4.525 | 19.396 |

Rates in Mbps use elementary H.264 bytes and timestamps before packetization, excluding network overhead. Aligned seconds start at the first frame and omit a partial tail. Rolling peaks use the maximum byte sum in a half-open interval. In each arm all 37 complete seconds containing IDR exceeded 3 Mbps. Every other complete second stayed below 3. Forecasting primarily saved P bytes and left IDR bursts intact. In the first 16 refreshes IDR plus P1–P5 averaged about 178 KB with P versus 170 KB with A.

## Text and quality

| Arm | PSNR dB | Minimum dB | SSIM | Text | P1 text | P6 text | Bright / total | Static Skip |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 27.361 | 25.28 | 0.94935 | 82.099% | 78.87% | 80.05% | 0/3795 | 97.03% |
| L | 27.210 | 25.04 | 0.94836 | 81.655% | 77.99% | 79.36% | 0/3794 | 97.04% |
| P | 28.356 | 27.04 | 0.95473 | 85.546% | 80.86% | 84.88% | 0/3865 | 97.66% |
| J | 28.469 | 27.04 | 0.95514 | 85.500% | 81.14% | 84.75% | 0/3861 | 98.03% |

Decode 16 successive cycles from frame 720, totaling 1,440 pictures per arm. Chrome WebCodecs hardware-preferred and software-preferred paths agreed on the sampled values. Quality uses P1–P60 per cycle, 960 pictures. PSNR pools error across 130,560 luma samples per picture. SSIM averages a grid from scalar FFmpeg decoding. Text compares signed luma gradients at 6,302 static glyph edges with the input. It measures contrast, without assessing OCR accuracy. Per-position means stayed at or above 85% from P7 for P and P8 for J. No frame out of 15,315 exceeded a first-row peak of 200 on the dark top margin. This check is specific to the fixture.

## P1 deadline

| Arm | Mean P1 QP | P50 | P95 | Max | Command to IRQ P95 | Rest P95 | On time | First 16 P95 | All P P95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 40.1 | 16.190 | 18.641 | 24.206 | 16.026 | 2.615 | 27/33 | 24.206 | 16.550 |
| L | 44.2 | 16.178 | 16.464 | 17.282 | 15.885 | 1.415 | 32/33 | 17.282 | 16.507 |
| P | 38.0 | 16.113 | 17.629 | 21.092 | 15.730 | 2.021 | 30/33 | 21.092 | 16.361 |
| J | 38.0 | 16.217 | 17.245 | 18.767 | 15.975 | 2.111 | 28/33 | 17.245 | 16.294 |

Times in ms use the complete encode call for 33 scheduled P1 pictures against 1,000/60 ms. The first 16 P95 retains the earlier comparison window. Segment percentiles cannot be added. Command to IRQ stayed within budget for all 132 P1 samples, peaking at 16.215 ms. P's slowest frame 1801 took 15.514 + 5.578 ms and J's frame 3061 took 15.867 + 2.900 ms. The remainder includes submission, setup, return and dequeue. Scheduling alone cannot be inferred. Correlate wakeup, dequeue and copy times on late frames next, and repeat browser presentation independently.

## Stability and recovery

| Arm | Process CPU | Mean RSS MiB | Min free CMA MiB | Latency samples | Sync half RTT ms | Freezes | Packets lost | RTP queue drops | MB QP <10 / >50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 124.9% | 58.7 | 5.523 | 59 | 5.40 | 0 | 0 | 0 | 6/0 |
| L | 124.0% | 58.3 | 5.836 | 59 | 4.90 | 0 | 0 | 0 | 0/0 |
| P | 125.5% | 58.1 | 6.332 | 59 | 6.20 | 0 | 0 | 0 | 4/0 |
| J | 124.4% | 58.6 | 6.512 | 59 | 4.80 | 0 | 0 | 0 | 3/0 |

100% CPU represents one core. Each arm covers 1,424 P pictures with 8,160 macroblocks each. A few decoded macroblock QPs fell below 10. These are distinct from frame requests. None exceeded 50. Peak temperature reached 56°C. Zero encode errors, retries, CMA allocation failures or kernel warnings. Minimum free CMA reached only 5.52 MiB. Short trials leave long-run stability open. Both sessions restored the original driver with the card at 30 fps. Temporary probes and device test directories were removed. OneKVM 0.2.9 stayed unchanged with no restart and passed its health check. Neither candidate remains active.
