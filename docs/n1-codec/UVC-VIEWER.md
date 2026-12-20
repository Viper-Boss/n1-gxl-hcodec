# Reducing idle work in direct capture on the N1

[中文](UVC-VIEWER.zh-CN.md) · [Full service patch](uvc-viewer-full.patch) · [Incremental patch](uvc-viewer.patch) · [Tests](uvc-viewer-tests.tar.gz) · [Per-frame data](uvc-viewer.json)

**Off by default, tested offline only.** This candidate targets manually started 3390 camera sessions while waiting for playback or after a viewer disconnects. Capture stays at 1080p30. With no viewer the service normally feeds one in six frames to VDEC and HCODEC. It admits every valid frame during playback. Actual throughput depends on the pipeline. Stop transcoding to release the camera.

![Chrome mock with simulated data](uvc-viewer-1400.png)

[Mobile preview](uvc-viewer-390.png) · Both screenshots use fixed demo values. The trial hides the bandwidth reduction percentage because the encoded and captured frame counts differ.

## Control flow

```mermaid
flowchart LR
  A["UVC 1080p30"] --> B["Check clock, slot and JPEG"]
  B --> C{"Admit frame?"}
  C -->|Idle omission| D["Return UVC slot immediately"]
  C -->|Warmup, playback or sample| E["VDEC → DMA-BUF → HCODEC"]
  E --> F["Parameter sets and WebRTC"]
  F -->|Viewer state and offer wakeup| C
```

- The administrator can select `--viewer-trial-seconds N` for 5 to 90 seconds when the engine, on-demand service and direct UVC are enabled. It applies to manual hardware capture only. The shortest timer wins when combining with shared input or fixed imports. The engine requires WebRTC, an inherited camera descriptor, a stop pipe and a limit of at most 3,000 captures. The five-second encoder watchdog, session recheck and lease cleanup stay in place.
- The first 30 captures and all input until an SPS is recognized pass at full rate. During idle sampling at most five consecutive valid JPEGs are skipped. A gap of at least 200 ms in capture timestamps since the last admitted frame or reaching the capture limit forces admission. Invalid JPEGs still count as errors. Skips return MMAP slots before copying and shared slots before VDEC submission. Hardware clocks, USB cadence and pool sizes stay unchanged.
- Accepting an offer admits the next 60 valid captures at full rate. The sender observes the current peer and maintains full admission while connected. The trial also enables rate-limited keyframe requests for join and PLI feedback with a normal GOP of 30. This can change keyframe cost during playback.
- With connection state alone the local sender still reported a connected peer over 3.5 seconds after client close. The UI now sends `POST /api/disconnect` on explicit playback close or `pagehide`. After checking origin and owner session, the service closes only the matching current playback ID. This ID is excluded from status. A lost notification still relies on WebRTC state changes or session timeout. The direct session retains exclusive camera access.
- The UI reports idle omissions and the corresponding compressed input bytes. USB transfer and JPEG validation continue. The original idle path already sent no video to browsers, so omitted bytes cannot count as network savings.

## Offline comparison

The setup used synthetic 1920×1080 4:2:2 MJPEG, memfd-backed V4L2 emulation, libyuv, x264, the Rust engine and a loopback-only WebRTC peer. Control and candidate used fixed imports in both MMAP and shared-input comparisons. We compared the first 120 identical inputs from each five-second run to eliminate differences in stop timing. Each path gave the counts below.

| Metric | Off | On |
| --- | ---: | ---: |
| Frames submitted to codecs | 120 | 45 |
| Submissions after 30 startup frames | 90 | 15 |
| Submitted JPEG bytes | 5,975,750 | 2,240,515 |
| MMAP userspace copy bytes | 5,975,750 | 2,240,515 |
| Shared input userspace copy bytes | 0 | 0 |
| H.264 bytes produced by mock encoder | 404,322 | 181,298 |

The service submitted 83.3% fewer frames after warmup and 62.5% fewer including warmup. These are scheduling counts. N1 CPU, RAM, CMA, power, temperature, active streaming bandwidth and 60 fps operation remain unmeasured for this change.

The two playback runs used single-index MMAP and fixed-index shared input. Each received 165 RTP packets, starting on an IDR. Eight PLIs coalesced into a second IDR at picture six. Both received identical H.264 data for frames 67 through 98. Relative 90 kHz timestamps and all Y/U/V identifiers decoded by FFmpeg matched. Join timing varies between runs. Both sessions returned to idle sampling after explicit disconnect and released all leases on stop. Tests also covered stale IDs, wrong owner, duplicate disconnect, damaged JPEG, failed requeue and timer expiry. All 23 prior scenarios passed with the feature off.

## Reproduce offline

Apply the full patch once to the [original service archive](n1-codec-source.tar.gz). For the [fixed-index candidate](UVC-IMPORTS.md) use only the incremental patch. Both paths produced identical contents for all 192 service files. The service and tests retain AGPL-3.0-only. No kernel module, firmware, OneKVM or boot changes. Prepare local build dependencies per the [previous recipe](UVC-IMPORTS.md). Fixture generation and verification require Pillow, NumPy and FFmpeg. The source-only tests use temporary local files and loopback connections.

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../uvc-viewer-full.patch
git -c core.autocrlf=false apply --whitespace=error-all ../uvc-viewer-full.patch
tar xzf ../uvc-viewer-tests.tar.gz
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
export CARGO_TARGET_DIR="$N1_CODEC_TARGET_DIR"
mkdir -p deps/local
dpkg-deb -x ../libx264-dev_*amd64.deb deps/local
dpkg-deb -x ../libx264-165_*amd64.deb deps/local
python3 -B -m unittest discover
node test_playback.cjs
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > combined.sh
bash combined.sh
bash viewer/guards.sh
python3 -B gop/generate.py trial
bash viewer/run.sh trial
python3 -B viewer/verify.py trial
cat trial/verified-viewer.json
```

Native and QEMU ARM64 each passed 31 Rust tests with one socket test ignored by default. The dedicated harness above exercises loopback separately. Also passed 33 Linux Python tests, 41 CLI rejection checks, player checks and two Chrome layouts. Unused code and static linking warnings remain. Use separate output directories for the earlier fixed-import regression because the receiver filenames overlap.

[Clean replay](uvc-viewer-replay.json) received frames 66 through 97 in 169 RTP packets per run. All checks passed. The first 120 capture counts and ARM64 build digest matched.

[23 cases](uvc-viewer-regression.json)

- uvc-viewer-full.patch SHA-256 `e4ebb8491e02ce11725f76882bf52dc1044fa4c98119173cd4e110f3a7f464ea`
- uvc-viewer.patch SHA-256 `d0af6d05c7cff0365d1a1dcef99ed8c20e3dddea98ca80fdbf3f3da75a4729c0`
- uvc-viewer-tests.tar.gz SHA-256 `5f11be3630d3ad1a0f6368d966e37326d9a9c2a407d336559d8963d75ce17702`
- n1-codec-engine-arm64 SHA-256 `8e7076713823fddacb9645320539ef561e749bdac7a84112ad208bfc3f27ec73`
