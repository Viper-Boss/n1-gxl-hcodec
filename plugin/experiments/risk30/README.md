# Adaptive IDRs and CMA at 1080p30

[中文](README.zh-CN.md) · [Previous diagnosis](../periodic30/README.md) · [22 trials](runs.json) · [Offline checks](verify.py)

**Combined candidate E delivered 2,037 frames across nine independent runs. All 25 IDRs succeeded on the first attempt.** The live arm delivered 1,199 of 1,200 frames in 40.228 seconds at 2.818 Mbps. Periodic IDR text contrast retention rose from 85.31% to 92.49% on a fixed desktop. Complex scenes still reduce throughput, and short windows can exceed the bandwidth target. The trials cannot rule out future `-EIO` errors. This candidate remains outside the default release.

## Design

Phicomm N1, S905D/GXL, Linux 6.18.65-ophub, enhanced hardware decode, 1920×1080 MJPEG 4:2:2 at 30/1, VDEC filter 3, HCODEC 3,000,000 bit/s and GOP 120. Every arm ran the same instrumented module and engine with one read-only load parameter, `n1_risk_flags`.

- **A (0)** retains the previous protection with QP 38 at startup and 40 for requested and periodic IDRs.
- **B (1)** adapts periodic IDRs only.
- **C (2)** adapts startup only.
- **D (4)** trims 256 KiB of unused DMA tail space only.
- **E (7)** combines B, C and D. Requested refreshes, P-frame transitions, timeout, reference offsets and 1 MiB bitstream capacity stay unchanged.

The engine carries the original JPEG size with each decoded frame. The single synchronous encoder thread writes a private V4L2 control before submission. The driver binds the hint to the OUTPUT buffer on enqueue and clears the pending value. Equal sizes trigger another write. Adaptive IDRs use QP 34 for 4 through 307,199 bytes and 40 from 300 KiB up or on a missing hint, subject to control bounds. This heuristic was selected for this capture path and the existing Q55 failure fixture. JPEG tables, noise and chroma can affect size. Recheck on other capture cards.

Adaptive IDRs qualify for a single QP 44 retry only after an EIO with a confirmed MB_HEADER stall, stable nonzero partial bytes below capacity, an allowed QP range and confirmed instance shutdown. The same pinned input is reused. Initial failures and retries are counted separately. On detecting a fault the harness stops feeding input, drains queued work and restores stock. E never needed a retry.

## Live capture

The independent UVC reader retained the existing format, collecting 1,200 valid JPEGs per arm in A–E order. Each ran about 40 seconds and requested a refresh after 45 outputs. Each produced 11 IDRs. No live arm had an encoding error, retry or failed CMA allocation.

| Arm | Mask | Output | UVC gaps / scheduler drops | Overall fps | Mbps | Mean / P95 latency ms | System CPU | Min free CMA KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 0 | 1,200 | 0 / 0 | 29.846 | 2.575 | 81.09 / 84.21 | 21.59% | 6,312 |
| B | 1 | 1,200 | 1 / 0 | 29.809 | 2.539 | 80.49 / 83.45 | 20.93% | 5,956 |
| C | 2 | 1,200 | 0 / 0 | 29.848 | 2.537 | 80.43 / 83.52 | 21.75% | 6,244 |
| D | 4 | 1,198 | 0 / 2 | 29.788 | 2.807 | 86.19 / 100.07 | 22.47% | 6,928 |
| **E** | **7** | **1,199** | **0 / 1** | **29.805** | **2.818** | **83.02 / 88.67** | **21.74%** | **4,976** |

Of nine periodic IDRs in E, two selected QP 34 and seven selected 40. Mean VDEC / HCODEC times were 31.41 / 14.09 ms. The stages overlap. Maximum output gap was 71.28 ms, maximum capture-to-encode latency 127.13 ms and final temperature 48°C. B had one UVC sequence gap and a 67 ms maximum input gap. D and E lost two and one frames respectively in scheduling.

Overall rates include startup and drain. Bitrate counts H.264 payload. Latency runs from the UVC monotonic timestamp to a complete H.264 access unit in the local pipe, excluding network, browser and display. System tick deltas include capture and instrumentation. Live input varied from 341 to 389 MB. Differences in throughput and bandwidth cannot be attributed solely to the patch.

## Fixed inputs and stability

The mixed scene contains 202 identical desktop inputs followed by 116 identical Q55 inputs, all decoded in hardware. Sequence 45 is a forced refresh, 165 is still the desktop and 285 is Q55. Cold trials start immediately with 180 Q55 inputs and no refresh, reaching the periodic IDR at 120.

| Arm | Mixed scene QP at 0 / 45 / 165 / 285 | Output | fps | Mbps | Q55 cold output / fps / Mbps |
|---|---|---:|---:|---:|---|
| A | 38 / 40 / 40 / 40 | 314 | 29.639 | 3.051 | 174 / 28.904 / 3.046 |
| B | 38 / 40 / 34 / 40 | 313 | 29.565 | 3.084 | — |
| C | 34 / 40 / 40 / 40 | 314 | 29.631 | 3.000 | 173 / 28.800 / 2.969 |
| D | 38 / 40 / 40 / 40 | 314 | 29.603 | 3.126 | 174 / 28.880 / 3.043 |
| E | 34 / 40 / 34 / 40 | 314 | 29.625 | 2.962 | 173 / 28.819 / 2.921 |

Cold B reproduced one `-EIO` at sequence zero with QP 38, status 5 and 63,236 of 1,048,576 bytes. A QP 44 retry succeeded. The guard stopped the arm after seven inputs and four outputs. Its partial measurements are excluded from the full-run comparison. Startup protection was off in B. C and E selected 40 at Q55 startup and succeeded on the first attempt. E also passed five additional 36-input Q55 starts without a retry. Short-window rates ranged from 3.125 to 3.392 Mbps. Each cold start recreated the codec instances without rebooting the host.

## Quality and text

JPEG and H.264 were paired by PTS in N1 memory. After restoration FFmpeg 6.1 decoded the luma planes. Each live arm sampled the first four IDRs and their P1–P3 frames. Mean luma PSNR / SSIM for the first two periodic IDRs was 30.88 dB / 0.9530 in A and 36.27 dB / 0.9844 in E. Both E samples used QP 34. They do not cover the subsequent seven high-risk IDRs. On the fixed Q55 periodic frame, A and E both measured 27.73 dB / 0.9623.

Two separate 180-frame runs delivered every frame of the same text desktop. [text.c](text.c) measures 91,051 horizontal edges with input luma differences of at least 32 in seven text regions. Retention divides output contrast projected along the input edge direction by absolute input contrast. OCR accuracy was outside the test.

| Text sample | A region PSNR / retention | E region PSNR / retention |
|---|---:|---:|
| Startup | 29.85 dB / 88.11% | 33.11 dB / 92.49% |
| Requested IDR 45 | 28.32 dB / 85.31% | 28.32 dB / 85.31% |
| Periodic IDR 165 | 28.32 dB / 85.31% | 33.11 dB / 92.49% |

## CMA and verification

The HCODEC workspace fell from 17 MiB to 16.75 MiB, leaving 56 KiB after the CBR table. All DMA allocation and release sizes matched. System CMA totaled 262,144 KiB and was sampled every five frames. E had 39,280 / 4,976 / 37,520 KiB free before, at the sampled minimum and after restoration. The smaller request did not consistently improve system-wide minimum headroom.

The command below verifies patches, digests, layout and records offline from the repository root. Create a new tree using [profile/apply.py](../../profile/apply.py), then apply [observation](../periodic30/01-observe.patch), [periodic protection](../periodic30/02-protect.patch) and [HCODEC](hcodec.patch) in order. The matching [engine patch](engine.patch) is relative to the repository root and requires the new control. Use the [measurement patch](../periodic30/measurement-only.patch) for testing only, with stdout connected exclusively to a local memory pipe. The [existing fixture archive](../../../docs/n1-codec/hcodec-adaptive-bench.tar.gz) contains `fixtures/desktop.jpg` and `fixtures/scene-q55.jpg`.

On-device module build and MODPOST passed. The ARM64 engine suite passed 37 tests with one ignored. All 22 runs confirmed stock restoration and unchanged OneKVM 0.2.9 container identity and startup state. Live images remained in memory on the N1. No candidate was installed into the persistent service.

```sh
python3 -IB plugin/experiments/risk30/verify.py
```

| SHA-256 | |
|---|---|
| amvenc_avc.ko | `5bb0392de4e512370ba9f07731ff0e41c77a638a6a923b194ba53dd57d29f075` |
| n1-codec-engine-arm64 | `99d14a2a5e63dfe5f00150acc015ed4ef5ba40bf55fd041c0f05c069a1da6053` |
