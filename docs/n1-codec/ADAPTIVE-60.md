# Adaptive luma matching on N1 and a 30-minute WebRTC capture test

[中文](ADAPTIVE-60.zh-CN.md) · [Architecture and earlier experiments](ARCHITECTURE.md) · [Candidate patch](hcodec-adaptive-luma.patch) · 2026-12-20

**Chrome presented 57.22 fps overall and 59.81 fps in the last 20 minutes. The run fell short of sustained 60 fps.** The adaptive filter recovered some text contrast. During intervals with larger input JPEGs and larger encoded frames, HCODEC could not keep up with decoded frames. We chose edge4 for the long run. The experiment used direct capture and a separate engine. OneKVM and the installed service remained unchanged.

![Ten-second observations of presentation, delay, encoding time, CPU, temperature and memory](hcodec-adaptive-30min.svg)

The chart labels show ranges of ten-second observations. Frame rate and CPU use counter differences. Latency uses window medians. Encoding time weights batches ending in the window by frame count. Temperature and RSS use readings near the window end. Viewer time starts at its first valid report and host time at process startup, about eight seconds apart. The table below covers the entire run.

## Long-run results

| Stage | Measurement |
|---|---|
| Capture | 108,591 valid JPEGs at 59.994 fps. Zero invalid inputs, two missing UVC sequence numbers, longest capture interval 32.48 ms |
| Decode | 54,117 VDEC frames and 27,202 plus 27,201 frames on the two CPU workers. Adaptive filtering averaged 3.36 ms of thread CPU and 3.41 ms elapsed per CPU frame |
| HCODEC | 103,616 outputs at 57.24 fps. Mean encode time 14.10 ms including 13.81 ms waiting. 91,232 frames (88.05%) below 16 ms. Maximum 45.56 ms |
| Local losses | 4,975 / 108,591 (4.58%). One mailbox drop, 62 scheduler drops, eight decode drops, 4,904 ready-frame drops and zero encoding errors |
| Bandwidth | 103.47 Mbps MJPEG input vs 3.65 Mbps H.264 payload. Total bytes fell 96.48%, including the effect of dropped frames. Requested 3 Mbps. Counted RTP rate about 3.68 Mbps, excluding some wire overhead |
| WebRTC | Last sender sample showed 103,189 completed frames and zero RTP queue drops. Packetization averaged 0.082 ms per frame. Chrome received 57.23, decoded 57.23 and presented 57.22 fps |
| Browser | 1,802.47 seconds between valid reports. All 1,777 reports showed connected 1920×1080 H.264. Final counters were 103,166 decoded and 103,144 presented. Mean decode time 0.321 ms and jitter buffer delay 20.85 ms |
| Stalls and network | Chrome reported zero dropped frames, zero final packet loss and one NACK. One freeze totaling 238 ms appeared around 05:28. A concurrent NACK does not establish cause. Median / P95 RTT 1 / 2 ms |
| Path latency | Mean dequeue to local encoded output 49.73 ms. Across 1,825 estimates to Chrome presentation, median / P95 / max **89.89 / 119.33 / 140.55 ms**. Median half round trip for clock alignment 3.40 ms |
| N1 load | Capture and engine averaged 120.31% (1.20 cores). System busy 38.77%. Temperature averaged 54.35°C, peak 59°C |
| N1 memory | Combined RSS averaged 45.69 MiB, peak 55.80 MiB. Medians over about the first and last minute were 46.07 and 44.75 MiB. Minimum available memory 823.84 MiB and free CMA 29.57 MiB. No progressive growth observed. A single run cannot rule out longer-term leaks |

### Browser observations by interval

| Minutes | Decoded fps | Presented fps | Median / P95 path, ms | Luma PSNR, dB | Luma SSIM |
|---|---:|---:|---:|---:|---:|
| 0–5 | 52.80 | 52.77 | 97.59 / 125.22 | 24.42 | 0.9169 |
| 5–10 | 51.34 | 51.30 | 106.19 / 120.67 | 24.49 | 0.9089 |
| 10–15 | 59.82 | 59.82 | 88.07 / 94.90 | 30.26 | 0.9841 |
| 15–20 | 59.79 | 59.79 | 87.19 / 93.36 | 30.34 | 0.9848 |
| 20–25 | 59.84 | 59.84 | 87.41 / 93.63 | 30.25 | 0.9847 |
| 25–30 | 59.81 | 59.81 | 88.40 / 94.16 | 30.10 | 0.9832 |

All **115 live quality pairs** matched. Luma MAE was 2.40, pooled PSNR **27.34 dB** and mean SSIM **0.9601**. Quality and frame rate were both lower in the first ten minutes. The better later measurements cannot establish equivalent performance for moving content. Live footage lacked a simultaneous fixed-filter control, so the sharpness comparison relies on the common synthetic fixture below.

### Where frame rate fell

We grouped changes in encoder counters over approximately five seconds, excluding the first batch with no prior reading and the final interval shorter than three seconds. These windows use host time.

| Encoded output | Windows | Input fps | Output fps | HCODEC, ms | VDEC, ms | CPU decode, ms | JPEG / H.264 bytes per frame | Ready drops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| <45 fps | 46 | 59.98 | 40.66 | 24.44 | 29.89 | 34.93 | 285,820 / 15,310 | 4,404 |
| 45 to <55 fps | 3 | 59.99 | 51.23 | 18.81 | 27.12 | 32.78 | 237,519 / 8,878 | 133 |
| ≥55 fps | 311 | 60.00 | 59.74 | 13.02 | 25.81 | 32.45 | 204,933 / 7,221 | 364 |

Sub-45 fps windows totaled roughly 230 seconds, mainly 204–429 seconds after host startup with another window around 490–495 seconds. Larger JPEGs coincided with increased encoding times and larger output frames. At 24.44 ms per encode, a serial encoder can process about 40.9 fps, close to the observed 40.66. Ready-frame drops accounted for 98.6% of local losses. The next useful targets are encoder wait and rate control under heavy input. This run cannot isolate motion, chroma differences or internal search cost. We found no evidence that Chrome decoding or temperature was the primary cause of sustained slowdowns.

**Restoration.** Both the smoke test and long run exited cleanly. We verified the stock decoder and hashes, removed the test encoder and restored 1080p30 MJPEG. OneKVM 0.2.9 passed health checks with unchanged container ID, start time and restart count. Temporary N1 files, uploaded bundles, probes and the Chrome profile were removed. Defaults remain unchanged.

## Preserving text edges

The previous fixed filter brought CPU and VDEC edges closer but softened small type. This candidate changes only visible luma on CPU frames. It computes the same horizontal approximation S, then uses the amount removed from each pixel to decide how much detail to restore.

```text
S = (left + 2 * Y + right + 2) >> 2
D = Y - S
Yout = S + sign(D) * min(abs(D) >> 3, cap)
```

For a pixel of 180 smoothed to 140, the fixed filter keeps 140, edge2 returns 142 and edge4 returns 144. Both adaptive modes leave S unchanged for differences below 8. This is a local response to luma variation. It uses neither text recognition nor frame-rate feedback.

The filter runs after libyuv produces I420, before padding and DMA-BUF write completion. AArch64 NEON processes 16 pixels at a time and preserves the original preceding sample across vector boundaries. A scalar tail handles the end of each row. Edges are replicated and U/V are unchanged. The filter uses no additional frame buffer. Quality instrumentation adds memory separately.

## Selecting edge4

### Reconstructed synthetic text desktop

A generated 1920×1080 Q80 4:2:2 JPEG contains seven panes with 13 lines of 17-pixel type each. Each arm opened a fresh HCODEC session and strictly alternated predecoded VDEC and CPU frames. The request was 3 Mbps, GOP 60 and an initial IDR QP floor of 38 with rate control active. We decoded all 56 H.264 frames, excluded the first eight and compared the remaining 48 P frames against luma from the pre-JPEG RGB image.

| CPU filter | Full Y PSNR | Text ROI Y PSNR | Strong-edge MAE ↓ | Contrast retained ↑ | Bytes / P frame |
|---|---:|---:|---:|---:|---:|
| Fixed | 29.85 dB | 26.70 dB | 26.00 | 48.06% | 4,141 |
| edge2 | 30.15 dB | 26.98 dB | 25.09 | 49.82% | 4,246 |
| **edge4** | **30.32 dB** | **27.16 dB** | **24.61** | **50.92%** | 4,851 |

The text regions cover each pane's body. Strong edges have an absolute horizontal reference gradient of at least 32. Contrast retention divides the sum of reconstructed gradients projected onto the reference sign by the sum of absolute reference gradients. Compared with fixed filtering, edge4 recovered about 0.46 dB of text PSNR and 2.86 percentage points of contrast, at a cost of about 17.1% more bytes per synthetic P frame. Sharpness remained well below the original. This single static fixture cannot represent every font or scene.

### Short live capture runs

The order was fixed, edge2, edge4 and then the reverse. Each pass read 300 valid JPEGs with two CPU workers, stable DMA-BUF slots, no extra VDEC slot reservation and otherwise identical encoding settings. These local output rates use the sum of frame intervals divided by the summed first-to-last packet spans.

| Filter | Output / 600 | Output fps | Mean / P95 HCODEC | Thread CPU / correction | Process CPU | H.264 payload |
|---|---:|---:|---:|---:|---:|---:|
| Fixed | 595 | 59.80 | 13.58 / 15.05 ms | 2.04 ms | 105.52% | 4.01 Mbps |
| edge2 | 595 | 59.85 | 13.72 / 15.00 ms | 3.17 ms | 112.04% | 3.93 Mbps |
| edge4 | 596 | 59.89 | 14.03 / 15.56 ms | 3.17 ms | 110.95% | 4.06 Mbps |

The first fixed pass had 17 missing UVC sequence numbers and a maximum capture interval of 287 ms. The other five had no gaps. The denominator includes only delivered JPEGs. Live content can change across passes. We chose edge4 for its stronger reconstructed text metrics and sufficient short-run headroom. Only this arm received the 30-minute test. These results cannot establish its long-run superiority over the other two.

## Measurement boundaries

- Phicomm N1 (S905D/GXL), Linux 6.18.65-ophub, idle UVC card at 1920×1080, 60 Hz, MJPEG 4:2:2. The lab harness read the card directly. The separate engine used VDEC, two CPU JPEG workers, DMA-BUF, HCODEC and the existing WebRTC sender. A disposable headless Chrome 159 instance on Windows received LAN H.264 and requested a zero jitter buffer target. SSH forwarded loopback-only signaling and measurement traffic. The test bypassed OneKVM HTTP capture, KVM controls and the installed console.
- Browser rates use changes in counters between the first and last valid reports divided by elapsed time. Reception and decoding use `getStats()`. Presentation uses `presentedFrames` from `requestVideoFrameCallback`. Fewer callbacks may fire. This measures submissions to the compositor. It cannot verify physical scan-out or distinct visual content in every frame. Encoder counters include startup and WebRTC negotiation, so the windows differ.
- The delay estimate begins at monotonic UVC dequeue and ends at Chrome's `expectedDisplayTime`, correlated by RTP timestamp. The probe samples about once per second. Every ten reports it estimates clock offset using the fastest of five round trips through the tunnel. Half that round trip indicates the scale of clock uncertainty. Asymmetric paths may bias the estimate. This excludes source latency, pre-dequeue capture time and physical panel scan-out. It does not measure input-to-photon response.
- About every 15 seconds the browser samples a decoded VideoFrame on a 32-pixel grid using 2,040 tiles of 8×8 luma values, or 130,560 pixels. The temporary channel returns these to N1 memory for comparison. The N1 keeps at most 48 recent compressed JPEGs, matches the RTP timestamp and decodes the corresponding input afresh with unfiltered libyuv. Only samples with at most 1 ms between VideoFrame and callback media times qualify. PSNR uses peak 255 and pooled MSE. SSIM uses uniformly weighted blocks and population moments. This measures sampled luma changes from capture JPEG to decoded browser frame, including filtering and encoding. Original HDMI fidelity, chroma error and subjective readability remain unmeasured. No live images were saved or published.
- Host and codec reports are about five seconds apart. Process CPU sums capture and engine time, with 100% equal to one logical core. System usage is separate. Combined RSS can double-count shared pages and includes the diagnostic JPEG history and reference decode buffers. Free CMA is reported separately. Duration arrays contain count, sum, median, P95, maximum and count below 16 ms, with times in ns. Whole-run means use sums and counts. Window P95 values cannot establish a global P95.

## Reproduction and rollback

[Standalone candidate](hcodec-adaptive-luma.patch) · [Short runs](hcodec-adaptive-short.jsonl.gz) · [30-minute records](hcodec-adaptive-30min.jsonl.gz) · [Diagnostic source, scripts and generated clips](hcodec-adaptive-bench.tar.gz) · [Base service source](n1-codec-source.tar.gz)

**Offline analysis.** Unpack the diagnostic archive and place both data files alongside the scripts. The first three scripts use only the Python standard library. Synthetic reconstruction needs NumPy and PyAV, tested with PyAV 19.0.2.

```sh
python3 analyze.py hcodec-adaptive-short.jsonl.gz hcodec-adaptive-30min.jsonl.gz
python3 trend.py hcodec-adaptive-30min.jsonl.gz
python3 timeline.py hcodec-adaptive-30min.jsonl.gz timeline.svg
cp fixtures/desktop.y short/
(cd short && python3 desktop_quality.py)
```

**Standalone candidate.** From the extracted base root, run `git apply --check /path/hcodec-adaptive-luma.patch` then `git apply /path/hcodec-adaptive-luma.patch`. Use a clean base without the earlier fixed-filter patch. The engine reads `N1_MATCH_VDEC_Y` once. Values are `1` for fixed, `edge2` and `edge4`. Missing or invalid values disable filtering. Restart the test engine to change the setting. It affects all frames using that software decode path. We recommend enabling it only in a hybrid experiment. The candidate excludes the test page, tracing and quality instrumentation. Applied independently to the base, it passed 12 native tests, 12 ARM64 QEMU tests, separate WebRTC loopback and a static ARM64 build. The standalone filter differs from the benchmark copy only in formatting and added regression coverage.

**Hardware reproduction.** Temporary driver changes risk a disconnect or hang. The harness targets an idle lab unit with matching verified modules, firmware, installation paths and devices. Extract the base into two clean trees. Copy the contents of `short/` or `soak/` and the JPEG and Y files under `fixtures/` into the corresponding root. Both overlays already include filtering. In the [documented cross-build environment](ARCHITECTURE.md), run `bash build-engine.sh` and `aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -static -o uvc-pipe uvc-pipe.c`. Both runners rely on the installed broker for module verification. The long test adapts diagnostic capture timestamps in nanoseconds to the milliseconds expected by the existing WebRTC packetizer.

- Use separate temporary directories. For short runs, invoke `python3 -EB run_sources.py ENGINE_SHA256 BROKER_SHA256 UVC_SHA256` with independently verified hashes for the ARM64 engine, installed hardware.py and capture tool. This runs two passes per filter with live inputs and writes three purely synthetic clips. Use a fresh directory to avoid collisions.
- For the long run, append a fresh random 40-character hexadecimal ticket and duration `20` or `1800` to the same command. Check the 20-second path first. Forward `-L 127.0.0.1:29847:127.0.0.1:29847` over SSH, with both ends bound to loopback. On Windows pass the same ticket through standard input to `python -B receiver.py`. This waits for the test service and opens Chrome with a disposable profile. Measurement starts at the first presentation callback with about two extra seconds for the statistics window. The deployed application does not need this diagnostic interface.
- We used transient systemd units with core dumps disabled and 115, 85 and 1,865 second runtime limits for the comparison, smoke test and soak respectively. The soak guards against temperature reaching 70°C, available RAM falling below 128 MiB and loss of the viewer. Both engine and capture helper run unprivileged while the outer runner holds the hardware lock. Keep its restoration and health checks. Verify `BENCH_BASELINE_RESTORED`, stock hashes, 1080p30 MJPEG capture and OneKVM container identity and health after the test.
