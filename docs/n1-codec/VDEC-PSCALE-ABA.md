# N1 hardware comparison · VDEC detail and H.264 encoding

[1080p60 live capture and WebRTC](VDEC-PSCALE-LIVE.md) · Mode 3 with raw CPU output presented 59.43 fps and gained 10.09 dB in sampled luma PSNR. Receive bitrate and latency rose. Every first P after a periodic IDR exceeded budget.

[中文](VDEC-PSCALE-ABA.zh-CN.md) · [Design and historical replay](VDEC-PSCALE-SHARP.md) · [Per-frame records](vdec-pscale-aba/result.jsonl) · [Phase summaries](vdec-pscale-aba/summary.json) · 2026-12-26

**Mode 3 raised decoded luma PSNR by 8.21 dB on the desktop and 4.81 dB on dense texture.** When alternating VDEC and uncorrected CPU frames, HCODEC saved 2.17 and 2.84 ms per frame respectively. Neither scene met a consistent 60 fps time budget. Keep mode 0 as the default and pair mode 3 with uncorrected CPU frames in a future live hybrid comparison.

![Decoded luma PSNR and alternating-source encode time](vdec-pscale-aba/comparison.svg)

One Phicomm N1 completed **0 → 3 → 0** in 60.907 seconds including restoration checks. The transient service lasted 62.120 seconds. Sampled temperatures ranged from 40 to 43°C. The original decoder was restored, hashes and formats matched, and the temporary encoder was unloaded. Only previously identified boot notices recurred. OneKVM 0.2.9 remained healthy with unchanged container ID, start time and restart count. The console and hardware broker remained active. Temporary probes and tmpfs files were removed. No camera frames were read. There were no OneKVM changes, reboot or permanent driver replacement.

## Decoded image quality

Mode 0 uses the original table. Mode 3 changes the first two coefficient words from `0x20402000` to `0x017e0100` and preserves the other 31. Both mode 0 passes produced identical quality statistics and sampled differences. Values below compare each decoded synthetic image to pre-JPEG luma. Higher is better.

| 1080p 4:2:2 input | Mode 0 PSNR / SSIM | Mode 3 PSNR / SSIM | Raw CPU PSNR / SSIM |
| --- | ---: | ---: | ---: |
| Desktop Q80 | 30.238 / 0.97985 | **38.446 / 0.99694** | 38.484 / 0.99694 |
| Dense texture Q55 | 25.053 / 0.93698 | **29.866 / 0.98445** | 29.780 / 0.98457 |

Mean absolute error (MAE) between decoders also fell. Full-plane luma error dropped by 93.45% on the desktop and 91.71% on texture. The sampled U/V results indicate closer agreement between paths. Final H.264 reconstruction, perceived color edge quality and browser output were outside this test.

| Scene | Full Y, 0 → 3 | Sampled U, 0 → 3 | Sampled V, 0 → 3 |
| --- | ---: | ---: | ---: |
| Desktop | 2.178 → 0.143 | 0.675 → 0.613 | 0.407 → 0.373 |
| Texture | 6.094 → 0.505 | 2.080 → 0.351 | 2.571 → 0.682 |

## Encode time and payload

The main comparison predecoded the same JPEG once per path and strictly alternated VDEC and uncorrected CPU frames. For each scene, mode 0 pools 192 P frames across both controls and mode 3 contributes 96. Percentage changes use the pooled control mean. P95 uses nearest rank. Times cover the encoder call only and exclude decoding, network and presentation.

| Scene | First 0 / 3 / last 0 means, ms | Pooled 0 → 3, ms | Time change | P95, ms | Frames ≤16.67 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Desktop | 17.978 / 15.769 / 17.895 | 17.937 → 15.769 | **−12.09%** | 19.039 → 17.993 | 3/192 → 63/96 |
| Texture | 25.405 / 22.579 / 25.425 | 25.415 → 22.579 | **−11.16%** | 27.416 → 25.155 | 0/192 → 0/96 |

The desktop mean fell below 16 ms, but 33 of 96 frames still exceeded the 60 fps budget. No texture frame met it. First and last control means differed by only 0.084 and 0.020 ms respectively. One brief trial cannot establish sustained performance with motion.

| Scene | VDEC-source encode, ms | CPU-source encode, ms | Submit, ms | Command to IRQ, ms | Mean P-frame bytes | Mean QP argument |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop | 17.760 → 15.688 | 18.114 → 15.850 | 0.395 → 0.482 | 16.504 → 14.418 | 11,503 → 3,596 (−68.74%) | 40.04 → 27.50 |
| Texture | 26.104 → 22.588 | 24.725 → 22.571 | 0.420 → 0.478 | 23.308 → 20.998 | 31,520 → 6,431 (−79.60%) | 43.58 → 29.08 |

The largest savings were between hardware command and IRQ. Submission grew slightly. Both sources encoded faster, consistent with less work when successive frames agree. The test did not count motion search operations. Rate control adjusted QP dynamically and contributed to the observed results. The payload figures cover P frames of repeated static images and cannot predict network bandwidth savings.

## Comparison with existing strategies

| Encoder call only, ms/frame | Desktop | Texture |
| --- | ---: | ---: |
| Repeated VDEC input, mode 0 → 3 | 15.002 → 15.652 | 18.380 → 18.679 |
| Alternating with fixed CPU correction kept on, mode 0 → 3 | 15.321 → 18.537 | 23.386 → 24.910 |
| Mode 0 with fixed correction → mode 3 with correction off | 15.321 → 15.769 | 23.386 → 22.579 |

**The baseline matters.** Compared with the old fixed correction, the new pairing took 0.45 ms longer on the desktop and saved 0.81 ms on texture. P frames were 13.17% and 35.87% smaller. Keeping the fixed blur on in mode 3 increased the mismatch. Encoding repeated VDEC frames took slightly longer. There is no evidence here of faster hardware-only decoding. Adaptive edge4, CPU utilization, memory and full WebRTC playback were not retested.

## Replay and limits

All three phases used one candidate binary with different load parameters. Each scene ran V, VC and VC with fixed correction, then the reverse order. V repeats a VDEC frame. VC alternates predecoded VDEC and libyuv frames. Each run discarded the first eight of 56 frames, leaving 1,728 timed P frames across 36 runs. All have userspace times and sizes. Kernel command and IRQ events paired for 1,725 frames, including all 576 in the main comparison. The request was 60 fps, 3 Mbps and GOP 60. This was a static test without 60 fps capture.

```sh
cd docs/n1-codec/vdec-pscale-aba
python3 -B summarize.py result.jsonl | diff -u summary.json -
python3 -B test_results.py
python3 -B chart.py
```

These commands only replay data and generate figures. The [device runner](vdec-pscale-aba/run_aba.py) relies on hash-pinned tools, firmware and modules, an exclusive lock and a timer. Phases 0, 1 and 2 correspond to modes 0, 3 and 0. Timing arrays use nanoseconds. Sizes are bytes. Quality tuples contain sum of absolute errors, signed error sum, squared error sum and SSIM. The earlier protective stop is retained for audit and excluded from all comparisons.

## Device and primary records

Phicomm N1, S905D/GXL, AArch64, Linux `6.18.65-ophub`, 4 KiB pages, `CONFIG_VIDEO_MESON_VDEC=m`. Built on the device in tmpfs using Arm GNU 15.3.Rel2 (GCC 15.3.1) and the running kernel's build directory. MODPOST, module name, architecture, dependencies, firmware list and vermagic checks passed. BTF was skipped without vmlinux. No module installation or binary distribution.

- Applied only the [PSCALE patch](vdec-pscale-sharp-luma.patch) over the experimental MJPEG base with stock recycling. Checked the archived source set. Corrected the patch's Git index to the LF blob `d437113` used by Kbuild. The C source is unchanged.
- The [synthetic benchmark archive](hcodec-luma-bench.tar.gz) provides 1920×1080 4:2:2 JPEGs. The reference is pre-JPEG Pillow luma. Y MAE is full-plane mean absolute error, PSNR uses a peak of 255 and SSIM averages non-overlapping 8×8 windows. U and V compare CPU and hardware at 33,108 matching locations per plane without a pre-JPEG chroma reference.
- [Initial protective stop](vdec-pscale-aba/initial.jsonl) after the first desktop image, with restoration in 1.817 seconds. The HEVC mailbox notice matched the stock driver's boot log. Reloading stock also emitted the staging notice and repeated the mailbox notice. Comparing timestamped lines made an existing notice look new. The revised guard ignores timestamps only for those two exact messages when already present. Other new warnings still trigger a stop.
- Initial mode 0 desktop Y PSNR against the reference was 30.238 dB and SSIM was 0.97985. Uncorrected CPU luma scored 38.484 dB and 0.99694 on the same input. Y MAE between decoders was 2.178. These metrics describe images before H.264 encoding.
