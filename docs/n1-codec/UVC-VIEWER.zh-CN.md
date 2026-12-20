# 无人观看时减少直采编解码

[English](UVC-VIEWER.md) · [完整服务补丁](uvc-viewer-full.patch) · [增量补丁](uvc-viewer.patch) · [测试包](uvc-viewer-tests.tar.gz) · [逐帧数据](uvc-viewer.json)

**默认关闭，仅离线验证。** 此候选针对已经手动启动 3390 直采、仍在等待播放或刚断开播放的时段。采集卡继续以 1080p30 取帧，无人观看时约每六帧送一帧给 VDEC 和 HCODEC。播放端接入后放行所有有效帧，实际播放帧率取决于整条链路。彻底释放采集卡仍需停止转码。

![Chrome 模拟数据，未连接设备](uvc-viewer-1400.png)

[手机预览](uvc-viewer-390.png) · 界面使用固定演示值。为避免把少处理帧误算成压缩收益，试验期间隐藏带宽降幅百分比。

## 控制路径

```mermaid
flowchart LR
  A["UVC 1080p30"] --> B["检查时钟、槽位、JPEG"]
  B --> C{"需要提交？"}
  C -->|空闲时跳过| D["立即归还 UVC 槽"]
  C -->|预热、播放或定期采样| E["VDEC → DMA-BUF → HCODEC"]
  E --> F["参数集与 WebRTC"]
  F -->|播放状态、协商唤醒| C
```

- 仅管理员设置 `--viewer-trial-seconds N`（5 至 90 秒）后生效。需同时启用引擎、按需服务与直采。仅作用于手动启动的硬件直采。和共享输入、固定索引同时使用时取最短限时。引擎还要求 WebRTC、受控的采集描述符、停止管道和最多 3000 个输入。五秒编码停滞检测、登录复查和租约回收仍然有效。
- 前 30 个采集帧及识别到 SPS 前保持全速。空闲时最多连续跳过五个有效 JPEG。采集时间距上次放行达到 200 ms 或达到输入上限时放行。无效 JPEG 仍计错误。MMAP 路径在复制前归还，被跳过的共享缓冲不会交给 VDEC。没有改变硬件时钟、USB 传输频率或缓冲池容量。
- 接受播放协商后，接下来的 60 个有效输入恢复全速。发送线程观察当前连接，已连接期间保持全速。如加入时缺关键帧或收到 PLI，沿用受限速保护的关键帧请求，正常 GOP 仍为 30。此选项同时启用该反馈路径，活动播放的关键帧开销可能变化。
- 仅靠连接状态时，本机接收端关闭超过 3.5 秒后发送端仍可能认为已连接。现在控制页断开播放或触发 `pagehide` 时发送 `POST /api/disconnect`。检查同源和启动会话后，引擎只关闭标识与当前播放相符的连接。标识不进入状态接口。丢失通知时仍要等待 WebRTC 状态变化或任务超时。断开播放后直采仍独占设备。
- 页面展示空闲跳过的 MJPEG 帧数和压缩输入字节数。USB 传输和 JPEG 格式检查仍然存在。无人观看时原路径本来就不会向浏览器发送视频，因此这些字节不能算作网络节省量。

## 离线对照

使用合成 1920×1080 4:2:2 MJPEG、内存文件模拟 V4L2、libyuv、x264、真实 Rust 引擎与仅限本机的 WebRTC 对端。对照与候选均用固定导入索引，分别比较 MMAP 与共享输入。每轮五秒，取相同的前 120 个输入，避免结束时刻不同影响对照。下表为每条路径的独立结果。

| 项目 | 关闭 | 开启 |
| --- | ---: | ---: |
| 提交给编解码器的帧数 | 120 | 45 |
| 扣除 30 帧预热后提交 | 90 | 15 |
| 提交的 JPEG 字节 | 5,975,750 | 2,240,515 |
| MMAP 用户态复制字节 | 5,975,750 | 2,240,515 |
| 共享输入用户态复制字节 | 0 | 0 |
| 模拟编码器产生的 H.264 字节 | 404,322 | 181,298 |

预热后减少 83.3% 的提交，含预热减少 62.5%。这是输入调度计数。未测 N1 的 CPU、内存、CMA、功耗、温度、观看时带宽或 60 fps 能力。

两次播放回环分别使用 MMAP 单索引和共享输入固定索引。各收到 165 个 RTP 包，首帧为 IDR。八个 PLI 合并后第六帧再次出现 IDR。两组均收到了第 67 至 98 号画面，32 帧 H.264 数据相同，90 kHz 相对时钟及 FFmpeg 回解的 Y、U、V 编号全部匹配。加入时点由调度决定，复测可能从不同画面开始。两次断开均重新进入低频采样，最终清空租约。还覆盖旧标识、非任务所有者、重复断开、损坏 JPEG、归还失败和限时停止。原来关闭该选项的 23 个场景也已回归。

## 复现

从[服务源码包](n1-codec-source.tar.gz)应用完整补丁一次。如已应用[固定导入版](UVC-IMPORTS.zh-CN.md)，只应用本页的增量补丁。两种路径的 192 个服务文件逐一相同。服务和测试保留 AGPL-3.0-only。没有内核模块、固件、OneKVM 或开机部署改动。按[原构建说明](UVC-IMPORTS.zh-CN.md)准备本地工具链和依赖。生成及复核样本需要 Pillow、NumPy、FFmpeg，测试包仅含源码。运行时在本机使用临时文件和回环连接。

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../uvc-viewer-full.patch
git -c core.autocrlf=false apply --whitespace=error-all ../uvc-viewer-full.patch
tar xzf ../uvc-viewer-tests.tar.gz
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
export CARGO_TARGET_DIR="$N1_CODEC_TARGET_DIR"
mkdir -p deps/local
dpkg-deb -x ../libx264-dev_*amd64.deb deps/local
dpkg-deb -x ../libx264-165_*amd64.deb deps/local
python3 -B -m unittest discover
node test_playback.cjs
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > combined.sh
bash combined.sh
bash viewer/guards.sh
python3 -B gop/generate.py trial
bash viewer/run.sh trial
python3 -B viewer/verify.py trial
cat trial/verified-viewer.json
```

原生与 ARM64 QEMU 各通过 31 项 Rust 测试，另有一项需要套接字的测试默认跳过。独立回环在上面的专用脚本中执行。另通过 33 项 Linux Python 测试、41 项命令行拒绝检查、播放脚本和 Chrome 两种布局验证。构建仍有未使用代码和静态链接警告。若要回归旧测试，按固定导入版流程使用独立的输出目录，避免覆盖同名接收文件。

[干净源码复测](uvc-viewer-replay.json)中，两组各收到第 66 至 97 帧共 169 个 RTP 包，校验全部通过。前 120 帧统计和 ARM64 构建摘要保持一致。

[23 项回归](uvc-viewer-regression.json)

- uvc-viewer-full.patch SHA-256 `e4ebb8491e02ce11725f76882bf52dc1044fa4c98119173cd4e110f3a7f464ea`
- uvc-viewer.patch SHA-256 `d0af6d05c7cff0365d1a1dcef99ed8c20e3dddea98ca80fdbf3f3da75a4729c0`
- uvc-viewer-tests.tar.gz SHA-256 `5f11be3630d3ad1a0f6368d966e37326d9a9c2a407d336559d8963d75ce17702`
- n1-codec-engine-arm64 SHA-256 `8e7076713823fddacb9645320539ef561e749bdac7a84112ad208bfc3f27ec73`
