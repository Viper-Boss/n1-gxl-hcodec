# N1 PSCALE device comparison

[中文](VDEC-PSCALE-ABA.zh-CN.md) · [Design and offline replay](VDEC-PSCALE-SHARP.md)

**Protective stop after the first baseline.** Restored the stock driver and verified hashes and health. The OneKVM 0.2.9 container and settings were unchanged. This attempt did not reach mode 3 or encoding, so it provides no performance delta.

## Device and primary records

Phicomm N1, S905D/GXL, AArch64, Linux `6.18.65-ophub`, 4 KiB pages, `CONFIG_VIDEO_MESON_VDEC=m`. Built on the device in tmpfs using Arm GNU 15.3.Rel2 (GCC 15.3.1) and the running kernel's build directory. MODPOST, module name, architecture, dependencies, firmware list and vermagic checks passed. BTF was skipped without vmlinux. No module installation or binary distribution.

- Applied only the [PSCALE patch](vdec-pscale-sharp-luma.patch) over the experimental MJPEG base with stock recycling. Checked the archived source set. Corrected the patch's Git index to the LF blob `d437113` used by Kbuild. The C source is unchanged.
- The [synthetic benchmark archive](hcodec-luma-bench.tar.gz) provides 1920×1080 4:2:2 JPEGs. The reference is pre-JPEG Pillow luma. Y MAE is full-plane mean absolute error, PSNR uses a peak of 255 and SSIM averages non-overlapping 8×8 windows. U and V compare CPU and hardware at 33,108 matching locations per plane without a pre-JPEG chroma reference.
- [Initial protective stop](vdec-pscale-aba/initial.jsonl) after the first desktop image, with restoration in 1.817 seconds. The HEVC mailbox notice matched the stock driver's boot log. Reloading stock also emitted the staging notice and repeated the mailbox notice. Comparing timestamped lines made an existing notice look new. The revised guard ignores timestamps only for those two exact messages when already present. Other new warnings still trigger a stop.
- Initial mode 0 desktop Y PSNR against the reference was 30.238 dB and SSIM was 0.97985. Uncorrected CPU luma scored 38.484 dB and 0.99694 on the same input. Y MAE between decoders was 2.178. These metrics describe images before H.264 encoding.
