# 3390 直采 · 让采集卡和 VDEC 共用 JPEG 输入缓冲

[English](UVC-BRIDGE.md) · [候选补丁](uvc-bridge.patch) · [离线测试源码](uvc-bridge-tests.tar.gz) · [结果 JSON](uvc-bridge.json) · [手机预览](uvc-bridge-390.png)

[直采合并补丁、HCODEC 固定索引与对照结果](UVC-IMPORTS.zh-CN.md)

**仅离线验证，默认关闭，未部署。** 在同一组合成输入上，普通直采在引擎里复制了 5,075,886 字节的 JPEG 数据，共享输入复制了 0 字节。两组接收端的 36 帧 H.264 完全一致。这里统计的是应用层整帧复制。USB 包处理、CPU 读同步、JPEG 校验、编码输出和 WebRTC 仍有开销。真实 N1 上的资源和帧率变化待测。

![桌面端静态演示，手动选择共享输入后仍处于待机](uvc-bridge-1400.png)

## 操作与边界

- 服务端需同时启用引擎、按需模式、直采和 `--shared-trial-seconds N`。N 为 5–90 秒，默认 0 关闭。网页无法延长时限。
- 在独立控制台选择「硬件解码」，勾选「采集卡直连」后才会显示「共享 MJPEG 缓冲」。两项均默认不勾选。需要手动启动，切换到软解或混合档会清除选择。原 OneKVM 输入和普通直采仍可单独使用。
- 仅允许独占 1920×1080、30 fps、MJPEG 硬解。仍检查来源、会话和设备占用。失败后停止，不自动切换输入。页面显示引擎上报的累计 JPEG 复制量、提交字节、归还帧和 UVC 序号缺口。首帧输入归还后上报，之后每 30 次归还更新一次，结束后清空。
- 计时从引擎启动开始。到时关闭专用停止管道，另有 3,600 帧硬上限。资源回收还需要时间，内核卡死时无法保证退出时限。测试不会启用提前提交、最新帧队列、延迟复制或可选 GOP 策略。

## 缓冲所有权

```mermaid
flowchart TD
    A["3390 验证手动请求"] --> B["硬件服务预留两个 UVC 导入槽"]
    B --> C["传递采集卡、VDEC、HCODEC 描述符"]
    C --> D["VDEC 分配并导出两个 JPEG DMA-BUF"]
    D --> E["UVC 写入槽 i"]
    E --> F["应用取回槽 i，读同步并检查 JPEG"]
    F --> G["VDEC 提交同一槽 i"]
    G -->|"解析器归还同一编号后"| E
    G --> H["解码后的 YUV420M 三平面 DMA-BUF"]
    H --> I["HCODEC → H.264 → WebRTC"]
```

硬件服务用独立请求码 `D` 预留 DMA-BUF 导入队列，原请求码 `U` 仍用 MMAP。预留发生在驱动切换前，需满足两个槽位和 0 < sizeimage ≤ 4 MiB。控制台等待引擎确认实际共享和复制量为零后才显示运行。退出时先停流，保持导出槽有效，用对应的 DMA-BUF 类型执行 `REQBUFS(0)` 解除导入，再按[停止与恢复流程](UVC-STOP.zh-CN.md)核对缓冲归还、引擎退出及硬件服务回复。

## 单变量对照

本机 HTTP 控制、Unix 描述符传递、Rust 引擎和 WebRTC 对端实际运行。会话元数据和硬件服务使用模拟实现。匿名内存文件、libyuv 与 x264 代替真实队列和编解码硬件。使用相同 1080p 4:2:2 MJPEG 序列及 30 Hz 时间戳，唯一切换项为输入缓冲方式。

| 本次正常组 | MMAP 直采 | DMA-BUF 共享 |
|---|---:|---:|
| 取帧 / 提交 / 归还 / 编码 | 102 / 101 / 101 / 101 | 102 / 101 / 101 / 101 |
| 引擎 JPEG 复制字节 | 5,075,886 | 0 |
| 提交给解码器的 JPEG 字节 | 5,025,892 | 5,025,892 |
| 接收帧范围 | 61–96 | 61–96 |
| 重组的 H.264 字节 | 186,364 | 186,364 |
| RTP 包数 / 乱序包数 | 183 / 0 | 183 / 1 |
| 停止后仍占用的解码槽 | 0 | 0 |

每组各有 1 帧已经预取、尚未提交。逐帧复算了输入文件长度，接收端校验了 H.264 SHA-256、相对 RTP 时钟、关键帧、FFmpeg 解码后 Y/U/V 各平面中的编号。共享组的一个提前到达包由接收端重排。5 秒自动停止组提交并归还了 154 帧。总共 13 个场景还覆盖停流失败、释放失败、停止管道异常、导入槽不足、启动失败、导入失败和同步失败。停止接口现会先读完小型 JSON 请求体，修复本机测试中出现的响应连接重置。

**实机未知项**包括目标 uvcvideo 是否接受导入、真实缓存一致性、CMA 余量和设备恢复。共享输入可能增加 VDEC 连续内存需求，详见[内存预算](UVC-SHARED.zh-CN.md)。这里没有实测 CPU、PSS、CMA 或网络节省，也没有验证 60 fps。后续获准上机时需对照同一场景的这些指标、采集序号、浏览器呈现和延迟，并检查停止后的采集卡、原模块及服务。没有修改 OneKVM。

## 离线复现

使用[停止候选](UVC-STOP.zh-CN.md)相同的构建环境与本地依赖，从本目录的干净副本开始。测试包已经包含更新后的控制台联测脚本。服务和测试沿用 AGPL-3.0-only。以下命令没有安装步骤。

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct uvc-direct-console uvc-shared-input uvc-ahead uvc-latest rtp-stream uvc-defer uvc-refresh uvc-stop uvc-bridge
do
    git -c core.autocrlf=false apply --check --whitespace=error-all "../$p.patch"
    git -c core.autocrlf=false apply --whitespace=error-all "../$p.patch"
done
mkdir checks gop panel
tar xzf ../uvc-latest-tests.tar.gz -C checks
tar xzf ../uvc-refresh-tests.tar.gz -C gop
tar xzf ../uvc-bridge-tests.tar.gz -C panel
export N1_CODEC_TARGET_DIR="$(mktemp -d)"
export CARGO_TARGET_DIR="$N1_CODEC_TARGET_DIR"
export LIBCLANG_PATH="$PWD/../mjpeg-wsl-deps/root/usr/lib/llvm-21/lib"
# Reuse locally extracted amd64 packages, as in UVC-LATEST.
mkdir -p deps/local
dpkg-deb -x ../libx264-dev_*amd64.deb deps/local
dpkg-deb -x ../libx264-165_*amd64.deb deps/local
test -f deps/local/usr/lib/x86_64-linux-gnu/libx264.so
aarch64-linux-gnu-gcc -Wall -Wextra -Werror -fsyntax-only test_uvc_abi.c
python3 -B -m unittest discover -v
node test_playback.cjs
sed 's/--features webrtc-output/--features rtp-stream/g;s/static-yuv,webrtc-output/static-yuv,rtp-stream/g' build-engine.sh > combined.sh
N1_CODEC_TEST_WEBRTC=1 bash combined.sh
bash panel/guards.sh
bash gop/guards.sh
python3 -B gop/generate.py trial
bash panel/run.sh trial
python3 -B panel/verify.py trial
cat trial/verified-bridge.json
```

另用无头 Chrome 执行 `python -B test_direct_ui.py`，非默认路径可追加浏览器可执行文件路径。通过桌面 1400 和移动 390 像素检查、29 项 Python 测试、播放脚本、ARM64 ABI 编译检查、原生与 ARM64 QEMU 各 27 项引擎测试、单独 WebRTC 回环和 24 项参数拒绝检查。构建仍有未使用代码和静态链接警告。本次静态 ARM64 引擎 SHA-256 为 `6415db2784466ed37c38c9507a818d4975ee4cc68ad6c1e43b8c09ec58492637`。
