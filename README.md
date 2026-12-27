# meson-gxl-codecs

[VB2 completion and software decoder readiness](docs/n1-codec/HCODEC-HANDBACK.md)

[QBUF timing and event deferral](docs/n1-codec/HCODEC-EVENT.md)

[P1 protection, adaptive deferral and OUTPUT dequeue timing](docs/n1-codec/HCODEC-PHASE.md)

[Software decode scheduling, task contention and encoder latency](docs/n1-codec/HCODEC-YIELD.md)

[CPU contention, IRQ time and adaptive refresh under pressure](docs/n1-codec/HCODEC-PRESSURE.md)

[All-P traces, completion wakeups, epoll and scheduler slices](docs/n1-codec/HCODEC-NOTIFY.md)

[CMA lifetime and P-frame deadlines under dual priority](docs/n1-codec/HCODEC-CMA.md)

[From IRQ to encoder wakeup, N1 workqueue and CPU affinity tests](docs/n1-codec/HCODEC-WAKE.md)

[P1 tail latency, keyframe pacing and Chrome presentation](docs/n1-codec/HCODEC-PACE.md)

[IDR budget forecasting and the P1 QP transition](docs/n1-codec/HCODEC-LOOK.md)

[Macroblock control, static recoding and text quality](docs/n1-codec/HCODEC-MB.md)

[H.264 overshoot, playback latency and CMA](docs/n1-codec/HCODEC-RATE.md)

[Bright top edge and QP 50 guard](docs/n1-codec/HCODEC-EDGE16.md) · ME 320 throughout, with frame-by-frame reconstruction checks.

[Five ordinary P thresholds and the bright top edge](docs/n1-codec/HCODEC-ORDINARY-SWEEP.md) · P1 fixed at 320, continuous P1 through P60 quality and Chrome playback.

[ME 320 on ordinary P pictures](docs/n1-codec/HCODEC-ALLP320.md) · Timing, text sharpness and Chrome presentation on identical replay input.

[ME 320 under load](docs/n1-codec/HCODEC-TAIL320.md) · Dequeue, worker and RTP timing with separate P1 and ordinary P results.

[P1 threshold and scheduling tests](docs/n1-codec/HCODEC-ME-SCHED.md) · ME 160–320, affinity and nice with vmalloc and an eight-frame RTP queue.

[ME 160 copy and RTP stall study](docs/n1-codec/HCODEC-EGRESS.md) · With vmalloc CAPTURE, mean P1 user copy fell from 2.90 to 0.25 ms.

[P1 motion estimation sweep](docs/n1-codec/HCODEC-ME-SWEEP.md) · At 160, camera P1 averaged 15.48 ms from command to IRQ and 18.28 ms per call, still over the 60 fps budget.

[HCODEC macroblock progress and ME tests](docs/n1-codec/HCODEC-INSIDE.md) · P1 command to IRQ fell by 7.07 ms in the sampled pair and remained above the 60 fps budget.

[Five forced IDR QPs and a P1 transition](docs/n1-codec/HCODEC-QP-SWEEP.md) · QP 40 was the lowest passing setting on the fixed fixture. Includes QP replay and browser quality.

[Adaptive IDR protection and one retry](docs/n1-codec/HCODEC-ADAPTIVE-IDR.md) · All ten camera stalls recovered. Ordinary scenes kept QP 32. P1 still exceeded budget. Opt-in only.

[Forced IDR timeouts and optional guard](docs/n1-codec/HCODEC-EIO.md) · Two live failures stalled at state 5. QP 44 passed the reproducer with quality and playback trade-offs. Off by default.

[P1 motion estimation, macroblock and Skip trials](docs/n1-codec/HCODEC-ME.md) · Combined mean 22.36 → 19.63 ms, still over 16.67 ms. Experimental switches default off.

[Forced IDR cap 34 → 32](docs/n1-codec/HCODEC-FORCE32.md) · P1 peaked at 26.53 ms and missed all 33 deadlines. IDR luma PSNR gained 1.68 dB with zero CMA allocation failures.

[Forced IDR cap trial](docs/n1-codec/HCODEC-FORCED.md) · P1 took 30.7% less time on average but missed all 33 deadlines. IDRs improved and overall latency increased.

[IDR quality and on-demand refresh](docs/n1-codec/HCODEC-IDR.md) · The standalone engine presented 59.61 fps at 28.7% lower receive bitrate. P1 still exceeded budget. Opt-in only.

[First P frame QP experiment](docs/n1-codec/HCODEC-P1.md) · Keep disabled. P1 output shrank 65.7%, P2 missed all 62 deadlines and median browser latency rose 26.80 ms.

[1080p60 live capture and WebRTC](docs/n1-codec/VDEC-PSCALE-LIVE.md) · Mode 3 with raw CPU output presented 59.43 fps and gained 10.09 dB in sampled luma PSNR. Receive bitrate and latency rose. Every first P after a periodic IDR exceeded budget.

[中文说明](README.zh-CN.md) · [Leia em português](README.pt-BR.md) · [Independent N1 video service](docs/n1-codec/ARCHITECTURE.md)

斐讯 N1（S905D/GXL）已在 Linux `6.18.65-ophub` 上完成 H.264 硬编码短测，并通过 One-KVM `0.2.9` 的硬件编码检测。中文说明包含构建、固件准备、临时加载和实机验证结果。

## Phicomm N1 video pipeline

Stock OneKVM 0.2.9 supplies MJPEG to the independent service. GXL VDEC decodes the JPEGs and passes I420 buffers through DMA-BUF to HCODEC. The service sends H.264 over WebRTC.

**[Direct camera switch and UI preview](docs/n1-codec/UVC-CONSOLE.md)** · Off by default, for 1080p30 hardware mode. The `ea3fae1` bundle passed idle checks on one N1. Live streaming on that build remains unverified.

[Hybrid sharpness experiment and encoder wait analysis](docs/n1-codec/VDEC-PSCALE-SHARP.md) · [PSCALE desktop test · +8.21 dB Y PSNR and 12.09% less encode time with alternating uncorrected inputs](docs/n1-codec/VDEC-PSCALE-ABA.md) · Off by default.

[Direct capture bundle, HCODEC import reuse and test results](docs/n1-codec/UVC-IMPORTS.md)

[Idle sampling for direct capture · off by default](docs/n1-codec/UVC-VIEWER.md)

[HCODEC workspace candidate and offline tests (20 → 17 MiB, off by default)](docs/n1-codec/HCODEC-WORKSPACE.md)

| Test | Result |
| --- | --- |
| Direct 1080p30 hardware candidate | [UVC to VDEC and HCODEC](docs/n1-codec/UVC-DIRECT.md). Process CPU time fell **45.8%** and PSS fell 0.98 MiB versus a local pipe. Chrome presented **29.99 fps** in a separate segment. Hardware delivered 37.39 fps locally at 60 Hz input. |
| 1080p30 hardware decode and encode | Over 105 seconds of sampled delivery, the N1 averaged 29.94 fps encoded and 29.82 fps sent. |
| 1080p30 hardware versus software JPEG decode | The combined OneKVM and independent-service CPU time fell by 55.3%. Video payload averaged 56.51 Mbps for MJPEG input and 3.52 Mbps for H.264 output. |
| 1080p60 MJPEG input | Earlier OneKVM MJPEG hybrid runs averaged 40.39 and 39.64 fps of H.264 output. |
| Direct 1080p60 capture, edge4 candidate | [30-minute WebRTC test and chart](docs/n1-codec/ADAPTIVE-60.md). Chrome presented **57.22 fps** overall and 59.81 fps in the last 20 minutes. Encoding fell below 45 fps for about 230 seconds. Sustained 60 fps remains unverified. |
| Memory | The experimental hybrid buffer pool requests 2.99 MiB less memory at 1080p. A reduction in total physical memory still needs a device measurement. |

[Architecture, console screenshot and measurements](docs/n1-codec/ARCHITECTURE.md) · [中文原理、界面与实测](docs/n1-codec/ARCHITECTURE.zh-CN.md)

![Independent N1 hardware video pipeline](docs/n1-codec/pipeline.svg)

[Phicomm N1 build and test results](N1.md) cover S905D/GXL on
Linux 6.18.65-ophub and One-KVM 0.2.9.

Hardware H.264 encoder for Amlogic **S905W (GXL)** on mainline Linux, as a
V4L2 mem2mem device (`h264_v4l2m2m` in ffmpeg). Ported from
[ray38080289/meson-sm1-codecs](https://github.com/ray38080289/meson-sm1-codecs)
(SM1: S905X3/S905D3) to GXL.

Tested on an Aquario STV-2000 TV box (S905W, P281 board), Armbian 26.11
(Debian 13), kernel 6.12.114-ophub. The S905W has an H.264 encoder in
silicon; mainline has no driver for it. This port makes it work.

## What it is

- `venc-h264/` — the vendor HCodec driver (`encoder.c`, 5,444 lines)
  adapted to mainline: a platform glue layer (`compat.c`), a V4L2 mem2mem
  wrapper (`venc_v4l2.c`, `/dev/videoN`), and two test CLIs (`venc.c`,
  `venc-stage.c`) that drive the char device (`/dev/amvenc_avc`) directly.
- `firmware/get-firmware.py` — downloads the GXL encoder ucode
  (`gxl_h264_enc.bin`, 24,576 bytes, md5 `548df08288d7cf48d4bb1255bca45ca7`)
  from CoreELEC's `media_modules-aml` at a pinned commit and installs it
  under `/lib/firmware/meson/venc/`. Nothing is redistributed: the ucode
  is a closed Amlogic blob; only the driver (GPL) is in this repo.
- `scripts/build.sh`, `scripts/install.sh` — build the module and install
  it to load at boot.
- `scripts/live-pipe.sh`, `scripts/live-watchdog.sh` — the HLS live
  pipeline (HW decode → overlay → HW encode) and its restart watchdog;
  see TESTING.md.

GXL has an H.264 encoder only — there is no HEVC encoder on this chip
(the WAVE420L is G12A/SM1 hardware), so there is no `venc-hevc` here.

## Quick start (on the box)

```sh
git clone https://github.com/devkeviny/meson-gxl-codecs.git
cd meson-gxl-codecs
sudo apt install build-essential linux-headers-$(uname -r)
sh scripts/build.sh          # module + venc + venc-stage
sudo sh scripts/install.sh   # firmware + module + boot + udev
sudo modprobe amvenc_avc
ffmpeg -hide_banner -encoders 2>/dev/null | grep h264_v4l2m2m
ffmpeg -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 5 \
    -c:v h264_v4l2m2m -pix_fmt nv12 out.mp4
```

## Measured performance (S905W, ffmpeg 7.1.5)

| Path | 720p30 | 1080p30 |
|---|---|---|
| V4L2 encode, light source | 61 fps (2.0x) | 50 fps (1.6x) |
| SW decode + V4L2 encode | — | 28 fps (0.93x, decode-bound) |
| libx264 ultrafast (software, for comparison) | 34 fps (1.14x) | 9.5 fps (0.32x) |
| V4L2 decode alone (meson-vdec) | ~100 fps | 121 fps (4.0x) |

1080p30 live encoding works from a camera (raw/MJPEG) feed. See
[TESTING.md](TESTING.md) for the full results and method.

## GXL adaptations (vs the SM1 tree)

1. `compat.h`: `get_cpu_type()` / `get_cpu_major_id()` return
   `MESON_CPU_MAJOR_ID_GXL` (drives every CPU-type branch in `encoder.c`).
2. `compat.c`: the VDEC node lookup tries `amlogic,gxl-vdec`, then
   `amlogic,gx-vdec`, then `amlogic,sm1-vdec`. The mailbox IRQ is SPI 45
   on GXL too (vendor P281 device tree).
3. `encoder.c` `select_ucode()`: restored the vendor CPU-based selection
   (the SM1 tree hardcodes the G12A ucode); on GXL it picks `gxl_h264_enc`.
4. `encoder.c` `hcodec_clk_prepare()`: tolerates a missing
   `cts_hcodec_aclk` on pre-SC2 chips. Mainline has no such clock; the
   HCodec core clock is programmed by the driver itself via
   `HHI_VDEC_CLK_CNTL` (level 6 = fclk_div3, 666 MHz) plus the
   `DOS_GCLK_EN0` gate bits [26:12].
5. `encoder.c` `avc_k_frame()`: re-asserts the HCodec clock gates
   (`DOS_GCLK_EN0` bits [26:12]) before every frame. The in-kernel
   meson-vdec's `vdec_1_start` does a full write of `DOS_GCLK_EN0 =
   0x3ff`, which clears those gates; without the re-assert, a running
   decoder can hang the encoder mid-stream.
6. `venc_v4l2.c`: kernel 6.12 shims for the V4L2 API the SM1 tree expects
   from 6.18 (`file_to_v4l2_fh`, one-arg `v4l2_fh_add`/`v4l2_fh_del`,
   3-arg `v4l2_m2m_buf_copy_metadata`), guarded by `LINUX_VERSION_CODE`.
7. `compat.c`: `MODULE_IMPORT_NS(DMA_BUF)` unquoted (6.12 stringifies the
   argument; the quoted form breaks modpost).

## Known issues

- **HW decode + HW encode in one ffmpeg process hangs or wedges.**
  Decoder alone and encoder alone both work, but `ffmpeg -c:v
  h264_v4l2m2m -i in.mp4 -c:v h264_v4l2m2m out.mp4` stalls before the
  first frame, or the encoder times out (`frame N: -5`) a dozen frames
  in. A wedged decoder only recovers with a reboot. **Proven
  workaround: put a CPU copy between the decoder and the encoder** —
  either two ffmpeg processes joined by a rawvideo pipe, or a
  `format=yuv420p` filter in a single process. The live pipeline
  (HLS -> HW decode -> overlay -> pipe -> HW encode, 1080p) works:
  448/450 frames, 22 fps on the hardest test content. See
  [TESTING.md](TESTING.md) for the full diagnosis.
- **The box rebooted 4x in one day of encoder testing** (12 Nov 2026),
  cause unproven (no logs survived; consistent with the hardware
  watchdog firing after a kernel hang). `systemd-journald` is now
  persistent so the next one leaves logs. Do not trust this driver for
  an unattended multi-hour live stream until a soak test passes.
- After a reboot the encoder registers as `/dev/video0`
  (`meson-venc-h264`) and the decoder as `/dev/video1`
  (`meson-video-decoder`). ffmpeg finds each by capability, so this only
  matters to scripts that hardcode device numbers — match on
  `/sys/class/video4linux/*/name` instead.

## Credits

- [ray38080289/meson-sm1-codecs](https://github.com/ray38080289/meson-sm1-codecs)
  — the SM1 port this is derived from (driver, V4L2 wrapper, firmware
  tooling, and the `DOS_GCLK_EN0` pitfall note).
- CoreELEC `media_modules-aml` — the public firmware pack the GXL ucode
  comes from.
- Amlogic — the vendor HCodec driver this is based on (GPL).

## License

GPL-2.0 (see `LICENSE`). The firmware blob is Amlogic ucode, fetched from
upstream at build time; see `firmware/get-firmware.py`.
