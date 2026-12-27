# 斐讯 N1 H.264 硬件编码驱动

[VB2 完成通知和软解就绪观察](docs/n1-codec/HCODEC-HANDBACK.zh-CN.md)

[QBUF 分段与事件让行](docs/n1-codec/HCODEC-EVENT.zh-CN.md)

[P1 保护、自适应让行与 OUTPUT 出队实测](docs/n1-codec/HCODEC-PHASE.zh-CN.md)

[软解让行、后台任务竞争和编码尾部实测](docs/n1-codec/HCODEC-YIELD.zh-CN.md)

[CPU 竞争、中断占用与自适应刷新压力测试](docs/n1-codec/HCODEC-PRESSURE.zh-CN.md)

[全 P 帧跟踪与内核唤醒、epoll、调度时间片实测](docs/n1-codec/HCODEC-NOTIFY.zh-CN.md)

[D 档 CMA 回收与全 P 帧超时实测](docs/n1-codec/HCODEC-CMA.zh-CN.md)

[从硬件中断到编码线程唤醒，N1 工作队列与 CPU 亲和性实测](docs/n1-codec/HCODEC-WAKE.zh-CN.md)

[P1 编码尾延迟、关键帧分批发送与 Chrome 呈现实测](docs/n1-codec/HCODEC-PACE.zh-CN.md)

[IDR 前瞻预算和 P1 量化过渡实测](docs/n1-codec/HCODEC-LOOK.zh-CN.md)

[宏块码控、静态重复编码与文字锐度实测](docs/n1-codec/HCODEC-MB.zh-CN.md)

[3 Mbps 超支、播放延迟与 CMA 实测](docs/n1-codec/HCODEC-RATE.zh-CN.md)

[顶部白条定位与 QP 50 保护](docs/n1-codec/HCODEC-EDGE16.zh-CN.md) · 双 ME 320，逐帧对比本地重建与输出码流。

[普通 P 帧五档扫描与顶边白条定位](docs/n1-codec/HCODEC-ORDINARY-SWEEP.zh-CN.md) · P1 固定 320，逐帧核对 P1～P60 画质与 Chrome 实播表现。

[ME 320 扩展到普通 P 帧实测](docs/n1-codec/HCODEC-ALLP320.zh-CN.md) · 相同复杂输入下比较编码耗时、文字锐度和 Chrome 呈现。

[ME 320 复杂画面实测](docs/n1-codec/HCODEC-TAIL320.zh-CN.md) · 分解 DQBUF、工作线程等待和 RTP 写包，比较 P1 与普通 P 帧。

[P1 高阈值与线程调度实测](docs/n1-codec/HCODEC-ME-SCHED.zh-CN.md) · 固定 vmalloc 和 8 帧队列，比较 ME 160–320、绑核与普通优先级。

[ME 160 码流复制与 RTP 冻结实测](docs/n1-codec/HCODEC-EGRESS.zh-CN.md) · CAPTURE 改用 vmalloc 后，P1 用户态复制均值从 2.90 降至 0.25 ms。

[P1 运动估计阈值扫描](docs/n1-codec/HCODEC-ME-SWEEP.zh-CN.md) · 阈值 160 实拍硬件段平均 15.48 ms，整帧 18.28 ms，仍超出 60 fps 预算。

[HCODEC 宏块进度与运动估计实测](docs/n1-codec/HCODEC-INSIDE.zh-CN.md) · 采样对照中 P1 命令至中断缩短 7.07 ms，仍超出 60 fps 预算。

[强制 IDR 五档 QP 与 P1 过渡实测](docs/n1-codec/HCODEC-QP-SWEEP.zh-CN.md) · 固定故障样本最低通过档为 QP 40，附逐帧复核和浏览器画质。

[自适应 IDR 保护与限次重试](docs/n1-codec/HCODEC-ADAPTIVE-IDR.zh-CN.md) · 实拍 10 次停转均恢复，普通画面保留 QP 32。P1 仍超预算，默认关闭。

[强制 IDR 超时诊断与保护候选](docs/n1-codec/HCODEC-EIO.zh-CN.md) · 两次实拍停在状态 5。QP 44 规避了复现故障，画质和播放仍有代价，默认关闭。

[P1 运动估计、宏块与 Skip 对照](docs/n1-codec/HCODEC-ME.zh-CN.md) · 联用平均 22.36 → 19.63 ms，仍未达到 16.67 ms。实验参数默认关闭。

[强制 IDR 上限 34 → 32](docs/n1-codec/HCODEC-FORCE32.zh-CN.md) · P1 峰值降到 26.53 ms，33 次仍全部超时。关键帧亮度 PSNR 提升 1.68 dB，CMA 分配失败 0 次。

[强制 IDR 上限实测](docs/n1-codec/HCODEC-FORCED.zh-CN.md) · 33 次定点刷新后，首张 P 帧平均快 30.7%，仍全部超时。关键帧更清晰，整体延迟上升。

[周期关键帧画质和按需刷新](docs/n1-codec/HCODEC-IDR.zh-CN.md) · 独立引擎实测 59.61 fps，浏览器接收码率下降 28.7%。P1 仍超时，候选默认关闭。

[首张 P 帧 QP 过渡实测](docs/n1-codec/HCODEC-P1.zh-CN.md) · 保持关闭。首张 P 帧输出缩小 65.7%，第二张 P 帧 62 次全部超时，浏览器延迟中位数增加 26.80 ms。

[1080p60 采集卡与 WebRTC 实测](docs/n1-codec/VDEC-PSCALE-LIVE.zh-CN.md) · 模式 3 配合 CPU 原始软解，浏览器呈现 59.43 fps，抽样亮度 PSNR 提高 10.09 dB。接收码率和延迟上升，周期关键帧后的首张 P 帧全部超时。

[English](N1.md) · [独立控制台、原理图和实测](docs/n1-codec/ARCHITECTURE.zh-CN.md) · [下载预览版](https://github.com/Viper-Boss/n1-gxl-hcodec/releases/tag/v0.1.0-n1)

本项目将 [devkeviny/meson-gxl-codecs](https://github.com/devkeviny/meson-gxl-codecs) 的 HCODEC 编码驱动适配到斐讯 N1（Amlogic S905D/GXL，ARM64）。模块 `amvenc_avc.ko` 通过 V4L2 M2M 接收 NV12 图像并输出 H.264。实测环境为 Armbian `26.11.4`、Linux `6.18.65-ophub` 和 One-KVM `0.2.9`。

## N1 独立转码实测

原版 OneKVM 输出纯 MJPEG，独立服务用 GXL VDEC 硬解，通过 DMA-BUF 把 I420 帧交给 HCODEC 硬编，再通过 WebRTC 播放 H.264。

**[3390 采集卡直连开关与界面预览](docs/n1-codec/UVC-CONSOLE.zh-CN.md)** · 默认关闭，仅限 1080p30 硬解。合并版 `ea3fae1` 已在一台 N1 上通过空闲检查，实机取流仍待验证。

[混合解码锐度实验与编码等待分析](docs/n1-codec/VDEC-PSCALE-SHARP.zh-CN.md) · [PSCALE 实测 · 桌面亮度 PSNR 提升 8.21 dB，未校正交替编码耗时下降 12.09%](docs/n1-codec/VDEC-PSCALE-ABA.zh-CN.md) · 默认关闭。

[直采合并补丁、HCODEC 固定索引与对照结果](docs/n1-codec/UVC-IMPORTS.zh-CN.md)

[无人观看时减少直采编解码 · 默认关闭](docs/n1-codec/UVC-VIEWER.zh-CN.md)

[HCODEC 紧凑工作区候选与离线测试（20 → 17 MiB，默认关闭）](docs/n1-codec/HCODEC-WORKSPACE.zh-CN.md)

| 测试 | 结果 |
| --- | --- |
| 1080p30 纯硬件直采候选 | [采集卡直连 VDEC 与 HCODEC](docs/n1-codec/UVC-DIRECT.zh-CN.md)。本机管道对照中进程 CPU 时间降低 **45.8%**，PSS 减少 0.98 MiB。另测 Chrome 呈现 **29.99 fps**。60 Hz 输入时硬件输出 37.39 fps。 |
| 1080p30 硬解与硬编 | Chrome 已实拍播放。约 105 秒的发送采样中，编码平均 29.94 fps，发送平均 29.82 fps。 |
| 1080p30 软硬解对照 | OneKVM 与独立服务合计 CPU 开销下降 55.3%。MJPEG 输入净载荷平均 56.51 Mbps，H.264 输出平均 3.52 Mbps。 |
| 1080p60 MJPEG 输入 | 早期 OneKVM MJPEG 混合档两轮 H.264 输出均值分别为 40.39 和 39.64 fps。 |
| 1080p60 独立直采，edge4 候选 | [30 分钟 WebRTC 实拍与曲线](docs/n1-codec/ADAPTIVE-60.zh-CN.md)。Chrome 平均呈现 **57.22 fps**，后 20 分钟 59.81 fps。低于 45 fps 的编码区间约 230 秒，未达到全程稳定 60 fps。 |
| 内存 | 混合档候选的 1080p 软解缓冲分配请求减少 2.99 MiB。整机物理内存降幅仍待实测。 |

[控制台截图、原理与完整实测数据](docs/n1-codec/ARCHITECTURE.zh-CN.md) · [Architecture and measurements in English](docs/n1-codec/ARCHITECTURE.md)

![独立控制台、采集与编解码链路](docs/n1-codec/pipeline.svg)

## 分辨率、码率和采集链路

| 环节 | 当前能力 |
| --- | --- |
| Mac mini HDMI 信号源 | 驱动安装在 N1 上，Mac 使用 macOS 的显示输出。指定的 M6 机型与采集卡组合尚未单独验证。 |
| USB 采集卡 `345f:2109` | N1 上枚举到 USB 2.0（480 Mb/s）。1080p 的 MJPEG 模式可选 30 或 60 fps，同分辨率 YUYV 最高 10 fps。 |
| N1 HCODEC 驱动 | V4L2 枚举 `64×64` 至 `1920×1088`，1080p 输出已通过短测。H.264 码率请求范围 `0.1–40 Mbps`，默认 `4 Mbps`，为 VBR 目标值。 |
| One-KVM `0.2.9` | WebRTC 网页档位为速度 `1 Mbps`、均衡 `4 Mbps`、画质 `8 Mbps`。这些是设置目标，实际码率随画面和编码器而变。 [One-KVM 码率档位源码](https://github.com/mofeng-git/One-KVM/blob/v261101/src/config/schema/common.rs) |

首次联调可设 Mac 输出 `1920×1080`、SDR。使用独立控制台时，在 OneKVM 保留纯 MJPEG 1080p30，在独立控制台选择硬件解码并连接 WebRTC 播放。单独验证编码驱动与 OneKVM 原生 WebRTC 时，在 OneKVM 选择 `H.264 / WebRTC`、`V4L2 M2M` 和均衡档。采集卡的 1080p60 是 USB 采集模式，实际网页串流帧率取决于编解码吞吐和播放链路。`40 Mbps` 是驱动接受的码率上限，该码率下的持续串流待验证。

## 下载或编译

预览版的 `.ko` 使用 `linux-headers-ophub` 软件包 `6.18.65-1-ophub` 和与运行内核相同的 Arm GNU Toolchain 15.3.Rel2 编译。下载后可运行 `sha256sum -c SHA256SUMS`。其他内核版本请使用与运行内核匹配的头文件和 `Module.symvers` 重新编译。

```sh
git clone https://github.com/Viper-Boss/n1-gxl-hcodec.git
cd n1-gxl-hcodec
kdir=$(readlink -f "/lib/modules/$(uname -r)/build")
test -s "$kdir/Module.symvers" &&
test "$(cat "$kdir/include/config/kernel.release")" = "$(uname -r)" &&
make -C "$kdir" M="$PWD/venc-h264" modules

modinfo -F vermagic venc-h264/amvenc_avc.ko
modinfo -F import_ns venc-h264/amvenc_avc.ko
```

`vermagic` 中的内核版本和架构应与目标机一致，`import_ns` 应为 `DMA_BUF`。如需复用同版本的编译工具链，在 `make` 命令中添加 `CROSS_COMPILE=/path/to/toolchain/bin/aarch64-none-linux-gnu-`。适配补丁只调整 `DMA_BUF` 命名空间的声明，实测使用 N1 原有的设备树。 [ophub 内核构建记录](https://github.com/ophub/kernel/actions/runs/46424398339/job/141867606345)

## 准备固件并临时加载

在维护窗口做首次测试。上游曾在 S905W 上记录编码卡死和意外重启。编码器与 Meson 硬件解码器共享 DOS 资源，首次验证时先停止硬件解码。 [上游测试记录](TESTING.md)

固件由上游脚本单独获取。执行安装命令前，若目标路径已有固件，先备份并核对其哈希。

```sh
(
  set -e
  python3 firmware/get-firmware.py --dest ./firmware-staging
  firmware=firmware-staging/meson/venc/gxl_h264_enc.bin
  target=/lib/firmware/meson/venc/gxl_h264_enc.bin
  checksum=edc596f81d0ff334595ed84172c5cce92769d0572999f1f735c0ef6269a909f6
  printf '%s  %s\n' "$checksum" "$firmware" | sha256sum -c -
  if sudo test -e "$target" || sudo test -L "$target"; then
    printf '%s  %s\n' "$checksum" "$target" | sudo sha256sum -c -
  else
    sudo install -D -m 0644 "$firmware" "$target"
  fi
)
```

固件校验通过后，再加载模块。使用预编译模块时，把 `insmod` 后的路径改为下载的 `.ko` 路径。

```sh
sudo modprobe -a v4l2_mem2mem videobuf2_dma_contig
sudo insmod ./venc-h264/amvenc_avc.ko
v4l2-ctl --list-devices
```

`v4l2-ctl` 应列出 `meson-venc-h264`，其 Output 队列接收 NV12，Capture 队列输出 H.264。首次测试可先使用软件生成的 720p NV12 画面。

```sh
timeout 30 ffmpeg -hide_banner -f lavfi -i testsrc2=size=1280x720:rate=30 \
  -vf format=nv12 -frames:v 60 -c:v h264_v4l2m2m -f h264 /tmp/n1-smoke.h264
ffprobe -v error -count_frames -select_streams v:0 \
  -show_entries stream=codec_name,width,height,nb_read_frames /tmp/n1-smoke.h264
```

直接用 `v4l2-ctl` 送入 1920×1080 单平面 NV12 时，在 UV 数据末尾补齐，使每帧占 `3133440` 字节。测试结束并关闭编码会话后，可运行 `sudo rmmod amvenc_avc` 卸载。临时加载只在本次开机有效。

## 接入 One-KVM 0.2.9

在 One-KVM 进程或容器的环境变量中设置 `ONE_KVM_V4L2M2M_ALLOW=1`，并让 One-KVM 能访问编码器的 `/dev/videoN` 节点。隔离容器实测将编码节点映射到 `/dev/video10`，以匹配 One-KVM 的初筛路径。初筛也可能打开现有解码节点，验收时请确认日志显示 `h264_v4l2m2m` 实际产出测试帧，且登录后查询 `/api/stream/codecs` 时，H.264 条目报告 `hardware: true` 和 `V4L2 M2M`。 [One-KVM 探测源码](https://github.com/mofeng-git/One-KVM/blob/v261101/libs/hwcodec/cpp/common/platform/linux/linux.cpp#L112)

## 实机结果

| 测试 | 结果 |
| --- | --- |
| 匹配头文件和 GCC 的模块编译 | 编译及 `modpost` 通过 |
| 320×240 编码 | 离线解码 6/6 帧 |
| 1280×720 编码 | 离线解码 60/60 帧 |
| 1920×1080 编码 | 离线解码 150/150 帧 |
| 采集卡 `345f:2109` 到 N1 | 采集 8 帧 1080p MJPEG，在 N1 转成 NV12 后，硬件输出 8 帧 H.264 |
| One-KVM 0.2.9 | `h264_v4l2m2m` 首次探测成功输出测试帧 |

以上是单台 N1 的短测。采集卡未提供 HDMI 源设备的身份，Mac mini M6 到浏览器的端到端串流、长时间串流、硬件编解码并发和重启后自动加载仍待验证。驱动源码保留上游 [GPL-2.0 许可证](LICENSE) 和版权声明。
