# Stable HCODEC import indices and consolidated direct capture patch

[中文](UVC-IMPORTS.zh-CN.md) · [Full service patch](uvc-imports-full.patch) · [Incremental patch](uvc-imports.patch) · [Test archive](uvc-imports-tests.tar.gz) · [Offline results](uvc-imports.json) · [Earlier trace analysis](uvc-imports-history.json)

[Idle sampling for direct capture · off by default](UVC-VIEWER.md)

**Off by default, offline only, pending deployment.** This candidate reduces DMA-BUF rebinding when passing pictures from VDEC to HCODEC. In four emulated runs, rebinding events per 101 encoded pictures fell from 87 to zero. All four WebRTC peers reconstructed identical 36-picture segments. Changes to CPU, memory, latency and throughput on the N1 remain unmeasured.

![Independent console with synthetic import statistics](uvc-imports-1400.png)

[Mobile preview](uvc-imports-390.png) · Local Chrome screenshots use fixed demonstration values with no capture device.

## Where the change applies

[Shared JPEG input](UVC-BRIDGE.md) handles compressed frames between UVC and VDEC. This option controls how HCODEC references decoded pixel planes. Either option can be enabled independently.

```mermaid
flowchart LR
    A["MJPEG capture"] -->|"MMAP copy or shared input"| V["VDEC"]
    V -->|"DQBUF returns the actual slot i"| D["Exported Y, U, V planes"]
    D -->|"Same DMA-BUF set at index i"| E["HCODEC input indices 0–3"]
    E -->|"Return i after input and bitstream dequeue"| V
    E -->|"One bitstream slot"| R["H.264 → WebRTC"]
```

- The earlier engine submitted different Y, U and V descriptor sets to the same input index. The candidate reserves one input index for each of the four existing decoder surfaces. It uses the actual dequeue index and checks that the plane vector is the one exported for that lease. Only one picture is submitted at a time and one bitstream output slot remains. No extra pixel surfaces are allocated. More mappings may remain attached until shutdown.
- Service option `--fixed-import-seconds N` defaults to 0. With 5–90 seconds configured, it applies only to manually started direct hardware capture at 1080p30. Both ordinary MMAP and shared input are supported. When combined with a shared trial the shorter timeout applies. The engine requires `--fixed-imports`, a dedicated stop pipe, an inherited UVC descriptor and a frame limit. The console caps capture at 3,600 frames. OneKVM input, software and hybrid modes retain their original indexing.
- The console reports initial bindings, changes, reuse and cumulative mean enqueue time. Counters compare the decoder slot with the last successful HCODEC input QBUF at that index. The timer covers only the QBUF call. Actual kernel attach and map calls need separate tracing.
- Unexpected queue size or completion indices abort the run. On managed shutdown both encoder queues stop and `REQBUFS(0)` releases imports before decoder teardown. Stop, detach or restoration failures show an error. A timer cannot guarantee immediate completion of blocked kernel operations.

## Evidence

**New offline runs.** Synthetic 1920×1080 4:2:2 JPEGs with 30 Hz timestamps. Each run captured 102 images, submitted and returned 101, and left one prefetched image unsubmitted. Simulated VDEC cycled through slots 3, 1, 1, 2, 0, 3, 0, 2 to include out-of-order and repeated indices. The C backend checked all three descriptors for every submission. Python independently recomputed expected changes from the slot sequence.

| Compressed input | HCODEC indices | Initial bindings | Changes | Reuses | JPEG bytes copied by engine |
|---|---:|---:|---:|---:|---:|
| MMAP | 1 | 1 | 87 | 13 | 5,075,886 |
| MMAP | 4 | 4 | 0 | 97 | 5,075,886 |
| Shared | 1 | 1 | 87 | 13 | 0 |
| Shared | 4 | 4 | 0 | 97 | 0 |

HTTP control, descriptor passing, Rust engine and WebRTC loopback ran locally. Devices, authentication metadata and the broker were simulated with libyuv and x264 standing in for hardware codecs. Each receiver reconstructed 186,364 H.264 bytes from 183 RTP packets. SHA-256, relative RTP clock, keyframes and FFmpeg-decoded plane IDs matched across source frames 61–96. The shared four-index run reordered five early packets. The 23 scenarios also included timer expiry, insufficient import indices, wrong input and output indices, stream-off and detach failures. Successful runs ended with zero outstanding decoder leases.

**Prior N1 traces.** [Six earlier runs](hcodec-source-switch.jsonl.gz) used a different diagnostic engine. Restricting hybrid mode to pictures from VDEC, the single index incurred 414 attaches over 138 frames, compared with 24 over 136 with fixed indices. Mean enqueue time fell from 277.103 to 190.223 microseconds, a difference of **86.880 microseconds**. Across all hybrid frames the difference was 249.940 microseconds. The older timing includes pre-call preparation. Scene and sample counts varied and the hardware-only group had fixed indices only. No hardware-only speedup can be inferred for this build. The earlier [direct capture measurement](UVC-DIRECT.md) put VDEC at about 26.74 ms, above the 16.67 ms budget for 60 fps.

## Offline reproduction

Apply just the full patch to the [base service](n1-codec-source.tar.gz). If already at the shared-input console revision, use just the incremental patch. The 192 service files matched individually across both paths, with 24 files changed or added. The consolidated patch covers eleven direct service patches. Kernel modules, firmware, OneKVM and the separate hybrid luma correction are outside this bundle. Service and tests retain AGPL-3.0-only.

Follow the [build overview](ARCHITECTURE.md) and [local dependency notes](UVC-LATEST.md) for offline Cargo sources, cross tools, QEMU, libclang, libyuv, OpenSSL, the matching pair of amd64 x264 packages, Python, Pillow, NumPy, FFmpeg and Node. Start from a clean copy of this directory. The steps build and emulate without installation.

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../uvc-imports-full.patch
git -c core.autocrlf=false apply --whitespace=error-all ../uvc-imports-full.patch
tar xzf ../uvc-imports-tests.tar.gz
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
python3 -B panel/history.py ../hcodec-source-switch.jsonl.gz trial/history.json
cat trial/verified-imports.json
```

Also run `python -B test_direct_ui.py` with an optional Chrome path. Passed 31 Python tests, playback checks, desktop and mobile layouts, ARM64 ABI compilation, 29 Rust tests each on native and QEMU, a separate WebRTC loopback and 32 CLI rejection cases. Unused code and static linker warnings remain. CPU, PSS, CMA, real enqueue callbacks, browser presentation and restoration still require an authorized device test.

The [clean replay](uvc-imports-replay.json) repeated all 23 scenarios from the full patch and produced the same ARM64 binary and H.264 segments.

- `uvc-imports-full.patch` SHA-256 `48e8580a0ca2ea55010cc0d5b576a127874b3affd4d70ac83bab3ebb0763c781`
- `uvc-imports-tests.tar.gz` SHA-256 `15642ed06825f01c50e046fb769dfca8e4a2778c6f62cc7e0a24eecf9489ea95`
- `n1-codec-engine-arm64` SHA-256 `4244facc326346e188baf4ea354d364c85ca1e7eec09d1301eede2e953996daf`
