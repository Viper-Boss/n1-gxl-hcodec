# Direct capture · Verifying buffer return on stop

[中文](UVC-STOP.zh-CN.md) · [Console and screenshots](UVC-CONSOLE.md) · [Candidate patch](uvc-stop.patch) · [Offline test sources](uvc-stop-tests.tar.gz) · [Run data](uvc-stop.json)

[New candidate: timed shared input in the independent console](UVC-BRIDGE.md)

**Offline candidate, pending deployment.** This tests the shutdown path between the independent console on port 3390 and the Rust engine. No N1 connection, camera access, driver operations or OneKVM changes occurred. Direct capture stays off by default. It requires manual selection of hardware mode and exclusive access to 1920×1080 MJPEG at 30 fps. OneKVM MJPEG remains the usual input.

## Data path

```mermaid
flowchart LR
    U["UVC capture"] -->|"MJPEG · MMAP"| J["Copy compressed frame to VDEC input"]
    J --> V["VDEC decode"]
    V -->|"Three YUV420M planes · DMA-BUF"| H["HCODEC encode"]
    H --> R["H.264 → RTP → WebRTC"]
    C["Console on port 3390"] -->|"Descriptors and stop signal"| J
    C -->|"Signaling"| R
```

Direct capture bypasses local HTTP forwarding of MJPEG. On the target, CPU work still includes copying compressed frames, queue management, RTP and WebRTC. The two video blocks share the larger decoded pixel buffers through DMA-BUF. The service leaves shared compressed input, lookahead, latest-frame handoff, deferred copying and optional GOP experiments disabled. This build explicitly selects `rtp-stream` and keeps the existing build defaults intact.

## Stop sequence

The earlier candidate sent SIGTERM on stop, which could skip Rust destructors. Use a matched controller and engine. Only the direct command adds `--uvc-stop-stdin`. Its private stdin pipe carries no media.

1. The console checks the initiating session. HTTP 202 acknowledges the request. The supervisor normally polls at 250 ms intervals and closes the pipe writer.
2. The engine sees EOF at a frame boundary and stops submitting JPEGs. It checks input returns, calls UVC `STREAMOFF`, unmaps buffers and requests `REQBUFS(0)`. Decoded pictures can finish encoding and return their VDEC slots. An unsubmitted prefetched image may be discarded.
3. Initial fault injection found an invalid pipe event could surface before the last picture returned. The mailbox now preserves pipe and camera cleanup failures until outstanding work drains, even across a subsequent normal finish. The engine emits `uvc_stopped` only after successful cleanup.
4. The controller checks that acknowledgement and the exit code. After child exit it releases the lease and checks the broker's separate `R` reply. Wait for `idle` on normal stop. A missing acknowledgement, failed exit, timeout or unconfirmed restoration yields `error`. After a 2.5 s grace period the controller tries SIGTERM, then SIGKILL after another 2 s if necessary. Uninterruptible kernel waits can exceed these times.

## Evidence and limits

The HTTP routes, Unix socket transfer of three descriptors, Rust engine, localhost WebRTC peer and independent FFmpeg decode ran locally. Session metadata and the hardware broker were stubbed. Anonymous memory files, libyuv and x264 stood in for UVC, VDEC and HCODEC. Counts below describe one run and vary with scheduling.

| Scenario | Captured | Submitted / returned / encoded | Outstanding decoded slots | Engine ack | Final state |
|---|---:|---:|---:|---|---|
| Normal stop | 102 | 101 / 101 / 101 | 0 | Yes | idle |
| UVC stream-off failure | 40 | 39 / 39 / 39 | 0 | No | error |
| MMAP release failure | 39 | 38 / 38 / 38 | 0 | No | error |
| Data on stop pipe | 33 | 32 / 32 / 32 | 0 | No | error |

One prefetched image remained unsubmitted in the normal run. A receiver joining midstream collected 183 RTP packets carrying 36 H.264 pictures with 186,364 bytes of reconstructed video. FFmpeg decoded the frame IDs in Y, U and V independently. All matched source pictures 61–96 with keys at receiver positions 1 and 31 and exact relative RTP timing. The test also checked refusal of another session's stop request, process CPU, PSS, codec and RTP statistics via the status API, and clearing of these fields after stop.

Checks passed for 26 Python tests, playback, ARM64 ABI compilation, 27 engine tests each on native and ARM64 QEMU, a separate WebRTC loopback and 18 CLI rejection cases. Unused code and static linking warnings remain. These synthetic results cannot establish N1 throughput, savings, browser latency or driver restoration. The mock broker checks child exit ordering only. Device acceptance still needs real authentication, camera reacquisition, browser presentation and verification of services and loaded drivers. No 60 fps validation here.

## Offline reproduction

Start from a clean copy of this directory. Follow the [build notes](ARCHITECTURE.md) and [queue tests](UVC-LATEST.md) for offline Cargo sources, cross tools, QEMU, libclang, libyuv, Node, Python, NumPy, Pillow and FFmpeg. Place both matching amd64 x264 packages here. Adjust library paths for the local environment. This run used WSL for builds and loopback, Windows Python for fixture generation and verification. Service and tests retain AGPL-3.0-only. These commands are for offline testing only.

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct uvc-direct-console uvc-shared-input uvc-ahead uvc-latest rtp-stream uvc-defer uvc-refresh uvc-stop
do
    git -c core.autocrlf=false apply --check --whitespace=error-all "../$p.patch"
    git -c core.autocrlf=false apply --whitespace=error-all "../$p.patch"
done
mkdir checks gop panel
tar xzf ../uvc-latest-tests.tar.gz -C checks
tar xzf ../uvc-refresh-tests.tar.gz -C gop
tar xzf ../uvc-stop-tests.tar.gz -C panel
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
cat trial/verified-stop.json
```

Static ARM64 engine SHA-256 was `fa8299048ae461fbef43c21381b00f42620c78fbddbf20a5130819e98de3afc7`. This publication contains sources, tests and aggregate data. Preserve the existing deployment. The old installer's pinned versions do not cover this candidate.
