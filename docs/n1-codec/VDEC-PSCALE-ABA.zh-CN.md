# N1 PSCALE 实机对照记录

[English](VDEC-PSCALE-ABA.md) · [原理与离线复算](VDEC-PSCALE-SHARP.zh-CN.md)

**首次基线后触发保护。** 已恢复原驱动并通过哈希与健康检查。OneKVM 0.2.9 容器和配置未改动。首轮未到模式 3，未测编码速度，无法据此计算提升。

## 设备与原始记录

斐讯 N1，S905D/GXL，AArch64，Linux `6.18.65-ophub`，4 KiB 页，`CONFIG_VIDEO_MESON_VDEC=m`。在设备的临时内存盘中用 Arm GNU 15.3.Rel2（GCC 15.3.1）和运行内核的构建目录编译。MODPOST 通过，模块名、架构、依赖、固件列表和 vermagic 检查通过。缺少 vmlinux，跳过 BTF。没有安装模块或分发二进制。

- 以原实验 MJPEG 补丁为基础，仅叠加 [PSCALE 补丁](vdec-pscale-sharp-luma.patch)。回收线程保持原策略。核对了之前留存的源文件。补丁的 Git 索引改为与实际构建一致的 LF 文件标识 `d437113`，C 源码内容不变。
- 使用[合成图测试包](hcodec-luma-bench.tar.gz)中的 1920×1080、4:2:2 JPEG。Y 参考是压缩前的 Pillow 亮度。全幅 MAE 是亮度绝对误差均值，PSNR 峰值取 255，SSIM 按不重叠的 8×8 窗口平均。U、V 仅比较相同位置的 CPU 与硬解样本，各 33,108 点，没有原始色度真值。
- [首次保护退出](vdec-pscale-aba/initial.jsonl)发生在第一张桌面图之后，1.817 秒内已恢复。重载时 HEVC 邮箱提示与开机原驱动一致。恢复时又记录了 staging 提示和相同的邮箱提示。脚本先前按带时间戳的完整日志行比较，误判成新故障。修正版只对这两条确切且已出现的提示忽略时间戳，其他新告警照常停测。
- 首次模式 0 桌面图对压缩前参考的 Y PSNR 为 30.238 dB，SSIM 为 0.97985。相同输入下 CPU 原始亮度为 38.484 dB 和 0.99694。两条解码路径间的 Y MAE 为 2.178。这里测的是 H.264 编码前的图像。
