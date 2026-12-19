# 逐帧核对 MJPEG、H.264 与 WebRTC 的画面顺序

[English](UVC-PIXEL-ORDER.md) · [测试源码](uvc-pixel-order-tests.tar.gz) · [两轮复现结果与校验值](uvc-pixel-order.json) · [提前提交候选](UVC-AHEAD.zh-CN.md)

**[编码拥塞时优先保留最新帧](UVC-LATEST.zh-CN.md)** · 默认关闭，含模拟排队时间、输出帧数与缓冲占用对照。

**离线结果**　六组正常测试共 432 帧，回解后全部匹配帧号和时间戳。故意制造的五种错帧全部检出。另取其中一组经本机 WebRTC 重放，接收端的 77 个 H.264 NAL 单元与发送端逐个相同。

本次使用合成图、软件编解码和模拟的 V4L2 设备。没有接触 N1、实际采集卡、OneKVM 或浏览器。测试程序不应部署到设备。

```mermaid
flowchart LR
    A["72 JPEG<br/>Y / U / V frame IDs"] --> B["UVC mock<br/>MMAP or DMA-BUF"]
    B --> C["Rust direct worker<br/>off / 0 / 25 ms"]
    C --> D["libyuv<br/>JPEG → I420"]
    D --> E["Rust DMA buffer leases<br/>four surfaces"]
    E --> F["x264<br/>H.264"]
    F --> G["FFmpeg<br/>pixel checks"]
    F --> H["WebRTC replay<br/>localhost"]
    H --> I["RTP → NAL"]
    I --> G
```

## 为什么还要检查像素

驱动可能按队列顺序填入正确时间戳，某个输出槽里的像素却仍来自旧帧。每张合成的 1920×1080、4:2:2 基线 JPEG 都在亮度 Y 和色度 U、V 上分别写入帧号。每个平面有 8 位编号与 8 位反码，两个色度平面使用不同掩码。FFmpeg 解码 H.264 后分别读取三个平面的色块中心。反码错误、编号与时间戳不一致或任一块距判定阈值小于 20 个灰阶都会失败。编号只验证这些采样区域，不能替代全画面质量测试。

实际运行了候选 Rust 引擎的直采线程、解码任务排序、编码线程、缓冲归还与 H.264 输出。仅在临时测试程序中用链接器替换 ioctl 和 poll。匿名内存文件代替 UVC、VDEC、HCODEC 与 DMA-BUF，libyuv 执行 JPEG 至 I420 解码，x264 以 Baseline、CRF 18、无 B 帧方式编码。每次编码前核对三个平面描述符和有效长度，编码器归还输入后才允许回收输出槽。

## 正常测试

每行输入 72 帧。采集时间戳按 60 Hz 生成。模拟器控制队列就绪顺序，等上一帧的输出槽归还后才交付下一帧像素。此节验证内容、顺序和缓冲生命周期，不能用运行时间推算 N1 性能。

| 模拟输入 | 提前提交 | 最大在途帧 | 提前次数 | 匹配 / 归还 |
|---|---|---:|---:|---:|
| MMAP 复制 | 关闭 | 1 | 0 | 72 / 72 |
| MMAP 复制 | 立即 | 2 | 71 | 72 / 72 |
| MMAP 复制 | 25 ms | 2 | 70 | 72 / 72 |
| 共享输入 | 关闭 | 1 | 0 | 72 / 72 |
| 共享输入 | 立即 | 2 | 71 | 72 / 72 |
| 共享输入 | 25 ms | 2 | 70 | 72 / 72 |

六组引擎输出逐字节一致，关键帧在第 1 和第 61 帧。25 ms 组达到帧数上限后，最后一帧按串行方式排空。门限是提交策略，无法据此推断实际延迟。读数来自测试后端，不能用引擎中的硬件计数器证明运行过真实 VDEC。

## 保持时间戳正确的故障测试

| 注入内容 | 回解后识别结果 |
|---|---|
| 第 13 和第 14 帧互换 | 三个平面均发现 13 → 14 与 14 → 13 |
| 第 13 帧重复第 12 帧 | 三个平面均发现 13 → 12 |
| 仅 Y 沿用上一帧 | 仅 Y 发现 13 → 12 |
| 仅 U 沿用上一帧 | 仅 U 发现 13 → 12 |
| 仅 V 沿用上一帧 | 仅 V 发现 13 → 12 |

所有故障组的帧数、时间戳和归还计数都正确。这些错误由离线验证器检出，运行中的服务没有被加入逐帧 CPU 像素检查。

## WebRTC 回环

将共享输入 25 ms 组的 H.264 文件经引擎 WebRTC 发送器重放给本机 Rust 接收端。双方只使用回环地址。先用一个关键帧预热，随后逐帧发送，每次等收到完整帧再发下一帧。接收端按 90 kHz 时间戳与 RTP 序号核对并重组。72 帧共 239 个 RTP 包，其中 232 个 FU-A 分片包、2 个 STAP-A 聚合包，序号缺口、时间戳错误和发送队列丢帧均为 0。FFmpeg 再次回解，三个平面全部匹配。

发送前 H.264 为 220,626 字节，重组后为 220,629 字节。Annex B 起始码长度可变，比较时逐个去掉起始码，77 个 NAL 的顺序和内容全部一致。回环和引擎测试分两步完成，不代表真实网络吞吐或浏览器呈现。

## 复现

在具备[引擎交叉构建环境](ARCHITECTURE.zh-CN.md)的 Linux 或 WSL 中，从本目录的干净副本开始。需要已缓存 Cargo 依赖、GCC、libclang、libyuv、Python、Pillow、NumPy 和 FFmpeg。验证器支持环境变量 `FFMPEG`，也能使用 `imageio-ffmpeg`。本轮通过 WSL 执行 Rust 和 C，用 Windows Python 生成样本并回解。其他环境的库版本或 CPU 指令集可能改变码流散列。

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
mkdir checks deps
tar xzf ../uvc-pixel-order-tests.tar.gz -C checks
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct.patch uvc-shared-input.patch uvc-ahead.patch; do
    git apply --check --whitespace=error-all "../$p"
    git apply --whitespace=error-all "../$p"
done
# Local Ubuntu amd64 packages, extracted without installation
(cd deps && apt-get download libx264-dev libx264-165 &&
    dpkg-deb -x libx264-dev_*amd64.deb local &&
    dpkg-deb -x libx264-165_*amd64.deb local)
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
python3 -B checks/pixels.py generate samples
bash checks/run.sh samples
bash checks/loop.sh samples
python3 -B checks/pixels.py verify samples
```

示例使用 Ubuntu amd64 的 x264 165 开发包和运行库，仅解包到工作区。已有可用库时可调整 `checks/run.sh` 的 xlib、ylib 和 LIBCLANG_PATH。引擎和离线测试代码沿用 AGPL-3.0-only。包内不含编译好的引擎、第三方库或录像。删除临时测试目录前可保留 `samples/verified.json`。实机仍需使用可辨识的合成图验证固件输出顺序、缓存同步与归还行为，再评估实拍吞吐和 CPU、CMA、带宽。
