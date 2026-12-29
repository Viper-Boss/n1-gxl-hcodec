# Periodic IDR timeouts in enhanced 1080p30 hardware mode

[中文](README.zh-CN.md) · [Previous browser trial](../../evidence/LIVE-20261229.md) · [Measurements](runs.json) · [Offline checks](verify.py) · [Adaptive IDRs, text quality and CMA](../risk30/README.md)

**The candidate prevented both reproduced periodic IDR timeouts at sequences 120 and 165.** Each live arm delivered all 1,200 frames in about 40 seconds. The candidate averaged 2.641 Mbps. Periodic IDR quality fell, and a demanding synthetic scene still ran below 30 fps. This experiment leaves the installed package, module allowlist and defaults unchanged.

## Why sequences 120 and 165

The GOP is 4 × 30 = 120 frames, starting at sequence zero. A forced IDR resets the GOP counter. A refresh at 45 therefore moves the next periodic IDR to 45 + 120 = 165. The earlier browser sessions lacked pre-reset register snapshots. These are controlled reproductions on the same Phicomm N1 (S905D, Linux 6.18.65-ophub).

| Same Q55 stress scene | A with diagnostics | B with only periodic QP changed |
|---|---|---|
| 12 light startup frames, then Q55 | Sequence 120 at QP 34 returned -5 | Sequence 120 at QP 40 succeeded first try |
| Q55 with a refresh at 45 | Sequence 165 at QP 34 returned -5 | Sequence 165 at QP 40 succeeded first try |

Both failures reported `age=120 forced=0 periodic=1`. The driver sets a 120 ms deadline. Both pre-reset snapshots showed `cmd=3 wait=0 hw=3 status=5 mb=8024076a`. VLC stopped at 65,085 of 1,048,576 bytes. The existing stall check requires MB_HEADER state and an unchanged, nonzero partial byte count below capacity across two reads roughly 1–1.5 ms apart. Both passed this check. No valid frame reached V4L2, so the wrapper reports zero returned bytes. Both B attempts produced 165,317 payload bytes.

**The reproducible trigger was a complex frame reaching an unprotected periodic IDR.** Startup already has a QP 38 floor, and a requested refresh selects QP 40. Periodic IDRs were capped at QP 34. Both trials timed out waiting for HCODEC completion with ample space left in the bitstream buffer. These data do not identify a specific fault inside the firmware or establish the exact register state of the earlier browser sessions.

B applies the requested-refresh QP choice to non-initial periodic IDRs at 30 fps within the control bounds. P-frame transitions, forced-IDR retries, timeout, GOP, buffers, VDEC filter 3 and the 60 fps profile stay unchanged. No extra retry was added. After A failed at 165, the existing recovery path stalled at sequence 166 with QP 38 and succeeded on a QP 44 retry. A separate Q55 cold start showed the same 38 → 44 recovery at zero. The guard stopped that trial and restored stock. Startup risk remains. Input stops on fault detection while queued work can drain. Output indices after an error can differ from hardware attempt numbers.

## Real capture card

The original UVC settings were 1920 × 1080 MJPEG 4:2:2 at 30/1. A separate UVC process fed the enhanced engine, A then B, each requesting a refresh at 45. Each arm had 11 IDRs including nine periodic ones. Live content changed between arms, with 379.0 and 366.0 MB of input respectively. Neither live run hit the original error. These observations alone cannot establish failure probabilities or causal savings.

| Metric | A baseline | B protected |
|---|---:|---:|
| Captured / H.264 output frames | 1,200 / 1,200 | 1,200 / 1,200 |
| First to last capture / engine time (s) | 39.961 / 40.193 | 39.961 / 40.226 |
| Capture cadence / output fps including startup and drain | 30.004 / 29.856 | 30.004 / 29.831 |
| Output in complete one-second windows | 29–31 | 29–31 |
| Missing UVC frames / encode errors / retries | 0 / 0 / 0 | 0 / 0 / 0 |
| Average H.264 Mbps | 2.739 | 2.641 |
| Mean periodic IDR payload (bytes) | 117,886 | 75,374 |
| Mean VDEC / HCODEC time (ms) | 31.71 / 13.85 | 31.29 / 13.71 |
| Capture timestamp to H.264 mean / P95 / max (ms) | 83.29 / 87.72 / 118.42 | 82.41 / 87.43 / 117.76 |
| Output gap P95 / max (ms) | 36.33 / 66.40 | 36.63 / 68.11 |
| System CPU / final temperature | 22.32% / 45 °C | 21.67% / 46 °C |
| Free CMA before / sampled min / after restore (KiB) | 29,312 / 900 / 32,348 | 34,416 / 904 / 27,568 |
| New CMA allocation failures | 0 | 0 |

Capture cadence uses 1,199 intervals. Overall fps and bitrate use 1,200 frames and H.264 bits divided by the engine time, excluding RTP overhead. Latency starts at the UVC monotonic millisecond timestamp and ends when the local reader receives a complete access unit, including capture queueing, before network delivery. No browser was attached. CPU uses whole-system tick deltas including the harness. The system reserves 262,144 KiB of CMA. Sampling every five inputs showed a maximum observed decline of 33,512 KiB in B. Other allocations and reclaim affect this global figure. At the minimum, less than 1 MiB remained free.

## Quality and limits

JPEG and H.264 were paired by PTS in N1 memory. After stock restoration, FFmpeg 6.1 decoded both for raw Y-plane comparison. Each arm sampled the first four IDRs and their next three frames, 16 pairs in all. The first two periodic IDRs at 165 and 285 isolate the relevant frame type. Triples are averages of per-frame PSNR (dB), non-overlapping 8×8 SSIM and the horizontal edge ratio where input differences reach 32 levels. This edge proxy cannot establish text recognition accuracy.

| Samples | A | B |
|---|---|---|
| Two periodic IDRs | 35.525 / 0.9820 / 91.7% | 30.330 / 0.9328 / 84.1% |
| Six subsequent P1–P3 frames | 41.931 / 0.9922 / 96.2% | 47.428 / 0.9973 / 97.2% |
| All 16 frames | 35.867 / 0.9786 / 91.6% | 37.550 / 0.9715 / 90.5% |

Both arms completed sequence 120 in a lighter synthetic sequence. PSNR fell from 33.13 to 28.41 dB and edge ratio from 92.2% to 87.0%. The input sequence matched, but scheduler drops differed. In the Q55 refresh case B delivered 203/210 frames in 7.028 seconds at 3.191 Mbps with seven scheduler drops and zero encode errors. The 40-second capture supports near-30 fps below 3 Mbps for that scene only. Content-dependent protection and first-frame reliability need separate evaluation.

## Patches and verification

Use [profile/apply.py](../../profile/apply.py) with a new destination to reconstruct the plugin profile. Choose one path.

- For the tested A apply [01-observe.patch](01-observe.patch). Stack [02-protect.patch](02-protect.patch) for B. Use `git apply --no-index -p1` relative to the generated tree. Both built with matching device headers, configuration, Module.symvers and GCC 15.3.1. MODPOST, architecture, module metadata and SHA-256 checks passed. Trials required an idle camera. Each restored the stock driver. OneKVM 0.2.9 retained its container identity, start time and restart count.
- Apply [standalone.patch](standalone.patch) directly to the reconstructed tree for the equivalent change without instrumentation. Patch application and branch equivalence were checked. This variant has no independent build or device test. Keep it isolated from installed modules.

The [measurement-only engine patch](measurement-only.patch) is relative to the repository root. It copies H.264 to stdout. Use only with a local memory pipe in a test process. Never direct it to logs, files or deployed services. Setting `LAB_REFRESH_45` requests a refresh after 45 outputs. [score.c](score.c) reads two 1920×1080 luma planes from a pipe per invocation. Live imagery stayed in memory on the N1.

The following command checks sources and recorded evidence offline. In the JSON, sample `seq` indexes delivered frames and kernel `seq` indexes attempts. Each `quality` array covers IDR then P1 through P3. Overall values use `stats.sample_ms`. The file also retains first-to-last and nominal input-window measurements.

```sh
python3 -IB plugin/experiments/periodic30/verify.py
```

| SHA-256 | |
|---|---|
| A · amvenc_avc.ko | `c5658f79308ec3457c8b380b015abbf37585648c38678c8e67abd40ef462467f` |
| B · amvenc_avc.ko | `32f77a8fbc34b3521b90a0f63ba32651fdb01d576590ae3522dd8639825605a3` |
| Q55 JPEG | `702f3de6a7d64761bfe7e1500687d1f72d1cc21eeeae3511c3840f21eb1067a8` |
