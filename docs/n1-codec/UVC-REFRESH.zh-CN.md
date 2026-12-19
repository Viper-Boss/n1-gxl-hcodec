# 按需请求 H.264 关键帧，减少定期刷新开销

[English](UVC-REFRESH.md) · [候选补丁](uvc-refresh.patch) · [测试源码](uvc-refresh-tests.tar.gz) · [数据与校验值](uvc-refresh.json) · [按需 RTP 分包](RTP-STREAM.zh-CN.md)

**独立引擎实验，默认关闭。** 新增从 WebRTC 接收端回到编码线程的关键帧请求通路。在相同 240 帧合成画面下，把定期关键帧间隔从一秒延长至两秒，x264 的 H.264 字节数在 30 和 60 Hz 两档分别降低 35.17% 和 15.84%。这是软件模拟结果，未连接 N1，未修改 OneKVM、3390、内核或固件。

## 实机依据和局限

重新统计[第二版直采历史数据](uvc-direct-v2.jsonl.gz)，只取直采输出到本机的两轮记录。30 Hz 共 480 帧，16 个关键帧占 907,496 / 4,552,597 字节（19.93%）。60 Hz 共 599 帧，10 个关键帧占 429,474 / 3,489,798 字节（12.31%）。这些占比已经低于本次软件合成样本的节省比例，不能套用模拟降幅。减少 IDR 后仍要编码相应的 P 帧。[三平面驱动](n1-gxl-h264-planar-input-experimental.patch)也会按 GOP 调整每帧预算。

## 请求路径

```mermaid
sequenceDiagram
    participant R as WebRTC 接收端
    participant T as 发送线程
    participant E as 编码线程
    participant H as HCODEC
    R->>T: 新连接等待首帧，或通过 RTCP 发送 PLI
    T->>T: 核对当前会话和媒体 SSRC，合并请求
    T->>E: 通知下一次编码前检查
    E->>H: V4L2 强制关键帧
    H-->>E: 带关键帧标记的 H.264
    E-->>T: 交付新画面
    T-->>R: SPS / PPS 和 IDR 分片
```

- 省略新选项保持原行为。指定 `--uvc-gop-sec=1` 开启请求，`--uvc-gop-sec=2` 还延长定期刷新间隔。传给驱动的是标称帧率乘以秒数，按编码帧计数。若 60 Hz 输入仅输出 37 fps，120 帧约需 3.24 秒。新选项限硬件模式、继承的非阻塞 UVC 描述符、1920×1080、30 或 60 Hz、`--capture-limit=1..1200`。WebRTC 反馈需要使用独立引擎的套接字输出。
- 新连接缺少关键帧、发送队列溢出、分包或写入失败都可以发起请求。接收端的画面丢失指示（PLI）只对当前连接和匹配的媒体流有效。编码器以一个待处理标记合并请求。第一次额外请求可立即执行，第二次至少间隔 120 ms，后续至少间隔 500 ms。启动和硬件故障恢复不受该限制。
- 若驱动成功出队但没有按要求标记关键帧，候选会退出。结束日志 `GOP` 依次给出周期帧数、合并前传给编码线程的请求次数和由此触发的强制次数。它们不等同于收到的 PLI 包数。

## 带宽和亮度

每档回放相同的 240 张 1080p 4:2:2 JPEG。比较省略参数、一秒、两秒共六组。所有组都经过模拟 UVC、共享输入、libyuv、共享解码平面、x264 和独立 FFmpeg 回解。1,440 帧的时间戳和 Y/U/V 编号全部正确。省略参数和一秒组的封装输出逐字节相同。

| 标称频率 | 一秒 → 两秒 GOP | IDR 数 | H.264 字节 | 降幅 | 亮度 PSNR |
|---|---|---|---|---:|---|
| 30 Hz | 30 → 60 帧 | 8 → 4 | 818,066 → 530,385 | 35.17% | 52.445 → 52.423 dB |
| 60 Hz | 60 → 120 帧 | 4 → 2 | 544,760 → 458,478 | 15.84% | 52.229 → 52.257 dB |

软件后端使用 x264 CRF 18，忽略 3 Mbps 的硬件目标码率。字节数不含传输开销。亮度 PSNR 比较 Pillow 解出的 JPEG 亮度与 FFmpeg 解出的 H.264 全幅亮度。编号图案和运动块只验证此样本。长 GOP 在场景突变、频繁加入或丢包时可能失去收益。

## 恢复时间

五轮交替顺序对照。双方均使用 120 帧 GOP 和本机回环。模拟解码器每张额外等待 27 ms，60 Hz 仅指时间戳。编码启动后接收端加入，在收到第 4 帧后连续发送 8 个 PLI。每次均只有启动、加入、恢复三个强制请求。测量从发送首个 PLI 到完整接收下一张 IDR，不含浏览器呈现。两组唯一变量为第二次额外请求的最小间隔。

| 最小间隔 | 中位数 | 最小至最大 |
|---|---:|---:|
| 500 ms 对照 | 429.320 ms | 428.192–429.481 ms |
| 120 ms 候选 | 60.858 ms | 60.614–61.129 ms |

最初要求按到达顺序严格连续的两轮测试都在首帧附近失败。追加诊断观察到序号相对次序 3、0、1、2、4。发送端分批等待仍会复现，因此移除了该尝试。只有测试接收端增加了 16 包以内的重排，首包后单次等待上限 250 ms。重复、缺失、超窗或未排空均失败。五轮共 1,429 个包，2 个包提前到达，最多暂存 1 个。360 帧回解、序号及时间戳检查通过。没有主动丢弃网络包，测试是显式请求恢复。

## 离线复现

先完成[延迟复制候选构建](UVC-DEFER.zh-CN.md)，沿用服务目录、工具链、`checks/`、`deps/` 和 `N1_CODEC_TARGET_DIR`。本次在 WSL 进行 Rust/C 构建及本机回环，在 Windows Python 生成与验证样本。也可以使用安装相应依赖的 Linux Python。使用全新的输出目录。测试和服务保留 AGPL-3.0-only。

```sh
set -eu
# In service/ after the UVC-DEFER build, with checks/ and deps/ present
mkdir gop
tar xzf ../uvc-refresh-tests.tar.gz -C gop
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../uvc-refresh.patch
git -c core.autocrlf=false apply --whitespace=error-all ../uvc-refresh.patch
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > combined.sh
N1_CODEC_TEST_WEBRTC=1 bash combined.sh
bash gop/guards.sh
python3 -B gop/generate.py trial
bash gop/run.sh trial
bash gop/compare.sh trial
python3 -B gop/verify.py trial ../uvc-direct-v2.jsonl.gz
```

查看 `trial/verified.json`。两种构建分别通过本机及 ARM64 模拟各 22 项（普通分包）或 26 项（按需分包），另通过本地 WebRTC 回环及 11 项参数拒绝检查。后续实机验收应在相同内容、采集与码率下分别比较三档，记录真实关键帧间隔、入流等待、丢包恢复、画质、带宽和帧率。
