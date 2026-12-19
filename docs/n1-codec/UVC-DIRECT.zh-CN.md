# N1 采集卡直连 VDEC 与 HCODEC

[English](UVC-DIRECT.md) · [服务架构](ARCHITECTURE.zh-CN.md) · [直采补丁](uvc-direct.patch) · 2026-12-20

**[UVC 与 VDEC 共用 MJPEG 缓冲区](UVC-SHARED.zh-CN.md)** · 独立引擎实验，默认关闭，仅做了离线验证。

**[3390 采集卡直连开关与界面预览](UVC-CONSOLE.zh-CN.md)** · 默认关闭，仅限 1080p30 硬解。控制台候选已通过本地测试，尚未部署到 N1。

**优先选 1080p30。** 在这台斐讯 N1 上，第二版直采把采集和编解码进程的 CPU 时间降低了 45.8%，进程 PSS 中位数减少 0.98 MiB。另一次同轮 WebRTC 播放中，Chrome 平均呈现 29.99 fps，N1 没有用 CPU 解码任何一帧 JPEG。60 Hz 输入时，纯硬件路径能处理约 37.39 fps。

这是一份独立服务的实验补丁。两轮均已恢复原驱动与 1080p30 MJPEG。OneKVM 0.2.9 的程序、设置和容器未改动，3390 已安装服务仍沿用原来的输入路径。直采要求独占空闲采集卡，不能和 OneKVM 同时取流。

## 一帧怎样走完

```mermaid
flowchart LR
    U["USB 采集卡<br/>MJPEG 4:2:2"] --> M["uvcvideo<br/>2 个 MMAP 缓冲"]
    M -->|"复制压缩 JPEG 一次"| V["GXL VDEC<br/>硬件解码"]
    V -->|"YM12 三平面 DMA-BUF"| H["HCODEC<br/>硬件编码"]
    H -->|"H.264"| R["RTP / SRTP"]
    R --> W["Chrome<br/>WebRTC"]
```

- 对照组由独立 C 进程取帧，经标准输入管道交给 Rust 引擎。直采组让 VDEC 工作线程接管已核验的非阻塞 UVC 描述符，省掉采集进程、管道传输和 JPEG 读取线程。两组均绕过 OneKVM 的 MJPEG 服务，使用相同硬件解码和编码路径。
- 引擎检查采集驱动、分辨率、帧率、缓冲区边界、单调时间戳和基线 JPEG 采样头。CPU 仍要收 USB 数据、检查并复制压缩图像、调度队列和处理网络。VDEC 解码后的 I420 平面通过 DMA-BUF 交给 HCODEC，编码结束后归还缓冲。CPU 无需解码、转换或搬运整张原始图像。
- 第一版等待解码结果才取下一张 JPEG。60 Hz 实拍中，收到 960 帧的同时，UVC 序号另有 235 个缺口。输出 719 帧用了更长时间，实际只有 36.13 fps。第二版先等驱动通过 `DQBUF(OUTPUT)` 归还压缩输入槽，再同时轮询 UVC 和 VDEC 输出。新 JPEG 可替换尚未送入硬件的旧帧，随即归还 UVC 缓冲。驱动持有输入槽时禁止改写。没有额外申请原始图像池。

## 同轮实拍对照

Linux `6.18.65-ophub`、S905D/GXL、ARM64、USB `345f:2109`、1920×1080、目标码率 3000 kbps。每个频率按管道、直采、直采、管道顺序测试，每段接收 240 或 480 帧，约 8 秒。下表合并第二轮同档两段。实拍内容随时间变化，四组平均每张 JPEG 约 219 kB。

| 输入与路径 | 输出 / 接收 | 输出 fps | 采集至 H.264 P50 / P95（ms） | CPU（单核） | PSS（MiB） | 空闲 CMA（MiB） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 Hz 管道 | 480 / 480 | 30.11 | 72.22 / 77.39 | 17.10% | 12.80 | 41.46 |
| 30 Hz 直采 | 480 / 480 | 30.13 | 69.88 / 73.32 | 9.27% | 11.81 | 41.46 |
| 60 Hz 管道 | 590 / 960 | 36.89 | 77.53 / 86.25 | 25.44% | 12.98 | 41.46 |
| 60 Hz 直采 | 599 / 960 | 37.39 | 63.72 / 71.97 | 11.31% | 11.71 | 41.47 |

- 30 Hz 的 P95 延迟缩短 4.07 ms。输出帧间隔 P95 从 37.74 降至 36.12 ms，最长间隔从 48.50 增至 51.00 ms。第一轮也完整输出 480 帧，CPU 从 17.18% 降至 9.29%，PSS 从 12.58 降至 11.81 MiB。
- 第二轮四组均无 UVC 序号缺口、无无效输入。60 Hz 直采主动跳过 361 帧（37.60%），管道跳过 370 帧（38.54%）。直采 CPU 时间降低 55.5%，P95 延迟缩短 14.28 ms，吞吐只增加 0.50 fps。VDEC 工作段平均 26.74 ms，HCODEC 13.40 ms。两级可重叠，解码段仍超出每帧 16.67 ms 的预算。需要更高帧率时可参考[混合解码 30 分钟实测](ADAPTIVE-60.zh-CN.md)，该模式会用 CPU 解码部分 JPEG。
- CPU 用采集工具与引擎的子进程 CPU 秒数之和除以实测墙钟时间，单核为 100%，包含启动与退出。内存为每约 0.5 秒采样的进程 PSS 合计中位数。系统空闲 CMA 基本持平，无法据此推断整机 RAM 同幅下降。差值按未四舍五入的数据计算。
- 时间从 UVC 单调时间戳（截到毫秒）算至本机内存接收器读完一帧 Annex B。输出 fps 用各段首末输出之间的帧间隔总数除以总时长，短窗口略高于 30 属正常波动。对照不含 WebRTC、浏览器或 Python 接收器的 CPU。此处延迟未覆盖 HDMI 信号源和屏幕显示。

## WebRTC 实际播放

同一次驱动会话最后用第二版直采单独播放 1080p30。引擎运行 48.10 秒，接收 1,440 帧，VDEC 解码和 HCODEC 输出均为 1,440 帧。CPU 解码、队列丢弃和编码错误均为 0。VDEC 与 HCODEC 平均每帧分别耗时 26.71 和 13.24 ms。

| 指标 | 实测 |
| --- | --- |
| Chrome 159，1920×1080 H.264 | 首末有效统计相隔 41.55 秒，解码与呈现计数均从 6 到 1,252，平均 29.99 fps |
| 观看端质量 | 累计丢帧、丢包和冻结均为 0。接收净载荷 2.45 Mbps |
| 观看端耗时 | 平均解码 0.33 ms，抖动缓冲 25.03 ms，接收端处理 25.39 ms，各项有重叠 |
| N1 直采引擎含 WebRTC | 单核 CPU 18.58%，PSS 中位数 23.68 MiB，最高采样温度 46°C |
| 同一批 1,440 帧 | MJPEG 315,467,117 字节（52.47 Mbps），H.264 14,600,008 字节（2.43 Mbps），净载荷减少 95.37% |

浏览器在引擎启动后建立连接，最后一次发送统计为 1,257 帧，RTP 队列丢弃为 0。发送端、编码器和浏览器的起止时刻不同。呈现计数取自 `requestVideoFrameCallback` 的 `presentedFrames`。本次未测屏幕到屏幕延迟、浏览器是否硬解 H.264 或最终画质。带宽降幅来自格式转换，USB 侧仍传 MJPEG，未计入网络协议开销。此组没有 WebRTC 管道对照，不能套用前面 45.8% 的降幅。短测只证明当前场景可用。

## 复核与回滚

[引擎源码包](n1-codec-source.tar.gz) · [第二版补丁](uvc-direct.patch) · [对照工具、第一版补丁与分析脚本](uvc-direct-bench.tar.gz) · [第一轮数字](uvc-direct-v1.jsonl.gz) · [第二轮数字](uvc-direct-v2.jsonl.gz)

下载以上文件，在新目录中执行。前四条命令只做离线分析。补丁应用于干净源码，勿叠加混合解码候选。测试使用的引擎和补丁还原的 Rust 文件逐字节一致。用户态引擎沿用 AGPL-3.0-only，内核驱动沿用 GPL-2.0。

```sh
mkdir bench service
# Python 3.11+
tar -xzf uvc-direct-bench.tar.gz -C bench
python3 --version
python3 bench/compare_direct.py uvc-direct-v1.jsonl.gz uvc-direct-v2.jsonl.gz

tar -xzf n1-codec-source.tar.gz -C service
cd service
git apply --check ../uvc-direct.patch
git apply ../uvc-direct.patch
cp ../bench/build-engine.sh ../bench/uvc-pipe.c .
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -static -o uvc-pipe uvc-pipe.c
```

在[交叉编译环境](ARCHITECTURE.zh-CN.md)中核对脚本里的依赖路径。两版均通过 11 项原生测试、单独的 WebRTC 回环、11 项 ARM64 QEMU 测试和 ARM64 静态构建。第一版需另解压干净源码，用工具包中的 `first-version.patch`。引擎调用示例中的设备参数均为父进程预先打开并继承的文件描述符。

```sh
./n1-codec-engine-arm64 "fd:$DEC" "fd:$ENC" 1920 1080 30 3000 \
  --mode=hardware --jpeg-bt601-full-range --uvc="fd:$UVC" --capture-limit=240
```

仅直采硬件模式接受 `--uvc`，引擎只读现有格式和帧率。省略该参数沿用标准输入。省略帧数上限时须由外层控制进程管理停止与回滚。WebRTC 可添加 `--webrtc-socket=PATH`。

**实机风险。** 仅限有独占权限、已核验模块和固件、可恢复的空闲实验机。工具依赖对应的已安装 broker、路径和设备编号。临时切换共享驱动可能断线或卡死，勿在生产机直接执行。不要跳过校验。两轮均在持有硬件锁时切换模块，子进程降权，结束时卸载候选并恢复原模块和采集参数。

- 第一轮将 `first_run.py` 作为 `run_sources.py`。第二轮使用工具包中的 `run_sources.py`、`rtc.py`、`viewer.html`。各轮在独立临时目录放入对应的引擎与 `uvc-pipe`。以 `python3 -EB run_sources.py ENGINE_SHA256 BROKER_SHA256 UVC_SHA256` 依次传入独立核验过的文件哈希。第二轮末尾追加一次性 40 位随机十六进制串，通过 SSH 仅在回环转发 `-L 127.0.0.1:29847:127.0.0.1:29847`，在 Windows 用标准输入给 `python -B receiver.py` 传入同一串。信令走回环，WebRTC 媒体走局域网。
- 临时 systemd 单元设置 `LimitCORE=0`、`TimeoutStopSec=18s`，两轮运行上限分别 115、158 秒。核对 `BENCH_BASELINE_RESTORED`、驱动哈希、1920×1080 MJPEG 30 fps、OneKVM 容器身份、重启计数、健康状态与独立服务。两次结束均通过，临时文件和浏览器配置已清理。公开数据仅含性能数字与记录类型，未保存实拍画面。
