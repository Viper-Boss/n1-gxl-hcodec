# Copy only selected JPEGs just before VDEC submission

[中文](UVC-DEFER.zh-CN.md) · [Engine patch](uvc-defer.patch) · [Offline test sources](uvc-defer-tests.tar.gz) · [Results and frame IDs](uvc-defer.json) · [Shared input](UVC-SHARED.md)

**Offline only, off by default.** This option targets direct capture with MMAP between UVC and VDEC. It reduced userspace JPEG copy volume by 36.12% in the mixed arrival simulation. It saved nothing when pictures arrived one at a time. Selection and encoded bytes matched the controls. Device frame rate, network traffic and CPU savings remain unproven.

## Why wait to copy

In the [earlier revision 2 hardware run](UVC-DIRECT.md), newer pictures replaced 361 of 960 inputs before submission at 60 Hz. The original MMAP path copied every valid picture, sometimes overwriting the same VDEC input slot repeatedly. That recording lacks individual skipped JPEG sizes, so exact historical savings are unknown.

```mermaid
flowchart LR
    A["UVC dequeues JPEG"] --> B{"Valid bounds and header"}
    B -->|No| C["Return damaged picture and keep previous"]
    B -->|Yes| D["Hold newest valid capture slot"]
    D -->|Newer valid image| E["Return old slot without copying"]
    D -->|Ready to submit| F["Copy into VDEC input slot 0"]
    F --> G["Return camera slot"]
    G --> H["VDEC decode"]
    H -->|DMA-BUF| I["HCODEC encode"]
```

Keep the camera slot index, size and timestamp until replacement or copy completion. Never read the camera mapping after requeue. A repeated held index, failed requeue or decoder rejection stops the run. Shutdown calls STREAMOFF, unmaps the camera buffers and requests REQBUFS(0) for the explicit tests. Stop and release failures propagate to the main loop. Moving a copy into the submission path may delay submission and needs separate timing.

## Controls

| Engine option | UVC slots | Copy point | Minimum queued at poll in mixed arrivals |
|---|---:|---|---:|
| Omit new flag | Request 2 | Each valid picture | 2 |
| `--uvc-mmap=defer2` | 2 | Just before submission | 1 |
| `--uvc-mmap=copy3` | 3 | Each valid picture | 3 |
| `--uvc-mmap=defer3` | 3 | Just before submission | 2 |
| `--uvc-shared` | 3 at 60 Hz | No userspace JPEG copy | 2 |

Two-slot deferral adds no picture buffer but leaves less room for USB capture and may cause sequence gaps. Three slots request an additional UVC allocation, 1 MiB in the emulator and driver-dependent on hardware. The decoder input pool and four decoded surfaces stay unchanged for MMAP. Compare policies at equal depth before varying the depth. DMA-BUF import still needs hardware acceptance. Selection is explicit with no automatic retries.

## Synthetic 1080p tests

Each case used 72 independently numbered 4:2:2 JPEGs. The first went straight to the decoder. Later simulated completions allowed one arrival, a repeating 2/1/2/1/2 arrivals, or three arrivals each. The last picture drained at the input limit. Rates describe timestamps. The scheduler does not emulate physical USB timing.

| Input | Encoded | Eager bytes | Deferred bytes | Avoided |
|---|---:|---:|---:|---:|
| 30 or 60 Hz paced | 72 | 3,579,561 | 3,579,561 | 0% |
| 60 Hz mixed | 46 | 3,579,561 | 2,286,614 | 36.12% |
| 60 Hz triples | 25 | 3,579,561 | 1,243,093 | 65.27% |
| Mixed, third picture damaged | 46 | 3,530,039 | 2,286,754 | 35.22% |
| Mixed, 0 ms lookahead and latest handoff | 72 | 3,579,561 | 3,579,561 | 0% |

- Within each scenario all five paths selected identical picture IDs and emitted byte-identical framed H.264, including timestamps. The 30 successful runs returned 2,160 camera buffers. Independent FFmpeg decoding verified Y, U, V IDs and timestamps on 1,665 pictures. The damaged group kept picture 2. The emulator overwrites MMAP data immediately on return and checks every byte submitted to the decoder.
- Eight additional runs rejected a short queue, failed start, failed requeue, failed dequeue, duplicate held index, four invalid frames, failed stop and failed release. Anonymous memory files, libyuv and x264 stood in for devices and codecs. No N1 access or changes to OneKVM or the 3390 console.
- The new options require hardware mode, an inherited nonblocking UVC descriptor, 1080p30 or 60 and `--capture-limit=1..1200`. They exclude shared input. Future authorized testing needs an idle exclusive camera, external timeout and restoration checks. Measure UVC sequence gaps, replacements, CPU, PSS, CMA, browser presentation rate and latency. Check specifically for lost USB input with two slots.

## Reproduction

Complete the [queue tests](UVC-LATEST.md) in a fresh directory to build the engine and generate the fixture. Continue in `service/` with the same environment and `N1_CODEC_TARGET_DIR`. Apply the [RTP candidate](RTP-STREAM.md) first to match the tested source. Its feature stays disabled in the default build. Service and tests retain AGPL-3.0-only.

```sh
set -eu
# In service/ after the UVC-LATEST suite, with the same environment
mkdir defer
tar xzf ../uvc-defer-tests.tar.gz -C defer
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in rtp-stream.patch uvc-defer.patch; do
    git -c core.autocrlf=false apply --check --whitespace=error-all "../$p"
    git -c core.autocrlf=false apply --whitespace=error-all "../$p"
done
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash defer/guards.sh
bash defer/regress.sh ..
bash defer/run.sh samples
python3 -B defer/verify.py samples
```

Inspect `samples/checked.json`. The `MMAP_TEST` fields give slot count, total mapped bytes, deferral flag and superseded valid bytes. Check `MMAP_RELEASE 1` and the submitted, returned and stop values in `INPUT`.
