# Direct UVC capture through GXL VDEC and HCODEC

[中文](UVC-DIRECT.zh-CN.md) · [Service architecture](ARCHITECTURE.md) · [Candidate patch](uvc-direct.patch) · 2026-12-20

**[Shared UVC and VDEC input buffers](UVC-SHARED.md)** · Separate engine experiment, off by default and tested offline only.

**[Direct camera switch and UI preview](UVC-CONSOLE.md)** · Off by default, for 1080p30 hardware mode. The console candidate passed local checks and awaits N1 deployment.

**Use 1080p30 for this hardware path.** On this Phicomm N1, the second revision reduced capture and codec CPU time by 45.8% and median process PSS by 0.98 MiB. In a separate WebRTC segment Chrome presented 29.99 fps with every JPEG decoded on the N1's VDEC. At 60 Hz input the hardware path delivered about 37.39 fps to a local sink.

This experiment targets the standalone service. Both sessions ended with stock drivers and 1080p30 MJPEG restored. The OneKVM 0.2.9 application, settings and container were unchanged. The installed service on port 3390 retains its original input path. Direct capture requires exclusive access to an idle camera and cannot share capture with OneKVM.

## Frame path

```mermaid
flowchart LR
    U["USB capture<br/>MJPEG 4:2:2"] --> M["uvcvideo<br/>2 MMAP buffers"]
    M -->|"One compressed JPEG copy"| V["GXL VDEC<br/>JPEG decode"]
    V -->|"YM12 three-plane DMA-BUF"| H["HCODEC<br/>H.264 encode"]
    H -->|"H.264"| R["RTP / SRTP"]
    R --> W["Chrome<br/>WebRTC"]
```

- The control used a C capture process feeding the Rust engine through stdin. In direct mode the decoder worker takes a verified, nonblocking UVC descriptor and removes the extra process, pipe transfer and JPEG reader thread. Both tests bypassed the OneKVM MJPEG server and used the same hardware codecs.
- The engine checks the driver, resolution, cadence, buffer bounds, monotonic timestamps and baseline JPEG sampling header. CPU work includes USB handling, inspecting and copying compressed data, queue management and transport. VDEC exports I420 planes via DMA-BUF. HCODEC releases the frame after encoding. The CPU avoids JPEG decoding, pixel conversion and full raw-frame copies.
- Revision 1 waited for the decoded frame before taking the next JPEG. At 60 Hz we saw 235 missing UVC sequence numbers in addition to the 960 received frames. Producing 719 outputs took longer, yielding 36.13 fps. Revision 2 waits for the driver to return the compressed slot through `DQBUF(OUTPUT)`, then polls both UVC and the decoder capture queue. A newer JPEG can replace an older staged frame before submission. The worker immediately returns the camera buffer. It never overwrites a slot owned by the driver. No extra raw-frame pool is needed.

## Paired live measurements

Linux `6.18.65-ophub`, S905D/GXL, ARM64, USB `345f:2109`, 1920×1080 and a 3000 kbps target. At each cadence we ran pipe, direct, direct, pipe in that order. Each segment received 240 or 480 frames over about eight seconds. The table pools both segments per setting in session 2. Live content varied with time. Mean JPEG sizes were close to 219 kB in all four groups.

| Input and path | Output / received | Output fps | Capture to H.264 P50 / P95 (ms) | CPU (one core) | PSS (MiB) | Free CMA (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 Hz pipe | 480 / 480 | 30.11 | 72.22 / 77.39 | 17.10% | 12.80 | 41.46 |
| 30 Hz direct | 480 / 480 | 30.13 | 69.88 / 73.32 | 9.27% | 11.81 | 41.46 |
| 60 Hz pipe | 590 / 960 | 36.89 | 77.53 / 86.25 | 25.44% | 12.98 | 41.46 |
| 60 Hz direct | 599 / 960 | 37.39 | 63.72 / 71.97 | 11.31% | 11.71 | 41.47 |

- At 30 Hz P95 latency fell by 4.07 ms. P95 output interval fell from 37.74 to 36.12 ms, while the longest interval grew from 48.50 to 51.00 ms. In session 1 both paths also delivered all 480 frames. CPU fell from 17.18% to 9.29% and PSS from 12.58 to 11.81 MiB.
- All four groups in session 2 had zero UVC sequence gaps and zero invalid inputs. At 60 Hz direct mode skipped 361 frames (37.60%) and the pipe skipped 370 (38.54%). Direct mode cut CPU time by 55.5% and P95 latency by 14.28 ms. Throughput improved by just 0.50 fps. The VDEC stage averaged 26.74 ms and HCODEC 13.40 ms. The stages overlap but decode still exceeds the 16.67 ms frame budget. The [30-minute hybrid test](ADAPTIVE-60.md) reached higher rates by decoding some JPEGs on the CPU.
- CPU sums capture and engine child CPU seconds divided by wall time including startup and shutdown, where 100% is one core. Memory uses the median of summed process PSS sampled roughly every 0.5 s. System free CMA barely moved. Total physical RAM savings remain unknown. Deltas use unrounded values.
- Latency starts at the monotonic UVC timestamp truncated to milliseconds and ends when the local in-memory sink reads the complete Annex B frame. Output fps divides the total intervals by elapsed time between first and last output in each segment. Short windows can exceed 30 fps slightly. The comparison excludes WebRTC, the browser and the Python sink's CPU time. It does not measure HDMI source to display latency.

## WebRTC playback

The last segment of session 2 used direct 1080p30 capture. Over 48.10 seconds the engine received 1,440 JPEGs, decoded all 1,440 on VDEC and produced 1,440 H.264 frames. CPU decodes, queue drops and encode errors were zero. VDEC and HCODEC averaged 26.71 and 13.24 ms per frame.

| Metric | Measurement |
| --- | --- |
| Chrome 159, 1920×1080 H.264 | In 41.55 s between valid reports, both decoded and presented counters rose from 6 to 1,252 for 29.99 fps |
| Receiver continuity | Zero reported frame drops, lost packets and freezes. Received payload 2.45 Mbps |
| Receiver timing | Mean decode 0.33 ms, jitter buffer 25.03 ms and receiver processing 25.39 ms. These overlap |
| N1 direct engine with WebRTC | 18.58% of one core, median PSS 23.68 MiB, peak sampled temperature 46°C |
| Same 1,440 frames | MJPEG 315,467,117 bytes (52.47 Mbps), H.264 14,600,008 bytes (2.43 Mbps), 95.37% smaller payload |

Chrome connected after engine startup. The last sender report recorded 1,257 frames sent and zero RTP queue drops. Encoder, sender and browser windows differ. Presentation counts come from `requestVideoFrameCallback` and its `presentedFrames` field. This test did not measure screen-to-screen latency, browser hardware H.264 decoding or final image fidelity. The payload savings come from transcoding. USB still carries MJPEG and the comparison excludes network overhead. No WebRTC pipe control was run, so the 45.8% CPU reduction applies only to the local comparison. This short test covers one live scene.

## Reproduction and restoration

[Base source](n1-codec-source.tar.gz) · [Revision 2 patch](uvc-direct.patch) · [Harness, revision 1 patch and analysis](uvc-direct-bench.tar.gz) · [Session 1 data](uvc-direct-v1.jsonl.gz) · [Session 2 data](uvc-direct-v2.jsonl.gz)

Download the five files into a fresh directory. The first four commands run offline analysis. Apply to a clean base without hybrid patches. The patched Rust files matched the tested sources byte for byte. The engine remains AGPL-3.0-only and the kernel drivers remain GPL-2.0.

```sh
mkdir bench service
# Python 3.11+
tar -xzf uvc-direct-bench.tar.gz -C bench
python3 --version
python3 bench/compare_direct.py uvc-direct-v1.jsonl.gz uvc-direct-v2.jsonl.gz

tar -xzf n1-codec-source.tar.gz -C service
cd service
git apply --check ../uvc-direct.patch
git apply ../uvc-direct.patch
cp ../bench/build-engine.sh ../bench/uvc-pipe.c .
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -static -o uvc-pipe uvc-pipe.c
```

Check the build script paths against the [cross-build environment](ARCHITECTURE.md). Both revisions passed 11 native tests, a separate WebRTC loopback, 11 ARM64 QEMU tests and a static ARM64 build. To reconstruct revision 1 use another clean base and `first-version.patch` from the harness. The device arguments below refer to file descriptors opened and inherited from the parent.

```sh
./n1-codec-engine-arm64 "fd:$DEC" "fd:$ENC" 1920 1080 30 3000 \
  --mode=hardware --jpeg-bt601-full-range --uvc="fd:$UVC" --capture-limit=240
```

Only hardware mode accepts `--uvc`. The engine reads the current format and cadence. Omit the camera flag to keep stdin input. Without a frame limit the parent must supervise termination and restoration. Add `--webrtc-socket=PATH` for WebRTC.

**Device risk.** Use only an idle, recoverable lab device with exclusive access and verified modules and firmware. The harness targets matching broker, paths and device assignments. Swapping shared drivers can disconnect or hang the host. Keep all guards enabled and avoid running it on production systems. Both sessions held the hardware lock, ran media processes unprivileged, removed candidates and restored the original driver and camera settings on exit.

- Use `first_run.py` as `run_sources.py` for session 1. For session 2 use `run_sources.py`, `rtc.py` and `viewer.html` from the harness. Stage each set with its own engine and `uvc-pipe` in separate temporary directories. Supply independently verified hashes to `python3 -EB run_sources.py ENGINE_SHA256 BROKER_SHA256 UVC_SHA256`. For session 2 append a fresh 40-character random hex ticket and use SSH loopback forwarding with `-L 127.0.0.1:29847:127.0.0.1:29847`. On Windows pass the same ticket via stdin to `python -B receiver.py`. Signaling uses loopback and WebRTC media uses the LAN.
- Transient systemd units used `LimitCORE=0`, `TimeoutStopSec=18s` and runtime limits of 115 and 158 seconds respectively. Verify `BENCH_BASELINE_RESTORED`, module hashes, 1920×1080 MJPEG at 30 fps, OneKVM container identity, restart count, health and the standalone service. Both sessions passed restoration checks. Temporary files and the Chrome profile were removed. Published records contain numeric measurements and record types only. No live imagery was saved.
