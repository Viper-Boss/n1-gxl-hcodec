# Keeping the latest pending picture when HCODEC falls behind

[中文](UVC-LATEST.zh-CN.md) · [Engine patch](uvc-latest.patch) · [Test sources](uvc-latest-tests.tar.gz) · [Per-frame data](uvc-latest-stress.json) · [Picture order checks](UVC-PIXEL-ORDER.md)

[Next stage: on-demand H.264 fragmentation for WebRTC](RTP-STREAM.md)

**Offline candidate, off by default.** Interactive viewers may prefer a fresher picture when the encoder falls behind. This option skips more intermediate pictures to reduce queueing. Leave it off if continuity matters more. The original path can also skip pictures under pressure. No changes were deployed to the N1, OneKVM, the 3390 console, kernel or firmware.

![Emulated queue wait P95, pictures encoded out of 72 and peak surfaces held for each load.](uvc-latest.svg)

## Ownership and shutdown

While HCODEC processes a picture, the existing encoder channel can hold a second picture that cannot be replaced. The main thread can hold a third. With this option the direct capture and decode worker hands decoded YUV pictures straight to the encoder worker through one replaceable slot.

1. The encoder owns the current picture until it dequeues the input buffer. A fatal error stops the encoder before releasing that picture.
2. Only pending pictures can be replaced. The worker returns the old VDEC surface outside the lock and increments `ready_drops`. The encoder counts a new input when it takes the picture. This policy never removes encoded H.264 reference pictures.
3. The completion channel holds one result. The encoder releases the used pixel buffer before waiting on a blocked output. Normal shutdown drains the final picture. Cancellation wakes waiters and disconnects the result channel before joining the worker.
4. A failed `QBUF` when returning a surface reaches the main thread even if the stream ends immediately afterwards. VDEC still allocates all four surfaces. A lower peak number held does not reduce the size of the pool or imply CMA savings.

## Measurements

These runs used shared input with lookahead disabled. Each run started with 72 synthetic 1080p JPEGs. The P95 interval starts when the emulated decoder produces a picture and ends when the emulated encoder accepts it. The calculation excludes skipped pictures, so read the wait and output columns together. These WSL timings cover only that queue.

| Load | Wait P95, original → latest | Encoded, original → latest | Peak held, original → latest |
|---|---:|---:|---:|
| 30 Hz paced | 0.167 → 0.097 ms | 72 → 72 | 1 → 1 |
| 60 Hz paced | 0.152 → 0.084 ms | 72 → 72 | 1 → 1 |
| 30 Hz slow encoder | 70.755 → 31.242 ms | 60 → 59 | 4 → 3 |
| 60 Hz slow encoder | 55.767 → 15.991 ms | 31 → 30 | 4 → 3 |
| 60 Hz six-picture bursts | 30.810 → 10.332 ms | 36 → 24 | 4 → 3 |

The 60 Hz slow runs produced 112,885 and 112,898 H.264 bytes respectively, despite encoding one fewer picture. The burst streams fell from 112,330 to 94,338 bytes while omitting 12 more pictures. These are whole-stream totals for x264. They cannot predict network bitrate on the N1.

- **Paced runs** waited for the previous surface to return. At each nominal capture timestamp rate, all paced controls produced byte-identical H.264 streams.
- **Slow runs** added 31.5 or 15 ms before software decoding each picture and held the mock encoder for at least 40 ms per picture. Timing varies with scheduling, host load and content.
- **Bursts** held picture 1 at the encoder until the next five arrived. The original path encoded 1, 2 and 6. The new path encoded 1 and 6. By the time the original path submitted picture 2, four newer pictures were available.
- **Blocked output and failures** included a 400 ms reader pause. The engine encoded 50 pictures, replaced 22 and delivered the final picture. Capture, encoder and output pipe failures surfaced with no outstanding buffers. A deliberately failed final return reported an error after 71 successful returns.

Of 31 cases, 27 completed normally and returned all 1,944 surfaces. FFmpeg decoded 1,371 outputs for timestamp and Y, U and V picture ID checks. Four cases injected faults. Each `samples` entry lists the synthetic picture ID, the number of newer pictures ready at submission and the wait in microseconds. Separate checks passed on the native host and ARM64 QEMU (18 each), plus a WebRTC loopback, existing queue regressions and eight invalid flag combinations. The stress suite used libyuv, x264 and memory-backed mock devices. N1 throughput, CPU, CMA, bandwidth and browser performance remain unmeasured for this patch.

## Reproduction and future hardware checks

Start with a clean copy of this directory. Follow the [picture order](UVC-PIXEL-ORDER.md) and [build](ARCHITECTURE.md) notes for offline Cargo sources, cross tools, QEMU, libclang, libyuv, Python, Pillow, NumPy and FFmpeg. This example extracts Ubuntu amd64 x264 packages locally. Adjust `checks/stress.sh` for existing libraries. It expects `llvm-21/lib` and `x86_64-linux-gnu` under `../mjpeg-wsl-deps/root/usr/lib/`. The regression script adds the disabled option to the previous tests in a temporary directory. Service and test code use AGPL-3.0-only.

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
mkdir checks deps
tar xzf ../uvc-latest-tests.tar.gz -C checks
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct.patch uvc-shared-input.patch uvc-ahead.patch uvc-latest.patch; do
    git apply --check --whitespace=error-all "../$p"
    git apply --whitespace=error-all "../$p"
done
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash checks/regress.sh ..
(cd deps && apt-get download libx264-dev libx264-165 &&
    dpkg-deb -x libx264-dev_*amd64.deb local &&
    dpkg-deb -x libx264-165_*amd64.deb local)
python3 -B checks/verify_stress.py generate samples
bash checks/stress.sh samples
python3 -B checks/verify_stress.py verify samples
```

The engine accepts `--uvc-latest` only in hardware mode with an inherited nonblocking UVC descriptor, 1920×1080, 30 or 60 Hz and `--capture-limit=1..1200`. It works independently of shared input and lookahead. A future hardware comparison should vary only this switch while holding capture format, input path, encoder settings and scene constant. Measure browser presentation latency, delivered frame rate, skipped pictures and resource use. Use an idle exclusive device, an external timeout and restoration checks.
