# Sharing compressed MJPEG buffers between UVC and VDEC

[中文](UVC-SHARED.zh-CN.md) · [Candidate patch](uvc-shared-input.patch) · [Offline tests and results](uvc-shared-tests.tar.gz) · [Memory model and historical measurements](uvc-shared-budget.json)

[New candidate: timed shared input in the independent console](UVC-BRIDGE.md)

[MMAP alternative: defer copying until VDEC submission](UVC-DEFER.md)

**[One-frame lookahead for VDEC](UVC-AHEAD.md)** · Optional engine experiment with a queueing model and offline tests.

**Offline only, disabled by default.** This engine experiment removes one userspace JPEG copy. It has not run on the N1. OneKVM, kernel code and the [3390 console candidate](UVC-CONSOLE.md) are unchanged. For live evidence see the earlier [revision 2 direct capture](UVC-DIRECT.md) at 1080p30.

## Frame path

```mermaid
flowchart LR
    U["uvcvideo / MJPEG"] -->|"DMA-BUF i"| B["VDEC OUTPUT i"]
    B -->|"parser"| D["VDEC"]
    B -.->|"DQBUF i → UVC QBUF i"| U
    D -->|"YM12 / DMA-BUF"| H["HCODEC"]
    H -->|"H.264"| W["WebRTC"]
```

Revision 2 copied each valid JPEG from a camera MMAP buffer to the decoder, including frames subsequently superseded. Here VDEC allocates the compressed slots and exports them to UVC. The same index on both queues refers to one DMA-BUF. USB packet handling, header checks, queue management and network transport still use CPU time. Removing this userspace copy does not establish a zero-copy path from the USB controller to the encoder.

1. Require an inherited nonblocking uvcvideo descriptor, 1920×1080 MJPG at 30 or 60 Hz. Recheck format, cadence and size without setting camera parameters.
2. Keep the decoder MJPG format at 1 MiB. Request larger backing with `CREATE_BUFS`, then verify `G_FMT` and each exported length. Increasing the format size beyond 1 MiB would grow the N1 driver FIFO from 2 to 16 MiB. Reject format changes, incomplete queues, import errors and camera capacities above 4 MiB.
3. Check the returning UVC index, descriptor, bounds, sequence and timestamp. Inspect the baseline 4:2:2 header and JPEG end marker between DMA-BUF CPU read synchronization calls. Reserve 1,543 bytes for the parser, limiting payload to 1,047,033 bytes. Return invalid frames and abort at the engine error thresholds.
4. Return a submitted slot to UVC only after the matching VDEC `DQBUF(OUTPUT)`. While waiting for decoded pixels, a newer frame can replace a pending frame still owned by the application. HCODEC continues to consume the four decoded slots through three-plane DMA-BUFs. Shutdown attempts stream-off and detachment. Partial camera setup failures also release the requested import queue.

## Copy volume

The table recomputes the two direct local-sink runs per rate in the [revision 2 recording](uvc-direct-v2.jsonl.gz), excluding WebRTC. Nominal payload rate equals total valid input bytes divided by input frames and multiplied by the requested cadence. The trace lacks individual skipped JPEG sizes.

| Capture | Received | H.264 frames | Superseded | Original JPEG copy | Mean decode |
|---|---:|---:|---:|---:|---:|
| 1080p30 | 480 | 480 | 0 | 6.265 MiB/s | 26.818 ms |
| 1080p60 | 960 | 599 | 361 | 12.529 MiB/s | 26.741 ms |

These rates estimate removable userspace copy volume. CPU, latency, network bandwidth and delivered FPS require separate measurements. Serial VDEC still exceeds the 16.67 ms budget for 60 fps. Revision 2 delivered about 37.39 fps with 60 Hz input.

## Memory tradeoff

Let U be page-rounded camera `sizeimage` in MiB. The reference assumes two camera slots plus one decoder input, or 2U + 1. Shared storage is N × max(U, 1), with two slots at 30 Hz and three at 60 Hz to accommodate a pending frame. Only compressed backing is included. USB transfers, parser FIFO, raw frames, encoder buffers and mapping overhead are excluded.

| U | Original | Shared 30 / 60 | Extra contiguous VDEC backing 30 / 60 |
|---:|---:|---:|---:|
| 1 MiB | 3 MiB | 2 / 3 MiB | +1 / +2 MiB |
| 2 MiB | 5 MiB | 4 / 6 MiB | +3 / +5 MiB |
| 4 MiB | 9 MiB | 8 / 12 MiB | +7 / +11 MiB |

The actual camera capacity and physical CMA use remain unknown. Contiguous memory pressure may rise even if total storage falls. Start future comparisons at 30 Hz with two slots on both paths. At 60 Hz add a three-slot copy control to isolate queue depth.

## Offline reproduction

Begin in a fresh copy of this directory. Configure offline Cargo dependencies, toolchain, QEMU and library paths as described in the [build notes](ARCHITECTURE.md). Apply [direct revision 2](uvc-direct.patch) to the [service source](n1-codec-source.tar.gz) before the shared patch. The console patch is unnecessary. Service and tests retain AGPL-3.0-only. Kernel drivers remain GPL-2.0.

```sh
mkdir service offline
tar xzf uvc-shared-tests.tar.gz -C offline
python3 offline/analyze.py uvc-direct-v2.jsonl.gz > budget.json
cmp budget.json uvc-shared-budget.json
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git apply --check ../uvc-direct.patch
git apply ../uvc-direct.patch
git apply --check --whitespace=error-all ../uvc-shared-input.patch
git apply --whitespace=error-all ../uvc-shared-input.patch
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash ../offline/check.sh
```

- Passed 13 native tests, a separate WebRTC transport loopback and 13 ARM64 QEMU tests. The static ARM64 engine built successfully.
- The harness wraps ioctl and poll only for a test executable in a temporary source copy. Anonymous files and 24-byte marker samples exercise buffer handoff without decoding images. Native and ARM64 each ran 12 scenarios at each rate. With one corrupt end marker in 120 buffers, all 119 submissions returned. With an additional superseded frame all 118 submissions returned. Engine copy counters stayed at zero in both cases.
- The ten failures per rate cover format drift, partial decoder allocation, rejected imports, partial camera allocation, partial enqueue failure, failed stream start, wrong descriptor, excessive payload, wrong completion index and read synchronization failure. Six CLI guards also passed. This cannot validate actual cache coherence, hardware timing, image quality or device restoration.

## Future device acceptance

Use an authorized idle lab device with the existing exclusive lock, verified modules, external timeout and restoration checks. The opt-in arguments are `--mode=hardware --uvc=fd:N --capture-limit=240 --uvc-shared`, where N is inherited and the allowed limit is 1 to 3600 frames. A frame limit cannot enforce a wall clock timeout. Omit the shared flag to keep direct MMAP copying.

Record `SHARED slots sizeimage mapped_bytes` and `INPUT shared copied_bytes submitted_bytes submitted_frames returned_frames streamoff_ok`. Require zero copied bytes, equal submissions and returns, successful stream-off and `DETACH 1`. Compare UVC sequence gaps, drops, PSS, CmaFree, CPU, encoded bitrate and browser presentation FPS. Stop on import or cleanup failure, restore the original drivers and verify 1080p30. Upstream interfaces explain the design. Target kernel support remains unverified.

[Linux v6.18 UVC](https://github.com/torvalds/linux/blob/v6.18/drivers/media/usb/uvc/uvc_queue.c#L222-L241) · [vb2-vmalloc](https://github.com/torvalds/linux/blob/v6.18/drivers/media/common/videobuf2/videobuf2-vmalloc.c#L346-L410) · [vb2-dma-contig](https://github.com/torvalds/linux/blob/v6.18/drivers/media/common/videobuf2/videobuf2-dma-contig.c#L403-L485) · [N1 VDEC](n1-gxl-mjpeg-decoder-experimental.patch)
