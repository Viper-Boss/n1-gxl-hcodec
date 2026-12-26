# N1 HCODEC · Why forced IDRs returned -EIO

[Adaptive IDR protection and one retry](HCODEC-ADAPTIVE-IDR.md) · All ten camera stalls recovered. Ordinary scenes kept QP 32. P1 still exceeded budget. Opt-in only.

[中文](HCODEC-EIO.zh-CN.md) · [Diagnostics](hcodec-eio/diagnostic.patch) · [Opt-in guard](hcodec-eio/forced-floor.patch) · [Evidence and reproduction](hcodec-eio/README.md) · [Previous trials](HCODEC-ME.md)

**Both live failures in this experiment were incomplete encodes at the 120 ms timeout.** The hardware had written a partial frame with ample space left. A forced IDR QP floor of 44 passed the fixed-input reproduction and three live arms totaling 11,210 encoded frames and 148 applied forced refreshes with zero encoding errors. The cost included reduced keyframe detail and slower P1s. The viewer still froze under load. The guard defaults off.

## Failure evidence

| Zero-based index | QP | Snapshots ms | VLC bytes | Delivered bytes | MB register | Bitstream capacity |
|---|---:|---:|---:|---:|---|---:|
| [810](hcodec-eio/live-interrupted.jsonl.gz) | 32 | 123.597 / 124.801 | 55,975 / 55,975 | 0 | 0x101b0769 | 1,048,576 B |
| [1260](hcodec-eio/live-comparison.jsonl.gz) | 32 | 122.520 / 124.092 | 46,377 / 46,377 | 0 | 0x801f0769 | 1,048,576 B |

Both V4L2 requests had `idr=1 forced=1`. The separate CAPTURE plane was also 1,048,576 bytes with a 22-byte header. Hardware reported remaining counts of 992,645 and 1,002,245. Elapsed times start before command setup, including preparation and scheduling.

```text
venc_work → avc_k_frame → encode_process_request
IDR (3) → ENCODER_MB_HEADER (5) → wait = 0
        → no IDR_DONE (9) / NON_IDR_DONE (10)
        → output_size = 0 → -EIO → V4L2 instance rebuild
```

The [core](../../venc-h264/encoder.c) previously discarded the wait result. The diagnostic records hardware state in the worker before reset. The [wrapper](../../venc-h264/venc_v4l2.c) records sequence, forced flag, QP, header and destination capacity. The [header](../../venc-h264/encoder.h) names state 5 ENCODER_MB_HEADER. Both failures showed software state 3, hardware state 5 and a timed wait returning zero. Bytes and MB info stayed constant across snapshots while the microcode PC changed. Clock gates read 0x7fff, mailbox mask 1 and pending IRQ 0. Neither completion nor buffer exhaustion was observed. Partial VLC counts are unsafe to forward.

This establishes the incomplete request and error path. The exact internal dependency at state 5 remains unknown without microcode tracing. The older 2070 and 1620 incidents lack equivalent snapshots. Three diagnostic messages plus the original error and rebuild messages account for five warning records per failed request. Timeout and first-error safeguards remain in place.

## Single-variable reproduction

We predecoded a fixed synthetic Q55 JPEG, alternating VDEC and CPU planar frames. Frame zero starts the encoder. Forced refreshes every nine frames begin on a CPU frame at index 9. Each run stops at the first error and restores the original modules. The [enabled](hcodec-eio/run8.jsonl.gz) and [reverted](hcodec-eio/run9.jsonl.gz) runs use the same candidate binary and differ only in `forced_idr_floor`.

| Setting | Result |
|---|---|
| Diagnostics at 32, guard off at 32 and reverted to 32 | All three stopped at index 9, 74,354 bytes, MB 0x8024076a |
| Floor 38 | Index 9 timed out at 130,615 bytes |
| 32 with fixed_slice_cfg alone set to 2040 | Index 9 timed out at 74,922 bytes |
| Floor 44, fully verified run | 270 frames, all 29 subsequent refreshes confirmed at 44, mean 15.41 ms, max 17.22 ms |

Two additional attempts stopped during startup at QP 38 and 63,236 bytes before the guard applied. Another encoded all 270 frames but the script lacked the startup QP probe pairing. It is excluded. The final script checks every subsequent forced IDR. Only one of four floor-44 synthetic attempts passed every check. Startup remains unresolved. This does not establish the minimum effective floor.

## Live stability and trade-offs

Phicomm N1, ARM64 Linux 6.18.65-ophub, direct 1080p60 MJPEG 4:2:2, VDEC PSCALE 3 plus two CPU workers, no luma correction, P1 switches off, reused I420 DMA-BUF imports. Requested 3 Mbps, GOP 240, startup protection 38, periodic cap 34, forced cap 32. Under three-plane rate control the new floor overrides a conflicting experimental cap for non-startup forced refreshes, respecting V4L2 QP_MAX. Startup, periodic and P-frame selection logic are unchanged. Refreshes were requested every 90 frames from index 720 through 3600. Receiver and queue events can also request them.

| Arm | Encoded | Forced | Errors | Mean JPEG B | Presented fps | Freezes |
|---|---:|---:|---:|---:|---:|---:|
| Diagnostics 32 A | 3,824 | 34 | 0 | 294,196 | 59.59 | 0 |
| Diagnostics 32 B | 3,818 | 35 | 0 | 293,009 | 59.01 | 1 |
| Guard off 32 | Stopped at 810 | — | 1 | — | — | — |
| Guard on 44 | 3,815 | 34 | 0 | 321,669 | 58.85 | 0 |
| Reverted 32 | Stopped at 1260 | — | 1 | — | — | — |
| 44 repeat A | 3,647 | 64 | 0 | 451,923 | 43.79 | 31 |
| 44 repeat B | 3,748 | 50 | 0 | 391,962 | 50.79 | 16 |

After the first baseline interruption we reversed the order to run 44 first. Reverting to 32 reproduced the fault. Each failure triggered an instance rebuild followed by the external safety stop. Both interruptions count against stability. There is no equal-duration live pair on identical content, so a long-term failure-rate reduction cannot be quantified.

- The two completed diagnostic arms and first 44 arm yielded scheduled IDR luma PSNR of 38.26, 38.29 and 27.96 dB. P1 averaged 23.02, 23.09 and 31.56 ms. Browser timestamps aligned with CPU references decoded from the same JPEG. Scene differences confound the comparison. At 44 all 33 P1s missed 16.67 ms and median dequeue-to-expected-display latency was 103.41 ms.
- The repeat arms requested 66 / 51 refreshes and applied 64 / 50. Three / one scheduled requests missed their intended indices. These arms count only for stability and whole-run playback. Output reached 6.81 / 5.98 Mbps. RTP queue drops reached 674 / 362, while Chrome reported zero network packets lost. Input complexity and extra refreshes varied, preventing attribution of stalls to QP alone.
- All exits passed restoration checks. No CMA allocation failures were added. Stock meson_vdec and 1080p30 were restored and no probes remained. OneKVM 0.2.9 start time and restart count were unchanged. Temporary assets were removed, the candidate was not installed persistently and no live images were saved. Retain diagnostics and investigate startup and send-queue behavior before trading away keyframe detail by default.
