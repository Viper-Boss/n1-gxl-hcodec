# Direct capture on port 3390 · Sharing JPEG input between UVC and VDEC

[中文](UVC-BRIDGE.zh-CN.md) · [Candidate patch](uvc-bridge.patch) · [Offline tests](uvc-bridge-tests.tar.gz) · [Run data](uvc-bridge.json) · [Mobile preview](uvc-bridge-390.png)

[Direct capture bundle, HCODEC import reuse and test results](UVC-IMPORTS.md)

**Offline only, disabled by default, pending deployment.** With identical synthetic input the engine copied 5,075,886 JPEG bytes in ordinary direct mode and zero in shared mode. The two receivers recovered identical 36-picture H.264 segments. This measures application-level JPEG copying. USB packet handling, CPU synchronization, JPEG validation, encoded output and WebRTC still incur costs. Resource use and frame rate on the actual N1 remain unmeasured.

![Local desktop preview, idle after manually selecting the trial](uvc-bridge-1400.png)

## Operating limits

- The service needs engine, on-demand and direct mode enabled along with `--shared-trial-seconds N`. N ranges from 5 to 90 seconds. The default of zero disables the option. The web client cannot extend it.
- Select hardware decoding and direct capture to reveal the shared MJPEG input option. Both checkboxes start clear. Starting requires a separate action. Switching to software or hybrid decoding clears both. Ordinary OneKVM input and direct MMAP remain available.
- The candidate requires exclusive 1920×1080 MJPEG at 30 fps in hardware mode. Origin, session and device availability checks still apply. Failure stops the trial without changing input. The UI shows cumulative engine JPEG copies in MiB, submitted volume, returned inputs and UVC sequence gaps. The engine reports after its first input return and every 30 returns. The console clears the values after stop.
- The timer starts at engine launch and closes the private stop pipe on expiry. The engine also caps capture at 3,600 frames. Cleanup takes additional time and an uninterruptible kernel wait can exceed these limits. The trial excludes lookahead, latest-frame handoff, deferred copying and optional GOP changes.

## Buffer ownership

```mermaid
flowchart TD
    A["Console checks manual request"] --> B["Broker reserves two UVC import slots"]
    B --> C["Pass UVC, VDEC and HCODEC descriptors"]
    C --> D["VDEC allocates and exports two JPEG DMA-BUFs"]
    D --> E["UVC writes slot i"]
    E --> F["Dequeue slot i, synchronize CPU read and validate JPEG"]
    F --> G["Submit the same slot i to VDEC"]
    G -->|"Only after the parser returns slot i"| E
    G --> H["Three decoded YUV420M DMA-BUF planes"]
    H --> I["HCODEC → H.264 → WebRTC"]
```

The broker reserves a DMA-BUF queue under request code `D`. Code `U` still selects MMAP. The reservation precedes driver changes and requires exactly two slots and 0 < sizeimage ≤ 4 MiB. The controller waits for confirmation of shared input with zero copied bytes before reporting a running trial. On shutdown the engine stops streaming and detaches imports with DMA-BUF `REQBUFS(0)` while the exported slots are still alive. The [shutdown protocol](UVC-STOP.md) checks input returns, child exit and the separate broker acknowledgement.

## Paired comparison

The local HTTP controller, Unix descriptor transfer, Rust engine and WebRTC peer ran together. Session metadata and the broker were stubbed. Anonymous memory files, libyuv and x264 simulated the queues and video hardware. Only the input buffering mode changed between runs with identical 1080p 4:2:2 MJPEG pictures and 30 Hz timestamps.

| Normal runs | Direct MMAP | Shared DMA-BUF |
|---|---:|---:|
| Captured / submitted / returned / encoded | 102 / 101 / 101 / 101 | 102 / 101 / 101 / 101 |
| JPEG bytes copied by engine | 5,075,886 | 0 |
| JPEG bytes submitted to decoder | 5,025,892 | 5,025,892 |
| Received source picture IDs | 61–96 | 61–96 |
| Reassembled H.264 bytes | 186,364 | 186,364 |
| RTP packets / reordered packets | 183 / 0 | 183 / 1 |
| Outstanding decoded slots after stop | 0 | 0 |

Each run ended with one prefetched image not yet submitted. Verification recomputed input sizes from the fixture and checked H.264 SHA-256, relative RTP timing, keyframes and separate Y/U/V identifiers after FFmpeg decoding. The receiver reordered one early packet in the shared run. A five-second expiry test returned all 154 submitted inputs. The 13 scenarios also covered stream-off, release, malformed stop pipe, short queue, start, import and synchronization failures. The stop endpoint now consumes the small JSON request body before replying, addressing a connection reset observed during local testing.

**Open hardware questions** include actual uvcvideo import support, cache coherency, CMA pressure and restoration. VDEC may require more contiguous memory with shared input. See the [memory budget](UVC-SHARED.md). These tests establish no CPU, PSS, CMA or network savings on N1 and do not validate 60 fps. A future authorized comparison needs those measurements, camera sequence gaps, browser presentation rate and latency on the same scene, then checks of the camera, original modules and services. OneKVM is unchanged.

## Offline reproduction

Use the [shutdown candidate's build environment](UVC-STOP.md) and local packages in a clean copy of this directory. The test archive includes the updated integration harness. Service and tests retain AGPL-3.0-only. These commands do not install the candidate.

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct uvc-direct-console uvc-shared-input uvc-ahead uvc-latest rtp-stream uvc-defer uvc-refresh uvc-stop uvc-bridge
do
    git -c core.autocrlf=false apply --check --whitespace=error-all "../$p.patch"
    git -c core.autocrlf=false apply --whitespace=error-all "../$p.patch"
done
mkdir checks gop panel
tar xzf ../uvc-latest-tests.tar.gz -C checks
tar xzf ../uvc-refresh-tests.tar.gz -C gop
tar xzf ../uvc-bridge-tests.tar.gz -C panel
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
export CARGO_TARGET_DIR="$N1_CODEC_TARGET_DIR"
export LIBCLANG_PATH="$PWD/../mjpeg-wsl-deps/root/usr/lib/llvm-21/lib"
# Reuse locally extracted amd64 packages, as in UVC-LATEST.
mkdir -p deps/local
dpkg-deb -x ../libx264-dev_*amd64.deb deps/local
dpkg-deb -x ../libx264-165_*amd64.deb deps/local
test -f deps/local/usr/lib/x86_64-linux-gnu/libx264.so
aarch64-linux-gnu-gcc -Wall -Wextra -Werror -fsyntax-only test_uvc_abi.c
python3 -B -m unittest discover -v
node test_playback.cjs
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > combined.sh
N1_CODEC_TEST_WEBRTC=1 bash combined.sh
bash panel/guards.sh
bash gop/guards.sh
python3 -B gop/generate.py trial
bash panel/run.sh trial
python3 -B panel/verify.py trial
cat trial/verified-bridge.json
```

Also run `python -B test_direct_ui.py` with an optional Chrome executable path for headless UI checks. Passed at 1400 and 390 px, plus 29 Python tests, playback script, ARM64 ABI compilation checks, 27 engine tests each on native and ARM64 QEMU, separate WebRTC loopback and 24 CLI rejection cases. Unused code and static linker warnings remain. The static ARM64 engine SHA-256 was `6415db2784466ed37c38c9507a818d4975ee4cc68ad6c1e43b8c09ec58492637`.
