# Requesting H.264 keyframes on demand

[中文](UVC-REFRESH.zh-CN.md) · [Candidate patch](uvc-refresh.patch) · [Test sources](uvc-refresh-tests.tar.gz) · [Evidence and checksums](uvc-refresh.json) · [Streaming RTP fragments](RTP-STREAM.md)

**Standalone engine experiment, off by default.** A new feedback path connects the WebRTC receiver to the encoder worker. With 240 synthetic pictures, doubling the periodic keyframe interval reduced x264 H.264 bytes by 35.17% at 30 Hz and 15.84% at 60 Hz. These are software simulations. No N1 access, OneKVM, 3390, kernel or firmware changes.

## Hardware baseline and limits

Recounting the two direct local-sink runs per rate from the [revision 2 archive](uvc-direct-v2.jsonl.gz) gives 16 keyframes in 480 outputs at 30 Hz, accounting for 907,496 / 4,552,597 bytes (19.93%). At 60 Hz, 10 keyframes in 599 outputs accounted for 429,474 / 3,489,798 bytes (12.31%). The simulated savings exceed the entire historical keyframe share. Do not extrapolate them to hardware. Each displaced IDR still needs a P frame and the [planar driver](n1-gxl-h264-planar-input-experimental.patch) changes its frame budget with GOP length.

## Feedback path

```mermaid
sequenceDiagram
    participant R as WebRTC receiver
    participant T as Sender
    participant E as Encoder worker
    participant H as HCODEC
    R->>T: Join midstream or send RTCP PLI
    T->>T: Check viewer and media SSRC, coalesce
    T->>E: Check before next input
    E->>H: V4L2 force keyframe
    H-->>E: Keyframe flag and H.264
    E-->>T: New picture
    T-->>R: SPS / PPS and IDR fragments
```

- Omitting the new option keeps existing behavior. Set `--uvc-gop-sec=1` to enable requests or `--uvc-gop-sec=2` to also extend the interval. The driver counts encoded frames, using nominal fps times seconds. At 37 delivered fps, 120 pictures take about 3.24 seconds. Tests require hardware mode, an inherited nonblocking UVC descriptor, 1920×1080 at 30 or 60 Hz and `--capture-limit=1..1200`. Receiver feedback requires the engine WebRTC socket.
- Joining without a keyframe, sender queue overflow, packetization or write failure can request refresh. A Picture Loss Indication (PLI) is accepted only for the active viewer and matching media SSRC. A single pending flag coalesces requests. The first optional request is immediate, the second waits at least 120 ms from the first, and subsequent ones wait at least 500 ms from the previous request served. Startup and hardware error recovery remain independent.
- If a successful dequeue lacks the requested keyframe flag, the candidate stops. The final `GOP` line lists interval in frames, requests reaching the encoder before its coalescing step and optional forces issued. These counts can differ from the PLI packet count.

## Bandwidth and luma

Each rate replayed the same 240 synthetic 1080p 4:2:2 JPEGs with the option omitted, at one second and at two seconds. The six runs used mock UVC, shared input, libyuv, shared decoded planes, x264 and independent FFmpeg decoding. All 1,440 timestamps and Y/U/V picture IDs matched. The omitted and one-second controls produced byte-identical framed outputs.

| Nominal rate | GOP length | IDRs | H.264 bytes | Reduction | Luma PSNR |
|---|---|---|---|---:|---|
| 30 Hz | 30 → 60 frames | 8 → 4 | 818,066 → 530,385 | 35.17% | 52.445 → 52.423 dB |
| 60 Hz | 60 → 120 frames | 4 → 2 | 544,760 → 458,478 | 15.84% | 52.229 → 52.257 dB |

The software backend uses x264 CRF 18 and ignores the hardware 3 Mbps target. Bytes exclude transport overhead. PSNR compares full-frame JPEG luma from Pillow with H.264 luma from FFmpeg. The numbered patterns and moving block cover one fixture. Frequent joins, loss or scene changes can offset longer GOP savings.

## Recovery timing

Five pairs alternated order on localhost with a 120-frame GOP. The mock decoder added 27 ms per picture. The 60 Hz setting describes timestamps. A receiver joined after startup and sent eight PLIs immediately after receiving its fourth picture. Every run issued three forces for startup, join and recovery. Timing runs from the first PLI to the next complete IDR, excluding browser presentation. Only the minimum interval for the second optional force varied.

| Minimum interval | Median | Range |
|---|---:|---:|
| 500 ms control | 429.320 ms | 428.192–429.481 ms |
| 120 ms candidate | 60.858 ms | 60.614–61.129 ms |

Two preliminary strict arrival-order trials failed near the first picture. A diagnostic observed relative sequence order 3, 0, 1, 2, 4. Adding delays between sender bursts did not prevent the issue and was removed. Only the test peer gained a 16-packet reorder window with a 250 ms deadline per wait after startup. Duplicates, missing packets, window overruns and unfinished buffers fail the test. In the five pairs, 2 of 1,429 packets arrived early with at most one pending at once. All 360 pictures passed independent decoding, sequence and timestamp checks. The test explicitly requests recovery without injecting network loss.

## Offline reproduction

Complete the [deferred-copy candidate build](UVC-DEFER.md) and retain the service directory, toolchain, `checks/`, `deps/` and `N1_CODEC_TARGET_DIR`. Rust/C builds and loopback ran on WSL, with Windows Python for fixture generation and verification. Linux Python with the same dependencies is also suitable. Use a fresh output directory. Service and tests retain AGPL-3.0-only.

```sh
set -eu
# In service/ after the UVC-DEFER build, with checks/ and deps/ present
mkdir gop
tar xzf ../uvc-refresh-tests.tar.gz -C gop
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../uvc-refresh.patch
git -c core.autocrlf=false apply --whitespace=error-all ../uvc-refresh.patch
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > combined.sh
N1_CODEC_TEST_WEBRTC=1 bash combined.sh
bash gop/guards.sh
python3 -B gop/generate.py trial
bash gop/run.sh trial
bash gop/compare.sh trial
python3 -B gop/verify.py trial ../uvc-direct-v2.jsonl.gz
```

Inspect `trial/verified.json`. The two builds passed 22 (standard) or 26 (streaming) tests each on native and ARM64 QEMU, plus a separate WebRTC loopback and 11 CLI rejection checks. Future hardware acceptance should compare all three settings with the same scene, capture and bitrate. Record actual keyframe spacing, join delay, loss recovery, quality, bandwidth and presentation rate.
