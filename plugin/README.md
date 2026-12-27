# Independent N1 H.264 console

[中文说明](README.zh-CN.md) · [Measurements and verification](evidence/RESULTS.md) · [Build and rollback](BUILD.md) · [HCODEC patch](profile/n1-gxl-stream.patch) · [VDEC patch](profile/vdec-pscale-sharp-luma.patch)

OneKVM supplies MJPEG on the Phicomm N1 (S905D / GXL). A separate service on port 3390 converts it to H.264 and sends it to a browser. The service requests the video hardware only after a signed-in user starts a session. On stop it checks that the stock driver is back. Service files live outside OneKVM. Check the session and video APIs again after upgrading OneKVM.

**Start with enhanced hardware 1080p30 for a desktop.** For faster scrolling or motion, enhanced hybrid mode needs a source that can actually deliver 59.94 or 60 fps. Both enhancements start unchecked and target a mean video payload of 3 Mbps.

| Enhanced mode | Chrome presentation | H.264 mean / ~1 s peak | Engine CPU | Text edge retention | Late P frames |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hardware 1080p30 | 29.95 fps | 2.77 / 5.03 Mbps | 0.22 cores | 97.10% | 0 / 1,003 |
| Hybrid 1080p60 | 59.65 fps | 2.77 / 4.18 Mbps | 1.17 cores | 94.52% | 13 / 2,664 |

These are short comparisons on one N1 using the same **12 looping synthetic JPEGs** from an isolated HTTP fixture. They exercise real drivers, decoding, encoding, WebRTC over a LAN and Windows Chrome. Live HDMI, production login and extended stability were outside this test. A different capture card, scene or client can give different results.

![Deployed port 3390 console, login guidance, hardware status and three decode modes](evidence/console.png)

## Using the console

1. Open `http://<N1-address>:3390` on a trusted LAN. The unsigned view shows CPU, memory, temperature and contiguous memory (CMA). Start is disabled.
2. Use **打开 OneKVM** to open port 3389 under the same hostname in the same browser. Sign in there. Use **Motion-JPEG** capture and pure **MJPEG** streaming. Return and choose **重新检测** to refresh. The console reads the settings and leaves them unchanged.
3. Select the suggested **1080p30 硬解增强** or **1080p60 混合增强**, or choose a mode yourself. A device reading takes precedence over saved settings where available. Start rechecks geometry, rate and JPEG sampling. If an enhanced selection becomes incompatible, start stays disabled until the input recovers or the user changes the selection.
4. Choose **启动并播放** to start and watch, or **仅启动转码** followed by **连接播放**. Check the actual browser presentation rate. Stop before changing modes.
5. **断开播放** detaches the viewer. **停止** ends transcoding. Wait for **原驱动已恢复**, then use **导出性能摘要** for the last session's JSON. About 90 seconds without a heartbeat from the controlling session also ends the run. Reloading loses that page's browser counters.

| Mode | JPEG decoding | When to use it |
| --- | --- | --- |
| CPU 软解 | CPU, libyuv / JPEG to planar YUV | Diagnose hardware compatibility. HCODEC still encodes H.264 |
| 硬件解码 | GXL VDEC to HCODEC over DMA-BUF | Low CPU. At 1080p the console limits this route to 30 fps and subsamples faster inputs |
| 硬解优先 ＋ CPU 协同 | VDEC and two CPU workers decode different source JPEGs | Target 60 fps. Preserve timestamp order, discard late older frames, no interpolation |

Enhanced modes accept 1920 × 1080 baseline MJPEG 4:2:2 at about 29.97/30 or 59.94/60 fps respectively. **采集卡直连** remains a separate exclusive UVC option for standard hardware 1080p30. Close previews first. Busy devices are refused. Direct capture and enhancements are mutually exclusive. Direct live capture was outside this run.

## Data and control paths

```mermaid
flowchart LR
  U["USB capture"] --> K["Stock OneKVM 3389"]
  K -->|"local MJPEG"| Q["Latest JPEG"]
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

This screenshot shows a point in time. The [report](evidence/RESULTS.md) separates whole-run figures from recent windows and browser intervals. Exports contain counters, mode and geometry. They omit media, cookies, accounts, SDP and ICE addresses.

## Scope and licensing

Tested on Linux `6.18.65-ophub`, ARM64, USB `345f:2109` and OneKVM `0.2.9`. The standalone route consumes MJPEG. For native OneKVM V4L2 M2M probing, see [the original driver notes](../N1.md) on `ONE_KVM_V4L2M2M_ALLOW=1`. The independent service needs no container environment change. The kernel changes follow the project's [GPL-2.0](../LICENSE). The Rust engine retains [AGPL-3.0-only](engine/LICENSE). Firmware, system packages and dependencies have their own licenses.
