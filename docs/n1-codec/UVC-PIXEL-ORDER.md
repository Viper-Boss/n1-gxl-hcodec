# Verifying picture order through MJPEG, H.264 and WebRTC

[中文](UVC-PIXEL-ORDER.zh-CN.md) · [Test sources](uvc-pixel-order-tests.tar.gz) · [Reproduced results and checksums](uvc-pixel-order.json) · [Lookahead candidate](UVC-AHEAD.md)

**[Latest frame under encoder pressure](UVC-LATEST.md)** - Optional direct handoff, with synthetic queue tests.

**Offline results**　All 432 frames in six controls matched the expected frame IDs and timestamps after decoding. All five injected failure cases were detected. Replaying one control over local WebRTC preserved all 77 H.264 NAL units in order.

These tests used synthetic pictures, software codecs and emulated V4L2 devices. They involved no N1, capture card, OneKVM or browser. Keep the test executable off the device.

```mermaid
flowchart LR
    A["72 JPEG<br/>Y / U / V frame IDs"] --> B["UVC mock<br/>MMAP or DMA-BUF"]
    B --> C["Rust direct worker<br/>off / 0 / 25 ms"]
    C --> D["libyuv<br/>JPEG → I420"]
    D --> E["Rust DMA buffer leases<br/>four surfaces"]
    E --> F["x264<br/>H.264"]
    F --> G["FFmpeg<br/>pixel checks"]
    F --> H["WebRTC replay<br/>localhost"]
    H --> I["RTP → NAL"]
    I --> G
```

## Why check pixels?

Timestamps can follow FIFO order even when a surface contains stale pixels. Each synthetic 1920×1080 baseline 4:2:2 JPEG carries a frame number in each of the Y, U and V planes. Each plane includes eight ID bits and their complements. The two chroma planes have different masks. After FFmpeg decodes the H.264 stream the verifier samples the center of each tile separately on each plane. It rejects a broken complement, an ID inconsistent with its timestamp, or a tile within 20 code values of the threshold. These samples check order and cannot establish full-picture quality.

The candidate Rust engine ran its direct worker, decode scheduler, encoder worker, lease management and H.264 output. A private test build wraps ioctl and poll at link time. Memory files stand in for UVC, VDEC, HCODEC and DMA-BUF. libyuv decodes JPEG to I420 and x264 encodes Baseline at CRF 18 without B frames. Each handoff checks the three plane descriptors and lengths. Surface recycling requires the encoder to have returned its input first.

## Controls

Each run consumes 72 pictures with nominal 60 Hz timestamps. The emulator controls readiness and waits for the previous lease to return before delivering the next decoded picture. This isolates ordering and buffer lifetime. Runtime does not estimate N1 performance.

| Emulated input | Lookahead | Peak in flight | Early submits | Matched / released |
|---|---|---:|---:|---:|
| MMAP copy | Off | 1 | 0 | 72 / 72 |
| MMAP copy | Immediate | 2 | 71 | 72 / 72 |
| MMAP copy | 25 ms | 2 | 70 | 72 / 72 |
| Shared | Off | 1 | 0 | 72 / 72 |
| Shared | Immediate | 2 | 71 | 72 / 72 |
| Shared | 25 ms | 2 | 70 | 72 / 72 |

All six engine outputs were byte-identical. Frames 1 and 61 were keyframes. At the 25 ms gate, the last picture drained serially at the input limit. The gate is a submission policy and does not measure latency. Hardware counters in this build reflect an emulated backend and cannot demonstrate physical VDEC execution.

## Faults with correct timestamps

| Injected fault | Independently decoded result |
|---|---|
| Exchange frames 13 and 14 | All planes report 13 → 14 and 14 → 13 |
| Repeat frame 12 at 13 | All planes report 13 → 12 |
| Stale Y only | Only Y reports 13 → 12 |
| Stale U only | Only U reports 13 → 12 |
| Stale V only | Only V reports 13 → 12 |

All fault runs retained the correct counts, timestamps and buffer returns. The offline verifier detects the errors. No per-frame pixel checks were added to the deployed service.

## WebRTC loopback

The shared 25 ms stream was replayed through the engine's WebRTC sender to a local Rust receiver. Both peers used loopback addresses only. After IDR warm-up the test sent one picture and waited for its marker before sending the next. The receiver verified the 90 kHz clock and RTP sequence numbers, then depacketized each frame. The 72 frames used 239 RTP packets including 232 FU-A and two STAP-A packets. There were zero sequence gaps, timestamp errors and sender queue drops. All three planes matched after a second FFmpeg decode.

The H.264 stream was 220,626 bytes before packetization and 220,629 after reassembly. Annex B start codes can have different lengths. Removing those prefixes left 77 identical NAL units in identical order. The two-stage replay does not measure live network throughput or browser presentation.

## Reproduction

Start in a fresh copy of this directory on Linux or WSL with the [engine build environment](ARCHITECTURE.md). Prerequisites include the offline Cargo cache, GCC, libclang, libyuv, Python, Pillow, NumPy and FFmpeg. The verifier accepts the `FFMPEG` environment variable or an `imageio-ffmpeg` binary. These runs used WSL for Rust and C and Windows Python for generation and verification. Different library versions or CPU features may change encoded hashes.

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
mkdir checks deps
tar xzf ../uvc-pixel-order-tests.tar.gz -C checks
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct.patch uvc-shared-input.patch uvc-ahead.patch; do
    git apply --check --whitespace=error-all "../$p"
    git apply --whitespace=error-all "../$p"
done
# Local Ubuntu amd64 packages, extracted without installation
(cd deps && apt-get download libx264-dev libx264-165 &&
    dpkg-deb -x libx264-dev_*amd64.deb local &&
    dpkg-deb -x libx264-165_*amd64.deb local)
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
python3 -B checks/pixels.py generate samples
bash checks/run.sh samples
bash checks/loop.sh samples
python3 -B checks/pixels.py verify samples
```

The example extracts Ubuntu amd64 x264 165 packages into the workspace. Adjust xlib, ylib and LIBCLANG_PATH in `checks/run.sh` to use existing libraries. Engine and tests retain AGPL-3.0-only. The archive contains no engine binaries, third-party libraries or recordings. Keep `samples/verified.json` for comparison. A future device test still needs distinguishable synthetic pictures to validate firmware ordering, synchronization and buffer returns before live throughput, CPU, CMA and bandwidth measurements.
