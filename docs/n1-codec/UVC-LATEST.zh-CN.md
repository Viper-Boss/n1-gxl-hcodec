# HCODEC 拥塞时只保留最新待编码帧

[English](UVC-LATEST.md) · [候选补丁](uvc-latest.patch) · [测试源码](uvc-latest-tests.tar.gz) · [逐帧记录](uvc-latest-stress.json) · [画面顺序验证](UVC-PIXEL-ORDER.zh-CN.md)

[下一段链路 · H.264 到 WebRTC 的按需分包](RTP-STREAM.zh-CN.md)

**仅离线验证，默认关闭。** 在互动操作中，如果编码器已经落后，优先显示最新画面可以减少等待。代价是跳过一部分中间帧。如果更看重保留中间画面，请保持关闭。原路径在拥塞时也会跳帧。该补丁没有上机，没有更改 OneKVM、3390 控制台、内核或固件。

![软件模拟对照。每组输入 72 帧，分别显示编码前等待 P95、输出帧数和峰值占用槽数。](uvc-latest.svg)

## 数据流与保护

原路径中，HCODEC 处理当前帧时，编码线程的通道能排一张不可替换的帧，主线程还可以暂存另一张。在新路径中，直采解码线程把已经解码的 YUV 帧直接交给编码线程。两者只共享一个可替换的待编码位置，省去主线程的这次转交。

1. 编码器取走的帧一直由编码器持有，直至输入缓冲出队。若发生致命错误，先停止编码器，再释放该帧。
2. 新图到达时只替换尚未被取走的图。在锁外归还旧图的 VDEC 输出槽，计入 `ready_drops`。编码提交计数只在编码线程取到图时增加。此处不会丢弃已编码的 H.264 参考帧。
3. 编码完成通道最多暂存一个结果，主线程每次取一个。输出端阻塞时，编码线程可以等待写入，但会先归还已用完的像素缓冲。正常结束时排空最后一帧，取消时唤醒等待者并断开结果通道，避免退出时相互等待。
4. 新路径把归还槽位时的 `QBUF` 失败传给主线程。即使最后一次归还失败紧邻正常结束，也保留该错误。四个 VDEC 输出槽仍全部分配。减少同时持有的槽数不会自动缩小缓冲池或降低 CMA 分配。

## 对照结果

下表采用共享输入并关闭提前提交，每组输入 72 张 1080p 合成 JPEG。等待从模拟解码图像就绪计至模拟编码器接收它，按已提交帧计算第 95 百分位。跳过的图不进入等待统计，输出数与延迟必须一起看。数值是 WSL 软件测试，不能换算为 N1 的端到端延迟。

| 负载 | 等待 P95，原 → 新 | 编码帧数，原 → 新 | 占用槽峰值，原 → 新 |
|---|---:|---:|---:|
| 30 Hz，逐帧放行 | 0.167 → 0.097 ms | 72 → 72 | 1 → 1 |
| 60 Hz，逐帧放行 | 0.152 → 0.084 ms | 72 → 72 | 1 → 1 |
| 30 Hz，持续慢编码 | 70.755 → 31.242 ms | 60 → 59 | 4 → 3 |
| 60 Hz，持续慢编码 | 55.767 → 15.991 ms | 31 → 30 | 4 → 3 |
| 60 Hz，六帧突发 | 30.810 → 10.332 ms | 36 → 24 | 4 → 3 |

60 Hz 持续慢编码组少输出一帧，H.264 总量却从 112,885 字节微增至 112,898 字节。突发组从 112,330 降到 94,338 字节，同时少输出了 12 帧。这些数字只统计 x264 输出的整段码流，不能据此推算 N1 的网络码率。

- **逐帧放行**每次等上一张图归还再交付下一张。相同标称频率下，所有对照的码流逐字节相同。30 与 60 Hz 为采集时间戳频率。
- **持续慢编码**在交付下一帧像素前额外等待 31.5 或 15 ms，再加软件解码时间。模拟编码器每次占用至少 40 ms。调度、机器负载和编码内容影响具体数值。
- **六帧突发**每组先让编码器占住第 1 帧，再交付余下五帧。原路径保留第 1、2、6 帧，新路径保留第 1、6 帧。原路径多保留一帧，但开始编码第 2 帧时已有四张更新的画面可用。
- **阻塞和退出**暂停读取输出 400 ms 后恢复，最终编码 50 帧、替换 22 帧，最后一帧正确送达。采集、编码和输出管道中断均按预期报错且没有遗留被占用的图像缓冲区。故意让最后一次归还失败的测试只成功归还 71 个槽次，并明确报错。

共 31 个场景。27 个正常完成的场景累计归还 1,944 个槽次，FFmpeg 回解核对 1,371 个输出的时间戳及 Y、U、V 编号。另有 4 个故障场景。记录中的 `samples` 依次为合成帧号、提交时已经就绪的更新画面数和等待微秒。已通过本机与 ARM64 QEMU 各 18 项测试、独立 WebRTC 回环、原队列回归和 8 项新参数拒绝检查。压力测试采用 libyuv、x264 和内存文件模拟设备，未测 N1 实际帧率、CPU、CMA、网络带宽或浏览器表现。

## 复现与后续验收

从本目录的干净副本开始，依赖沿用[画面顺序验证](UVC-PIXEL-ORDER.zh-CN.md)与[构建说明](ARCHITECTURE.zh-CN.md)。需要离线 Cargo 依赖、交叉工具链、QEMU、libclang、libyuv、Python、Pillow、NumPy、FFmpeg。示例将 Ubuntu amd64 的 x264 包解到工作区，已有库可调整 `checks/stress.sh`。回归脚本在临时目录给旧测试补充关闭状态的选项。`checks/stress.sh` 默认在 `../mjpeg-wsl-deps/root/usr/lib/` 下查找 `llvm-21/lib` 与 `x86_64-linux-gnu`。测试和服务代码沿用 AGPL-3.0-only。

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
mkdir checks deps
tar xzf ../uvc-latest-tests.tar.gz -C checks
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct.patch uvc-shared-input.patch uvc-ahead.patch uvc-latest.patch; do
    git apply --check --whitespace=error-all "../$p"
    git apply --whitespace=error-all "../$p"
done
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash checks/regress.sh ..
(cd deps && apt-get download libx264-dev libx264-165 &&
    dpkg-deb -x libx264-dev_*amd64.deb local &&
    dpkg-deb -x libx264-165_*amd64.deb local)
python3 -B checks/verify_stress.py generate samples
bash checks/stress.sh samples
python3 -B checks/verify_stress.py verify samples
```

引擎显式指定 `--uvc-latest` 时启用，限定硬件模式、继承的非阻塞 UVC 描述符、1920×1080、30 或 60 Hz、`--capture-limit=1..1200`。可以单独使用，不要求同时启用共享输入或提前提交。今后实机对照应先固定采集格式、输入路径、编码参数和画面，只切换此选项，比较浏览器呈现延迟、实际帧率、跳帧及资源占用。仍需独占空闲设备、外部超时和恢复检查。
