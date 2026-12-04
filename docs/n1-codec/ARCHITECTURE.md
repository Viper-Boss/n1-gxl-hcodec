# Independent N1 video service architecture

[中文](ARCHITECTURE.zh-CN.md) · [Independent service source bundle](n1-codec-source.tar.gz)

Stock OneKVM owns USB capture, KVM controls, and authentication. A separate service on the N1 takes the compressed MJPEG already available over loopback, transcodes it with the GXL hardware, and sends H.264 to a viewer over WebRTC. The control panel and transcoder have their own deployment lifecycle.

![Independent N1 video pipeline and module responsibilities](pipeline.svg)

![Monitoring view on the Phicomm N1](console-n1.jpg)

The screenshot shows the monitor on the physical N1. CPU and memory come from the host. Transcoding metrics populate while the engine is running.

## From HDMI to the browser

| Stage | Components | Data and responsibility |
| --- | --- | --- |
| HDMI capture | Mac mini or another HDMI source, USB UVC capture card | The card produces MJPEG. Linux `uvcvideo` provides the host video device. The tested `345f:2109` card enumerated over 480 Mb/s USB 2.0. |
| Capture and access control | Stock OneKVM v0.2.9, `mjpeg_source.py` | OneKVM owns UVC. The independent service uses an existing session to consume multipart JPEG from its loopback `/api/stream/mjpeg` endpoint, including parts without a length header. |
| Hardware decoding | `meson_vdec`, GXL VDEC, `vmjpeg_mc` | The tested decoder module accepts `MJPG` and exports the validated three-plane YUV420M layout. The stock decoder on the tested kernel lacks this MJPEG interface. |
| Software decoding | `libyuv`, ARM CPU, Linux CMA DMA Heap | Workers use `MJPGToI420` to decode into encoder-importable Y, U and V allocations. CPU access is synchronized, and the buffer pool reuses mapped planes and fills padding. |
| Scheduling and sharing | Rust engine, V4L2 M2M, DMA-BUF | The hardware decoder exports its `YM12` planes as file descriptors. HCODEC imports the same allocations, avoiding a CPU copy of decoded pixels. The earlier loopback transfer still copies compressed JPEGs. |
| Hardware encoding | `amvenc_avc`, GXL HCODEC | A dedicated encode thread produces Annex B H.264. It handles bitrate and keyframe requests and tags SPS metadata. The tested encoder accepts `YM12`; the stock module enumerates NV12/NV21 and their multi-planar variants. |
| Transport and playback | WebRTC, RTP, browser H.264 decoding | The same engine uses one 90 kHz RTP timestamp per frame and FU-A fragmentation for large NAL units. The browser decodes the received video. The service supports one direct LAN playback session. |
| Control and telemetry | Python, systemd, browser UI | The independent unit serves mode selection and performance monitoring. Signaling reaches the engine through a local Unix socket. Running tasks keep their supplied login session in memory. |

## How the three modes work

**Hardware** sends JPEG to VDEC and passes its buffers to HCODEC. The CPU handles framing, scheduling and networking. VDEC and HCODEC handle pixel decode and encode.

**Software** distributes JPEG frames among libyuv workers and keeps HCODEC for encoding. This is also a useful CPU baseline at the same frame rate.

**Hybrid** sends a frame to VDEC first. If the hardware is busy, free CPU workers decode other original frames. The default is two workers. Decode dispatch continues while a dedicated HCODEC thread encodes a preceding frame. Pending data is bounded and stale results can be discarded. The pipeline does not synthesize frames.

The encoder uses the GXL Baseline profile. The engine raises the minimum SPS level when the configured processing rate or bitrate requires it. A typical 1080p30 setting uses Level 4.0, and 1080p60 uses Level 4.2. The capture target is separate from encoded and received frame rates.

## How to read the dashboard

- **System CPU and memory** are host measurements. CPU decoding in core equivalents is CPU-worker time divided by the sampling interval. Two workers can be active while using less than one full core in total.
- **Average stage time** is measured independently for VDEC, libyuv, HCODEC and RTP packetization. The stages overlap, so these numbers cannot be added to obtain glass-to-glass latency.
- **Frame rates** count arriving MJPEG frames, H.264 submissions, completed encodes, packetized frames, sent frames and browser-decoded frames separately.
- **Bitrates** distinguish compressed MJPEG, elementary H.264, outbound RTP and receiver statistics. Those counters have different coverage from NIC traffic.
- **Memory** reported as process PSS excludes driver CMA/DMA allocations. A whole-pipeline memory claim requires both measurements.

## Validation and compatibility

The physical N1 is a Phicomm N1 with an Amlogic S905D/GXL, ARM64 and Linux `6.18.65-ophub`. All three modes produced H.264 on the N1 using a generated 4:2:2 color chart, with the same 3 Mb/s encoder target and sampling windows of about 1.5 seconds per mode.

| 1080p input | Decode mode | Output frames | Wall-clock fps | Timestamp fps | Engine CPU, one core = 100% | Engine PSS | Encoded payload |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 fps | Software | 46/46 | 29.38 | 30.00 | 76.1% | 4.36 MiB | 0.197 Mb/s |
| 30 fps | Hardware | 46/46 | 28.46 | 30.00 | 7.8% | 3.83 MiB | 0.389 Mb/s |
| 60 fps | Hardware | 76/94 | 45.59 | 48.39 | 9.0% | 3.88 MiB | 0.516 Mb/s |
| 60 fps | Hybrid | 92/94 | 55.23 | 59.32 | 70.6% | 4.48 MiB | 1.873 Mb/s |

Wall-clock fps includes startup and drain. These payload rates depend on the color-chart content. Independent WebRTC playback was verified with a synthetic 1080p chart on a desktop browser. Sustained live capture and playback on the Mac remain separate validation cases.

Selecting WebRTC and V4L2 M2M in stock OneKVM chooses the H.264 encoder. JPEG still needs a decode stage. When the kernel lacks the MJPEG decoder interface, this stage can remain in software even while HCODEC is in use.

To supply the independent transcoder, OneKVM v0.2.9 must have its built-in stream mode set to MJPEG. The stock multipart endpoint returns HTTP 503 while OneKVM's built-in WebRTC mode is active. The standalone service transcodes that local MJPEG feed to H.264 and supplies its own WebRTC stream. The monitor's configured target is separate from the active USB camera setting.

The production monitoring service and candidate codec modules are deployed separately. Before a temporary hardware test, check the kernel identity, module hashes and version magic, enumerate the required `MJPG` and `YM12` formats, and confirm exclusive access to the codec nodes. The tested rollback restored the stock drivers while OneKVM continued running.

The tested system assigned `/dev/video1` to UVC, `/dev/video0` to VDEC and `/dev/video3` to HCODEC. Recheck node identities through sysfs and query the V4L2 formats for other boots or device layouts. The monitor can be installed independently with `install-monitor.sh LAN_ADDRESS LAN_CIDR`; it starts on TCP port 3390 under systemd. Engine activation is a separate operation and requires both compatible kernel modules and access to the video nodes and DMA Heap.

References: [Linux DMA-BUF](https://docs.kernel.org/driver-api/dma-buf.html) · [V4L2 M2M](https://docs.kernel.org/userspace-api/media/v4l/dev-mem2mem.html) · [RFC 6184](https://www.rfc-editor.org/rfc/rfc6184) · [WebRTC H.264 requirements](https://www.rfc-editor.org/rfc/rfc7742)

The service bundle contains the Rust engine, the Python controller, UI assets, deployment files and tests. The engine is AGPL-3.0-only under `engine/LICENSE`. Its bundled dependencies keep their respective licenses. The repository's kernel driver retains its GPL-2.0 license. The bundle does not include kernel modules, firmware or device credentials.
