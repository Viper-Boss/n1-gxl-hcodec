# Independent review and changes · 2026-12-29

[中文](REVIEW.zh-CN.md) · [Handoff (Chinese)](HANDOFF.zh-CN.md) · [Guide](../../plugin/README.md) · [Build and install](../../plugin/BUILD.md)

> [!IMPORTANT]
> **Candidate 1831b3577382 passed installation checks on an N1. Playback acceptance is pending.** The original PR review was offline. CPU assist stays off by default. Packages containing untested binaries still require explicit `--accept-unverified`.

## Candidate deployment record

| Check | Verified result |
|---|---|
| Target | Phicomm N1, AArch64, Linux 6.18.65-ophub. The kernel configuration and Module.symvers matched the hashes in [build.sh](../../plugin/profile/build.sh). The idle UVC card reported MJPEG 1920×1080 at 30/1 |
| Follow-up fixes | Atomic ownership of the fresh install directory, maintenance after a terminal fault with confirmed handback, and legacy video node checks before rollback. All three new regressions passed, bringing the Python suite to 95 |
| Build | Isolated on-device builds for standard HCODEC, VDEC and optional guard HCODEC passed MODPOST without build warnings. Architecture, vermagic, dependencies and firmware declarations checked |
| Install | Reused the two standard modules from e5af184. Verified a backup off-device and retained the rollback chain. Installation took 9.417 seconds. Web assets, service, hardware socket and device discovery passed checks. Stock decoder present and encoder unloaded at completion. OneKVM startup time and restart count unchanged |
| Scope | These checks exclude live playback, USB reconnection, engine recovery and the uninterrupted 30-minute run. Historical measurements do not qualify this release |

**Retest controls**. With the guard installed, enhanced hardware and assist select different encoders. To isolate CPU effects, keep the same module and compare F/B and R/C as in the [four-arm experiment](../../plugin/experiments/burst30/README.md). Before rolling back to e5af184, withdraw assist and verify idle hardware with decoder, capture and metadata on video0, video1 and video2 respectively. Investigate missing or renumbered devices before switching.

## Why performance stopped improving

The limit is the hardware decoder itself. More queue tuning cannot remove it.

The repository holds three measured points for the hardware decoder: 26.2 ms for 185 KB, 32.2 ms for 316 KB and 43.4 ms for 623 KB. They fit about **19 ms plus 3.9 ms per 100 KB of JPEG**. With only three points, treat this as an estimate.

A frame at 30 fps has 33.3 ms. The largest JPEG in the F baseline's complex segment is 316 KB. With driver time and thread wakeup added, the engine measured a decode P95 of 34.75 ms, 122 of 324 frames ran over, and 6 were lost. A single VDEC therefore falls behind once JPEGs stay near 300 KB.

Two directions can help:

1. Let the CPU take one frame only when VDEC is late. On the same input, candidate C went from 324/330 to 330/330 and cut local P95 latency by about 19 ms. That conclusion holds, and it is now ported.
2. Make the input JPEG smaller. Each 100 KB less saves about 3.9 ms of decoding. This depends on whether the capture card exposes a compression control, which has to be queried on the device.

## Findings

| # | Problem | Effect | Change |
|---|---|---|---|
| 1 | The controller dropped the engine's fatal message and did not record the exit status | The `BrokenPipe` at 11:55 could not be explained | The engine prints one structured fault line. The controller records the code, exit status or signal, and run time |
| 2 | Encoder timeouts reused the decoder's message | Misleading diagnosis | Separate codes and messages |
| 3 | Device numbers were fixed at video0, 1 and 3 | After USB re-enumeration swapped them, the broker refused every start | Identify by USB ID, driver, stream index and codec name. Stop when the match is not unique |
| 4 | A failed restore step skipped the later ones | If the encoder did not unload, the test decoder stayed in the kernel | Every step is attempted and the first error is reported |
| 5 | Killing the broker left test modules loaded | Every later preflight failed until manual cleanup | Match the running module's build ID with this plugin's verified files, then unload and restore stock. Unknown modules are left alone |
| 6 | An unconfirmed restore could only be cleared by restarting the service | One stray timeout blocked all use | The stock driver is checked again in the background a limited number of times |
| 7 | The watchdog stopped for good and the page did not reconnect | Every fault needed a person | Bounded restarts with backoff. The page resumes playback |
| 8 | Three JPEGs in a row above 768 KiB ended the engine in candidate C | Possible interruption on complex scenes | Oversized frames go to the CPU only |
| 9 | Candidate C allocated its software surface before the encoder's 17 MiB of contiguous memory | The encoder could fail to start when CMA is tight | Allocate the software surface after the first H.264 output. If that fails, continue with VDEC only |
| 10 | Only the start of a JPEG was checked | Half a frame after a USB error reached the hardware decoder | When the card is seen to write end markers, incomplete frames are skipped. Thirty in a row stop the run |
| 11 | Chrome does not count a picture that stops for good as a freeze | Three long runs stalled for over 5 seconds with a freeze count of 0 | The console shows the age of the last frame. A stall of about 6 seconds reconnects |
| 12 | The old upgrade.py accepted three old releases and only UI changes | The deployed `e5af184` could not be upgraded | See the installer below |

I found no memory leak that grows over time. File descriptors are closed on every failure path. One kernel item without effect on stability is left for later: `avc_k_run` can wait up to 6 seconds without being interruptible.

## What is new

**Automatic recovery.** Only a run that already produced a picture is restarted, after 1, 3, 8, 15 and 30 seconds, at most 5 times in a row. A stable minute resets the count. The stock driver must be confirmed before each restart. A user's stop, an expired login, an absent console page, an unsuitable input or an unconfirmed driver all prevent a restart. An unplugged card is waited for without using up attempts. `--no-auto-recover` turns this off.

The engine does not reset its V4L2 devices in place. Picture slots can still be referenced on the other side, so stopping the stream there would race. Ending the process and letting the broker return the driver gives a clear boundary.

**CPU assist.** A separate `A` request passes one more controlled descriptor, the DMA heap. Existing requests are unchanged. At most two frames are in flight and they are handed over in input order. The plain 1080p30 profile behaves as before and remains the reference and the fallback.

**Keyframe guard.** A separate [n1-gxl-guard.patch](../../plugin/profile/n1-gxl-guard.patch) builds a second module. The verified encoder module, its sources and hashes do not change. There are two differences from candidate C. After a stalled keyframe the next 4 keyframes keep the protected setting. Frequent logging is off by default, with three read-only counters instead. Without this module in the bundle, assist still works with the verified encoder.

**Installer.** [upgrade.py](../../plugin/upgrade.py) upgrades from `e5af184`, performs a first installation, uninstalls, rolls back, reports status and switches the assist offer. It verifies the whole rollback chain first. The old "UI files only" check was not simply removed. Each binary is now declared as verified on hardware or not, and an unverified one needs explicit consent.

**Console.** A new stability panel shows the capture card, USB losses, CPU and VDEC frame counts, keyframe stalls and retries, skipped frames, restarts and recent faults.

## Room for latency, quality and CPU

| Direction | Conclusion | Basis |
|---|---|---|
| WebRTC `playout-delay` extension | **Rejected** | Implemented and measured in local Chromium. Jitter buffer 10.67 against 10.41 ms, and 12.19 against 12.06 ms with 30 ms of jitter. No measurable difference, so the code was removed |
| CPU assist | Adopted, hardware acceptance pending | The same-input comparison above. Costs about 3 MiB of CMA, and CPU use went from 16.1% to 17.4% |
| Smaller input JPEGs | Recommended next measurement | The decode time model above |
| Text sharpness | The guard module should help | Forced keyframe text retention rose from 85.31% to 92.49% in the earlier R and C device runs |
| Higher bitrate | A possible user option, needs measurement | 3 Mbps limits QP in complex scenes. A LAN can usually carry 5 Mbps |
| Lower CPU use | Little room | About 22% of the system. The main remaining cost is MJPEG relayed through OneKVM on loopback, which direct capture avoids |

## Offline verification

| Check | Result |
|---|---|
| Python tests | 92 passed |
| Rust engine, x86-64 | 43 passed, and the separately run local WebRTC receiver test passed |
| Rust engine, static ARM64 under QEMU | 43 passed, 1 network test skipped |
| Console | Real Chromium at 320, 390, 768 and 1400 pixels wide passed. The playback script test passed |
| Guarded encoder module | Compiled against ophub 6.18 sources with the matching config. The target's `Module.symvers` was not available, so symbol checks are incomplete |
| Earlier experiment data | `verify.py` for periodic30, risk30, tail30 and burst30 passed |
| Deployed baseline | The `e5af184` manifest hash computed independently from Git matches the value pinned in the installer |

Recovery tests use real child processes, pipes and descriptor passing with a simulated broker. Installer tests run the full transaction in temporary directories with systemd and Docker simulated.

## Order of hardware acceptance

Continue only after each step passes. Stop and roll back on any kernel warning, an unreturned driver or 70°C.

1. Build the guard module on the N1 and package as described in [Build](../../plugin/BUILD.md). Run `upgrade.py check` first. It changes nothing.
2. Install and play with standard hardware decoding for 10 minutes. Confirm the same behavior as before.
3. Unplug the capture card during playback and plug it back in. The console should show the loss and resume, and the stock driver must always return.
4. Kill the engine process during playback. The fault list should show `SIGKILL` and the run should resume.
5. Run `upgrade.py assist-on` and repeat the 330-frame comparison of F and C.
6. Play for 1,800 seconds without a break from the installed page. Aim for every frame, a mean of at most 3 Mbps, no `-EIO` and no interruption.
7. Roll back to `e5af184` and confirm that the OneKVM container did not restart.

The `-71` and `-19` errors in the two USB losses are bus errors. Software can detect and recover from them but cannot cure them. Check power, cable and port separately.
