# Streaming H.264 fragments to WebRTC on demand

[中文](RTP-STREAM.zh-CN.md) · [Candidate patch](rtp-stream.patch) · [Test sources](rtp-stream-tests.tar.gz) · [Trial data](rtp-stream.json) · [Upstream queue comparison](UVC-LATEST.md)

[On-demand keyframes and WebRTC loss feedback](UVC-REFRESH.md)

**Offline candidate, disabled at build time by default.** Across two synthetic 1080p streams on WSL, packetization took about 1.1 to 1.6 microseconds less per picture. The largest reduction in temporary heap use came from fragmenting large keyframes on demand. RTP packets were identical, so this change saved no bandwidth. Capture, VDEC, HCODEC, OneKVM and the 3390 console are unchanged.

## Where it works

```mermaid
flowchart LR
  A["HCODEC output"] --> B["Copy compressed bytes and return driver buffer"]
  B --> C{"Recognized large single slice"}
  C -->|Non-IDR| D["Produce one FU-A fragment on demand"]
  C -->|Keyframe| E["Library handles SPS / PPS / SEI"]
  E --> D
  C -->|Other layout| F["Library packetizer"]
  D --> G["WebRTC writer"]
  F --> G
```

The original path builds all payloads and then all packets before the first write. The candidate generates each FU-A fragment as the sender requests it. Each carries up to 1,148 data bytes and two header bytes. Copies still occur for the compressed frame and each fragment. Network writes never extend the lifetime of the driver buffer.

- A single non-IDR slice can use this path. Keyframes must contain SPS, PPS, optional SEI and one IDR in that order. The library processes the prefix through the IDR header to preserve parameter aggregation and supplemental data. The sender replaces the header-only last packet with the actual fragments, starting at its sequence number.
- Small slices still share data through the library. Multiple slices, separate parameter sets and unknown layouts use the existing packetizer. After uncertain state the sender waits for a recognized complete keyframe before resuming lazy fragmentation. Large SEI prefixes can require additional storage. The observed 1,150-byte peak applies to these fixtures only.
- The 90 kHz clock, sequence wrap, marker bit and keyframe wait after failed writes are preserved. Reserving the whole sequence range avoids reuse on an abandoned batch. The existing `rtp_payload_us` includes fragment generation and excludes time waiting on the network.

## Dry-run measurements

Each input contains 72 pictures. Values show original → candidate. Rates describe capture timestamps. Compare within each row because the encoded fixtures differ.

| Input | Lazy frames | Median time per run | Allocations and reallocations | Total requested bytes | Peak temporary bytes |
|---|---:|---:|---:|---:|---:|
| 1080p30 | 41/72 | 152.33 → 38.85 µs | 414 → 324 | 312,512 → 267,616 | 80,603 → 1,150 |
| 1080p60 | 68/72 | 104.73 → 26.72 µs | 386 → 246 | 260,952 → 219,064 | 57,518 → 1,150 |

The WSL x86-64 release build alternated order for 12 paired trials after warm-up, with 80 repeats per trial. Timings include iteration, fragmentation, timer overhead and release. They exclude network writes. A separate allocator pass tracked requested sizes with inputs already resident. The numbers exclude retained transport packets, retransmission queues, system memory, CMA and browser costs. A roughly 74.5% reduction in this microbenchmark saves microseconds per picture. N1 CPU usage and sustained 60 fps remain unverified.

## Receiver validation

The harness compared every RTP header and payload before transmission. A separate loopback-only WebRTC test warmed up on a keyframe and waited for each marker before sending the next picture. Both rates had zero sequence gaps, timestamp errors or sender queue drops. All 156 NAL units matched after normalizing Annex B prefixes. Independent FFmpeg decoding verified Y, U and V picture IDs.

| Input | RTP packets | FU-A | STAP-A | RTP payload bytes | Matching NAL units |
|---|---:|---:|---:|---:|---:|
| 1080p30 | 288 | 253 | 3 | 280,338 | 79 |
| 1080p60 | 239 | 232 | 2 | 220,727 | 77 |

## Reproduction

Follow the [complete queue test procedure](UVC-LATEST.md) in a clean directory. After generating the stress runs, retain that environment and `N1_CODEC_TARGET_DIR`. Continue inside `service/`. The allocation counter is injected only in a temporary test copy. Service and test code retain AGPL-3.0-only.

```sh
set -eu
# Inside service/ after the UVC-LATEST stress matrix
mkdir pixel sender thirty
tar xzf ../uvc-pixel-order-tests.tar.gz -C pixel
tar xzf ../rtp-stream-tests.tar.gz -C sender
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../rtp-stream.patch
git -c core.autocrlf=false apply --whitespace=error-all ../rtp-stream.patch
# Save the stock output separately if needed
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > build-stream.sh
N1_CODEC_TEST_WEBRTC=1 bash build-stream.sh
cp samples/paced-shared-off-base.bin samples/shared-25.bin
cp samples/30-paced-shared-base.bin thirty/shared-25.bin
bash sender/run.sh samples
bash sender/run.sh thirty
python3 -B sender/verify.py
```

Results go to `verified.json`. Use the original `build-engine.sh` to return to the default build. No hardware was contacted or updated. A future hardware comparison should toggle only this feature under identical inputs and bitrate, checking encoder slice layout, sender CPU, RSS, browser presentation rate and end-to-end latency.
