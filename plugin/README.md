# N1 Studio · Independent H.264 console

[中文说明](README.zh-CN.md) · [Measurements and verification](evidence/RESULTS.md) · [Build and rollback](BUILD.md) · [HCODEC patch](profile/n1-gxl-stream.patch) · [VDEC patch](profile/vdec-pscale-sharp-luma.patch) · [Frames 120 and 165 · candidate and UVC results](experiments/periodic30/README.md) · [Adaptive IDRs, text quality and CMA](experiments/risk30/README.md) · [VDEC latency and sustained WebRTC playback](experiments/tail30/README.md) · [CPU assist and adaptive refresh](experiments/burst30/README.md)

Port 3390 accepts either OneKVM MJPEG or exclusive UVC capture. Both use the existing OneKVM login on port 3389. In direct enhanced mode VDEC passes I420 over DMA-BUF to HCODEC for WebRTC playback.

[![N1 Studio desktop workspace with H.264 preview and three decode modes](evidence/studio.png)](evidence/studio.png)

[Mobile view](evidence/studio-mobile.png) · Both previews use a local mock API with sample readings from earlier synthetic tests. They contain no capture footage.

**32 min 23.6 s of live playback** · Chrome 30.00 fps · 2.756 Mbps mean H.264 · 19.91% host CPU · one browser freeze, no stream interruption. The 3 Mbps target is an average. Peak window rate reached 8.388 Mbps.

[Acceptance and limits](../docs/n1-codec/V1.0.md) · [Install and roll back](BUILD.md) · [V1.0 downloads](https://github.com/Viper-Boss/n1-gxl-hcodec/releases/tag/v1.0)

## V1.0 setup

Stay signed in to OneKVM and close its preview. Open port 3390 and click **启动并播放** (Start and play). With pure MJPEG at 1920 × 1080 and 29.97 or 30 fps, the updated installer provides a preset for hardware decoding, direct UVC capture, 1080p30 enhancement and dynamic CPU assist. H.264 targets a 3 Mbps average. Opening the page leaves capture idle. Click **停止转码** (Stop transcoding) to release the card and check that the stock driver has returned.

- **Recovery.** A run that already produced a picture is restarted at most 5 times in a row after a fault, and only once the stock driver is confirmed. An unplugged card is waited for, then the page resumes playback. **停止转码** (stop) cancels recovery at once.
- **Capture card detection.** Devices are found by USB identity and driver name instead of fixed `/dev/video` numbers. If none or more than one matches, the start is refused with a reason.
- **CPU assist.** For enhanced hardware 1080p30 only. The CPU takes a frame when hardware decoding is late. The installer makes it available automatically. An administrator can disable it with `upgrade.py assist-off` and restore it with `upgrade.py assist-on`.
- **Stability panel.** Shows the capture card, USB losses, restarts, CPU and hardware frame counts, keyframe stalls and recent faults.

## Using the console

1. Open `http://<N1-address>:3390` on a trusted LAN. You can check CPU, memory, temperature and contiguous memory (CMA) before signing in. The wave pattern appears before playback. Check the transcoder status separately.
2. Choose **打开 OneKVM** and sign in on port 3389 using the same browser and hostname. Check for **Motion-JPEG** capture and pure **MJPEG** streaming. Return to the console and use the **重新检测** refresh icon. This reads the settings without changing them.
3. Open **OneKVM** above the preview to compare saved settings with the capture card's readback. The recommendation uses the device reading when available. Choose a suggested enhancement or pick a mode below. Selection alone never starts a stream. If the input changes and no longer matches, start stays disabled until the input or selection matches again.
4. Choose **启动并播放** or the center play button to start and watch. For a separate start, use **仅启动转码**, then **连接播放**. Start rechecks dimensions, rate and JPEG sampling. Use the lower-right icon to expand the preview.
5. **断开播放** disconnects just the viewer. Use **停止转码** to end the run before changing modes. Wait for **原驱动已恢复**, then choose **导出性能摘要** for the last session's JSON. A run also stops after about 90 seconds without a heartbeat from the controlling session.

The preset applies when the console is idle and the signed-in source matches. Status polling respects manual choices. Reloading the page or stopping a run restores the preset when eligible. Turn direct capture off to share the preview with OneKVM. If the card is busy, close other viewers before starting. Hybrid enhancement requires a 59.94 or 60 fps source. V1.0 acceptance covers 1080p30.

| Mode | JPEG decoding | When to use it |
| --- | --- | --- |
| CPU 软解 | CPU, libyuv / JPEG to planar YUV | Diagnose hardware compatibility. HCODEC still encodes H.264 |
| 硬件解码 | GXL VDEC to HCODEC over DMA-BUF | Low CPU. At 1080p the console limits this route to 30 fps and subsamples faster inputs |
| 混合解码 | VDEC and two CPU workers decode different source JPEGs | Target 60 fps. Preserve timestamp order, discard late older frames, no interpolation |

Enhancements require 1920 × 1080 baseline MJPEG 4:2:2. Direct UVC supports hardware 1080p30 with optional enhancement and assist. The broker checks the UVC format and frame rate and refuses a busy card. Timed trials such as shared buffers remain incompatible with enhancement.

### Reading the dashboard

- **性能监控** shows CPU, memory, temperature and H.264 frame rate over the last **1, 5 or 15 minutes**. Open a card to inspect individual samples and the minimum, mean and maximum. Gaps mark missing data. History starts when the page opens. Reloading clears these graphs and the page's browser counters.
- Compare **实测 MJPEG 到达** in the input dialog with **H.264 编码** and **画面呈现** during playback. **处理链路** breaks down hardware and CPU decoding, encoding, RTP and WebRTC. Stage times can overlap and cannot be summed for end-to-end latency.
- Use the sun or moon for light or dark mode and the question mark for help. The browser saves the theme when local storage is available.

## Earlier device results · 2026-12-27

| Enhanced mode | Chrome presentation | H.264 mean / ~1 s peak | Engine CPU | Text edge retention | Late P frames |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hardware 1080p30 | 29.95 fps | 2.77 / 5.03 Mbps | 0.22 cores | 97.10% | 0 / 1,003 |
| Hybrid 1080p60 | 59.65 fps | 2.77 / 4.18 Mbps | 1.17 cores | 94.52% | 13 / 2,664 |

These are short comparisons on one N1 using the same **12 looping synthetic JPEGs** from an isolated HTTP fixture. They exercise real drivers, decoding, encoding, WebRTC over a LAN and Windows Chrome. Live HDMI, production login and extended stability were outside this test. A different capture card, scene or client can give different results.

[Previous console on the test N1](evidence/console.png) · [Test setup and full results](evidence/RESULTS.md)

## Data and control paths

```mermaid
flowchart LR
  U["USB capture"] --> K["Stock OneKVM 3389"]
  K -->|"local MJPEG"| Q["Latest JPEG"]
  U -->|"exclusive MMAP · 30 fps"| Q
  Q -->|"backlog"| T["CPU assist · one slot"] --> D
  Q -->|"preferred"| V["VDEC · PSCALE 3"]
  Q -->|"hybrid"| C["2 CPU workers · 3 slots"]
  V --> D["I420 · DMA-BUF"]
  C --> D
  D --> H["HCODEC · H.264"]
  H --> R["8-frame queue · RTP / SRTP"]
  R -->|"WebRTC"| B["Browser"]
  B -->|"signed-in manual start"| A["Console 3390"]
  A -->|"Unix socket"| L["Hardware broker"]
  L -.->|"verify, lease, restore"| V
  L -.-> H
```

- The [controller](control.py) runs as a dynamic user. Control requests require a valid origin and session. Launch validates the OneKVM session, then the owner controls the stream. The login link opens the same host. The console never collects a password.
- The [input parser](mjpeg_source.py) reads selected configuration fields and MJPEG over loopback. Opening a stream can change idle device parameters, so the controller rechecks them on the first JPEG. It bounds frame size and validates baseline JPEG geometry and sampling. The enhanced routes reject 4:2:0.
- The [broker](hardware.py) checks the systemd main PID, Unix peer credentials, lock, model, kernel, firmware, modules and USB identity. The enhanced route also checks the kernel build fingerprints and memory requirements. It passes file descriptors to the controller. On stop the broker removes temporary modules and checks the restored stock `meson_vdec`. An unconfirmed restoration blocks further starts. Boot modules, kernel and DTB stay untouched.
- The [parallel decoder](engine/src/parallel.rs) admits work when there is a worker and a usable output slot. Otherwise the [mailbox](engine/src/mailbox.rs) holds at most the latest compressed frame until a completion notification. Three slots refer to the shared CPU pool in hybrid mode. VDEC has four separate slots. Hardware-only mode skips CPU decode buffers.
- [HCODEC](profile/n1-gxl-stream.patch) uses ME step 2 at 320 for P1 and subsequent P frames, with P QP capped at 50. The profile uses a compact 17 MiB workspace, vmalloc CAPTURE buffers and a high-priority workqueue. The CPU workers use nice +3. The encoder requests nice −5 and a 1 ms fair-scheduler slice without pinning. It verifies the result then drops the engine's scheduling allowance.
- The [refresh budget](engine/src/refresh.rs) coalesces optional keyframe requests using recent P and IDR sizes with 10% headroom. After an initial short recovery interval the cooldown is bounded at 500–1,500 ms. Macroblock budgets follow the 30/60 profile. A keyframe can still push a one-second window over the mean target.
- The [WebRTC sender](engine/src/webrtc_output.rs) bounds the enhanced queue at eight frames and applies a single 120 ms deadline to each complete frame. Congestion recovery waits for an independently decodable IDR. It sends full-range SMPTE 170M matrix metadata when the peer negotiates the color extension. The CPU path uses unadjusted JPEG luma. The UI requests no extra playout buffer.

## Diagnosing a slow picture

| Observation | What to check |
| --- | --- |
| Saved rate 60, device or measured arrival 30 | Verify the capture card and source. The enhanced mode cannot manufacture missing frames |
| Decoder keeps up but encoding falls behind | Inspect late P frames and the slowest sample. Waiting includes hardware execution and scheduler wake-up. QBUF, poll and DQBUF are nested measurements |
| Encoding near 60, presentation lower | Use a foreground tab and check receive, decode, presentation, packet loss, freezes, jitter buffer, RTP queue and display refresh separately |
| Restoration unconfirmed | Stop retrying and inspect broker logs and open devices. Avoid forced module removal |
| Stalls or excessive load | Check input, CPU, CMA, thermal and error counters. Try 1080p30 and export a summary for comparison |

![Performance panel during the synthetic hybrid run on the N1](evidence/monitor.png)

This screenshot shows the earlier console during a synthetic test. The [report](evidence/RESULTS.md) separates whole-run figures from recent windows and browser intervals. Exports contain counters, mode and geometry. They omit media, cookies, accounts, SDP and ICE addresses.

## Scope and licensing

Tested on Linux `6.18.65-ophub`, ARM64, USB `345f:2109` and OneKVM `0.2.9`. The standalone route consumes MJPEG. For native OneKVM V4L2 M2M probing, see [the original driver notes](../N1.md) on `ONE_KVM_V4L2M2M_ALLOW=1`. The independent service needs no container environment change. The kernel changes follow the project's [GPL-2.0](../LICENSE). The Rust engine retains [AGPL-3.0-only](engine/LICENSE). Firmware, system packages and dependencies have their own licenses.
