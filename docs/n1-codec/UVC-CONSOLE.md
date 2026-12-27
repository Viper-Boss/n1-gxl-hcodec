# Direct camera input for the independent console

> [Current standalone plugin](../../plugin/README.md) · [Enhanced profile results](../../plugin/evidence/RESULTS.md) · This page preserves earlier design and test records.

[中文](UVC-CONSOLE.zh-CN.md) · [Console patch](uvc-direct-console.patch) · [Engine patch](uvc-direct.patch) · [Earlier live capture](UVC-DIRECT.md)

[Direct capture bundle, HCODEC import reuse and test results](UVC-IMPORTS.md)

[New candidate: timed shared input in the independent console](UVC-BRIDGE.md)

[Follow-up: controlled shutdown and offline WebRTC integration](UVC-STOP.md)

**Tested locally. Deployment and integrated N1 testing are pending.** This candidate adds an input switch to the three existing decode modes. OneKVM MJPEG remains the default. The earlier Chrome result of 29.99 fps was a short standalone engine test. Console performance, memory use and restoration still need device verification.

![Desktop preview of direct input with a local mock API and no captured video](uvc-direct-ui-1400.png)

[390 px mobile preview](uvc-direct-ui-390.png). Both previews show a manual selection with a mock API. The checkbox starts clear and page load does not start capture.

## Using the candidate

These steps apply only after installation of a matching build with the direct option enabled.

1. Log into OneKVM in the same browser using the same hostname, keeping MJPEG mode. Close live previews and any other capture users. The camera must already provide 1920×1080 at 30 fps with 4:2:2 MJPEG.
2. On port 3390 choose hardware decode (硬件解码) and check direct camera input (采集卡直连). Selecting CPU or hybrid decode clears the checkbox. Checking it alone leaves the camera idle.
3. Press start (启动转码), wait for the running state and connect playback (连接播放). The console should report authentication, busy device and format failures without falling back to another input.
4. Stop (停止) with the session that started the job. Disconnecting the player only closes playback. Stopping transcoding releases the camera and requests driver restoration. If restoration is unconfirmed, inspect the hardware service logs and original modules before retrying. Avoid forcible unloads.

## Data path and permissions

```mermaid
flowchart TD
    A["Independent console on port 3390"] --> B["Session and origin checks"]
    B --> C{"Hardware mode and direct input?"}
    C -->|"No"| D["OneKVM MJPEG → engine stdin"]
    C -->|"Yes"| E["Broker verifies device and reserves UVC buffers"]
    E --> F["Unix socket transfers UVC, VDEC and HCODEC descriptors"]
    F --> G["Direct engine → VDEC → DMA-BUF → HCODEC"]
    G --> H["H.264 / WebRTC"]
    D --> H
```

- **Opt-in at two levels.** The service requires `--enable-engine --on-demand --direct-uvc`. The page sends `{"mode":"hardware","direct":true}` to `POST /api/start`. Omitting `direct` preserves normal input. Direct mode rejects software and hybrid decoding. Status exposes `direct_enabled` and `direct_active`. The latter indicates the selected path for the current job. Check `state` and encoding counters for actual output.
- **Authentication.** Existing origin and OneKVM session checks stay in place. Direct mode checks the configured device and stream mode without querying live input status or opening the OneKVM video endpoint. Session checks repeat about every 15 seconds. A missing owner heartbeat for over 90 seconds, five seconds without encoded progress, a disconnected broker or a stream mode change triggers shutdown.
- **Exclusive capture.** Keep the hardware lock, process identity, module and firmware hashes, kernel and device checks. This target requires USB `345f:2109`, `/dev/video1` and `uvcvideo`. Check for existing users, read format and cadence via ARM64 V4L2 and reserve two MMAP buffers before switching drivers. Failure here aborts before driver changes. SCM_RIGHTS passes the open descriptors to the controller, which hands them to the engine. Service isolation and firewall rules stay intact.
- **Startup and restoration.** Direct mode waits for both the WebRTC socket and an H.264 output count before reporting a running state. Once the engine exits the controller closes descriptors and waits for the broker to confirm restoration. A driver hang or host outage can prevent recovery.

## Reading the metrics

Engine CPU uses the change in user and kernel CPU time, with 100% equal to one core. It includes WebRTC processing. PSS comes from `/proc/PID/smaps_rollup` and excludes some kernel video buffers. Missing permissions leave the value blank. Both measurements cover the engine only. The controller and OneKVM are separate processes. The page retains system-wide CPU and memory readings.

The bitrate reduction is `1 − H.264 bitrate / incoming MJPEG bitrate` over the same sampling interval. Frame selection and drops also affect it. The calculation excludes RTP, encryption and network headers. Compare input, encoded, sent and browser presentation rates together.

## Offline reproduction

Download the [base source](n1-codec-source.tar.gz) and both patches above into a fresh directory outside any Git checkout. Apply them in order.

```sh
mkdir service
tar -xzf n1-codec-source.tar.gz -C service
cd service
git apply --check ../uvc-direct.patch
git apply ../uvc-direct.patch
git apply --check ../uvc-direct-console.patch
git apply ../uvc-direct-console.patch
aarch64-linux-gnu-gcc -Wall -Wextra -Werror -fsyntax-only test_uvc_abi.c
python3 -B -m unittest discover -v
node test_playback.cjs
python3 -B test_direct_ui.py /path/to/chrome
```

On Windows, run `python -B test_direct_ui.py` for the default Chrome location. On Linux supply the Chrome path.

These commands check source and mock devices locally. Run `N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh` in the [configured build environment](ARCHITECTURE.md). The original installer pins older hashes and paths. It cannot install this candidate as-is. Preserve the existing deployment.

Local checks passed 26 Python tests, ARM64 V4L2 layout assertions, player and cadence checks, and Chrome desktop and mobile viewport checks. Mocks cover busy refusal, descriptor order, expired sessions, startup failure, shutdown and missing restoration acknowledgement. The engine passed 11 native tests, WebRTC loopback, 11 ARM64 QEMU tests and a static build.

**Device acceptance remains open.** Verify that the same camera descriptor can reserve and re-request buffers under the deployed service permissions. Check real authentication, start and stop controls, continuous browser playback and post-test camera, driver, container and service state on an idle N1. This candidate leaves OneKVM, the kernel, device tree and installed 3390 service untouched.

The clean ARM64 rebuild matched the SHA-256 of the previously tested direct engine.

`c6d42c514271454bbf8e9705cb7bc60658acb58595bc8d4447c3f985fd0ed973`
