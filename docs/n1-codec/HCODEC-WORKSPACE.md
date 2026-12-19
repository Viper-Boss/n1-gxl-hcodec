# Compact HCODEC workspace for direct capture on N1

[中文](HCODEC-WORKSPACE.zh-CN.md) · [Driver patch](n1-hcodec-compact-workspace.patch) · [Offline results and hashes](workspace-tests/results.json) · [Test runner](workspace-tests/verify-workspace.py)

**Off by default. No N1 load test.** Each eligible encoder session requests 17 MiB of contiguous DMA workspace instead of 20 MiB. That is a 15% smaller request, from 5,120 to 4,352 pages on a 4 KiB system. These figures describe the driver and mocked allocator. Actual CMA use, free RAM, CPU, temperature, bitrate, latency, reliability and frame rate remain unmeasured for this layout. This patch is independent of the [3390 service candidate](UVC-IMPORTS.md) and leaves OneKVM, boot settings, firmware and DTB untouched.

## Memory layout

```mermaid
flowchart LR
  U["USB capture"] -->|MJPEG| V["VDEC"]
  V -->|Y / U / V DMA-BUF| E["HCODEC"]
  W["Private workspace<br/>20 → 17 MiB"] --- E
  E -->|Internal 1 MiB bitstream area| C["V4L2 CAPTURE queue"]
  C --> R["WebRTC"]
```

The YUV420M path provides all three input DMA addresses directly and requests no scaling. The candidate removes the 3 MiB scaler scratch area and moves the following two regions down together. It retains all four VDEC output slots, DMA-BUF indices, pixel formats, reference buffers and the bitstream copy. Byte ranges are relative to the workspace base and exclude the end address.

| Area | Original | Compact |
| --- | --- | --- |
| DCT | `0x0000000–0x0800000` | Unchanged |
| Two references | `0x0800000–0x0b00000`, `0x0b00000–0x0e00000` | Unchanged |
| Assist | `0x0e10000–0x0ed0000` | Unchanged |
| Internal bitstream | `0x0f00000–0x1000000` | Unchanged |
| Scaler | `0x1000000–0x1300000` | Removed, scaling returns `-EINVAL` |
| Macroblock dump | `0x1300000–0x13a0000` | `0x1000000–0x10a0000` |
| Rate control | `0x13b0000–0x13b2000` | `0x10b0000–0x10b2000` |
| Allocation end | `0x1400000` | `0x1100000` |

At 1920×1080 the reference canvas uses 1,088 rows. Each reference consumes 3,133,440 bytes, leaving 12,288 bytes in its 3 MiB region. At 80 bytes per macroblock, 8,160 macroblocks require 652,800 bytes. Page rounding consumes the full 655,360-byte dump region. The driver supplies the new addresses through `INFO_DUMP_START_ADDR`, `H264_ENC_CBR_TABLE_ADDR` and `H264_ENC_CBR_MB_SIZE_ADDR`. Offline testing cannot rule out fixed offsets or extra writes inside the firmware.

The read-only module parameter `compact_v4l2_cma` (mode `0444`) defaults to false. Selection requires explicit opt-in, device-tree compatibility with `amlogic,meson-gxl`, a three-plane V4L2 input, dynamic CMA and GE2D disabled. This applies to every eligible client regardless of producer. Character-device sessions, other formats and reserved memory retain the old layout. The existing admission check still budgets 20 MiB per instance. Allocation failure returns an error without retrying the larger layout.

The earlier [CAPTURE vmalloc experiment](ARCHITECTURE.md) changes where a separate output queue allocates its memory. Both patches apply together. A 4 MiB reduction in physical RAM has not been established.

## Evidence and limitations

- The archived compact-only module passed MODPOST with 6.18.65-ophub headers, Module.symvers and Arm GNU 15.3.Rel2. The archive review checked AArch64 ELF, `vermagic`, `DMA_BUF` and all seven build inputs against patch replay after LF normalization. There were 13 missing-prototype warnings. BTF was skipped because vmlinux was unavailable. Matching headers were absent from local WSL. No fresh kernel build or binary publication.
- The runner extracts actual layout, instance creation, submission guards, allocation tracking and release code from patched sources. It stubs kernel queues, mapping, DMA and hardware. Each run covers all 476,577 even width/height combinations from 64×64 to 1920×1088 under both layouts, totaling 953,154 configurations. It also checks 32 selection combinations, busy state, allocation failure, oversize input and scaling rejection. Reserved memory is checked for selection only.
- Native ASan/UBSan and QEMU AArch64 passed. The same workspace checks passed with the vmalloc patch present. Both orders produced identical sources. The harness does not execute vmalloc, interrupts, register accesses or firmware. No combined module build. All six injected faults triggered assertions covering format selection, region overlap, short dump area, scaling guard, free size and page count.

## Offline reproduction

Run from the repository root on Linux with Python 3, Git, GCC, an AArch64 cross-compiler with static libc and qemu-aarch64. These commands use a temporary directory without installing or loading a module.

```sh
set -eu
tmp=$(mktemp -d)
git archive HEAD venc-h264 docs/n1-codec/n1-gxl-h264-planar-input-experimental.patch \
  docs/n1-codec/n1-hcodec-compact-workspace.patch docs/n1-codec/workspace-tests \
  docs/n1-codec/n1-hcodec-capture-vmalloc-experimental.patch > "$tmp/source.tar"
cd "$tmp"
tar xf source.tar
d=docs/n1-codec
git apply "$d/n1-gxl-h264-planar-input-experimental.patch"
git apply "$d/n1-hcodec-compact-workspace.patch"
python3 "$d/workspace-tests/verify-workspace.py" venc-h264 --sanitize
python3 "$d/workspace-tests/verify-workspace.py" venc-h264 --arm64
python3 "$d/workspace-tests/test-workspace-faults.py" venc-h264
python3 "$d/workspace-tests/test_workspace_trace.py"
```

For a separate run, add the [CAPTURE patch](n1-hcodec-capture-vmalloc-experimental.patch) before the checks. Given a matching ARM64 kernel build tree and toolchain, build in the patched temporary directory with `make -C "$KDIR" ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" M="$PWD/venc-h264" modules`. Check generated headers, configuration, symbols, architecture, compiler, MODPOST and module metadata. WSL host headers are unsuitable.

## Hardware acceptance still required

Verify device-tree compatibility, 4 KiB pages, configuration and original modules first. Keep CAPTURE allocation, input, frame rate, bitrate and GOP constant. With separate authorization, compare off/on/off on identical synthetic 1080p I420 input. For each run check actual allocation and complete release, decodability, frame count, image quality, latency distribution, errors, temperature and restoration. Stop and restore the original module on any timeout, suspected overwrite, allocation mismatch or driver warning. Only then evaluate live capture and WebRTC separately.

The [read-only parser](workspace-tests/workspace_trace.py) expects a dedicated ftrace snapshot with the entries header and only `cma_alloc_finish` and `cma_release` records. Run `python3 workspace_trace.py snapshot.txt --mib 17 --pool linux,cma --count 1`. It checks losses, failures, size, starting page and pairing and reports only sizes and counts. Concurrent same-size allocations can confound attribution. Isolate the workload and corroborate with driver events. Keep raw addresses and images private.
