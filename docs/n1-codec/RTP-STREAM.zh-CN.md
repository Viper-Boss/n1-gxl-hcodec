# H.264 到 WebRTC 的按需分包

[English](RTP-STREAM.md) · [候选补丁](rtp-stream.patch) · [回归测试源码](rtp-stream-tests.tar.gz) · [逐轮数据](rtp-stream.json) · [上游队列对照](UVC-LATEST.zh-CN.md)

[按需请求关键帧与 WebRTC 画面恢复](UVC-REFRESH.zh-CN.md)

**仅离线验证，编译选项默认关闭。** 在 WSL 的两组 1080p 合成码流上，每帧分包平均节省约 1.1 至 1.6 微秒。最明显的收益出现在大关键帧的临时内存占用。两条路径输出相同的 RTP 包，带宽没有因此下降。此候选不改变采集、VDEC、HCODEC、OneKVM 或 3390 控制台。

## 哪一段发生了变化

```mermaid
flowchart LR
  A["HCODEC 输出缓冲"] --> B["复制压缩码流后归还驱动"]
  B --> C{"识别单片大图像"}
  C -->|普通帧| D["按需生成一个 FU-A 分片"]
  C -->|关键帧| E["原库处理 SPS / PPS / SEI"]
  E --> D
  C -->|其他布局| F["原库分包"]
  D --> G["WebRTC 发送"]
  F --> G
```

原实现先生成整帧的 RTP 载荷列表，再生成整帧的数据包列表，最后开始发送。新路径在发送线程需要下一包时才生成对应的 FU-A 分片。每个分片最多含 1,148 字节图像数据和两字节分片头。仍需要复制压缩数据和当前分片，驱动缓冲不会被网络发送长期占用。

- 单个非 IDR 图像片段可走新路径。关键帧须按 SPS、PPS、可选 SEI、单个 IDR 排列。先把截至 IDR 头的前缀交给原库，保留其参数集聚合及附加信息，换掉只含 IDR 头的末包，从同一个序号开始按需发送图像分片。
- 小片段继续使用原库共享数据。多片段、分开的参数集或未知布局使用原库。遇到不确定的参数集状态后，等到识别出完整关键帧再恢复。大 SEI 等前缀仍可能分配更多内存，1,150 字节是这两组样本的实测值。
- 维持原有 90 kHz 时间戳、序号回绕、结束标记和发送失败后等待关键帧的行为。整帧预留序号，放弃剩余分片也不会复用序号。原有 `rtp_payload_us` 计入生成下一分片的时间，排除等待网络写入的时间。

## 离线对照

每组 72 帧。表格左侧为原版，右侧为候选。30 和 60 Hz 表示输入时间戳频率。两组是不同的合成压缩码流，应在同一行内比较。

| 输入 | 按需分包帧数 | 每组分包耗时中位数 | 堆分配及重分配次数 | 累计申请字节 | 临时堆峰值字节 |
|---|---:|---:|---:|---:|---:|
| 1080p30 | 41/72 | 152.33 → 38.85 µs | 414 → 324 | 312,512 → 267,616 | 80,603 → 1,150 |
| 1080p60 | 68/72 | 104.73 → 26.72 µs | 386 → 246 | 260,952 → 219,064 | 57,518 → 1,150 |

使用 WSL x86-64 发布构建，预热后交替先后顺序，做 12 轮配对测试，每轮重复 80 次。计时包含遍历、分片、计时器和释放，跳过网络发送。堆计数单独运行，按分配器请求大小统计，输入已驻留内存。结果不包含发送层持有的分片、重传缓存、系统内存、CMA 或浏览器。相对耗时减少约 74.5%，折合每帧只有微秒级，不能据此推断 N1 的 CPU 降幅或 60 fps 能力。

## 接收端验证

发送前逐包比较 RTP 头和载荷。随后通过仅本机的 WebRTC 回环，在关键帧预热后逐帧发送，收到末包才送下一帧。两档均无序号缺口、时间戳错误或发送队列丢帧。归一化 Annex B 起始码后，156 个 NAL 单元完全一致。FFmpeg 独立回解的 Y、U、V 画面编号全部正确。

| 输入 | RTP 包数 | FU-A | STAP-A | RTP 载荷字节 | 一致的 NAL 单元 |
|---|---:|---:|---:|---:|---:|
| 1080p30 | 288 | 253 | 3 | 280,338 | 79 |
| 1080p60 | 239 | 232 | 2 | 220,727 | 77 |

## 复现

沿用[队列测试的完整步骤](UVC-LATEST.zh-CN.md)，在新目录生成两组样本后，保留当前环境和 `N1_CODEC_TARGET_DIR`。下面命令继续在 `service/` 执行。测试用的分配计数器只注入临时测试副本。服务和测试代码沿用 AGPL-3.0-only。

```sh
set -eu
# Inside service/ after the UVC-LATEST stress matrix
mkdir pixel sender thirty
tar xzf ../uvc-pixel-order-tests.tar.gz -C pixel
tar xzf ../rtp-stream-tests.tar.gz -C sender
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../rtp-stream.patch
git -c core.autocrlf=false apply --whitespace=error-all ../rtp-stream.patch
# Save the stock output separately if needed
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > build-stream.sh
N1_CODEC_TEST_WEBRTC=1 bash build-stream.sh
cp samples/paced-shared-off-base.bin samples/shared-25.bin
cp samples/30-paced-shared-base.bin thirty/shared-25.bin
bash sender/run.sh samples
bash sender/run.sh thirty
python3 -B sender/verify.py
```

结果写入 `verified.json`。恢复默认构建只需使用原来的 `build-engine.sh`。本次未部署、未连接真实设备。今后需在相同输入和码率下单独切换此选项，核对实际编码器的片段布局、发送线程 CPU、RSS、浏览器呈现帧率和端到端延迟。
