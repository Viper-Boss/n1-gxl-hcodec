# 采集卡直连 · 如何确认停止后已归还缓冲

[English](UVC-STOP.md) · [控制台与界面图](UVC-CONSOLE.zh-CN.md) · [候选补丁](uvc-stop.patch) · [离线测试源码](uvc-stop-tests.tar.gz) · [本次数据](uvc-stop.json)

[后续候选 · 独立控制台限时共享输入与对照数据](UVC-BRIDGE.zh-CN.md)

**离线候选，未部署。** 本轮验证了 3390 独立控制台和 Rust 引擎之间的停止流程。没有连接 N1、读采集卡、加载驱动或改动 OneKVM。直采开关默认关闭，仍限手动选择硬件档、独占 1920×1080 MJPEG 30 fps。常规输入继续使用 OneKVM 的 MJPEG 流。

## 数据怎么走

```mermaid
flowchart LR
    U["UVC 采集卡"] -->|"MJPEG · MMAP"| J["复制压缩帧至 VDEC 输入"]
    J --> V["VDEC 解码"]
    V -->|"三平面 YUV420M · DMA-BUF"| H["HCODEC 编码"]
    H --> R["H.264 → RTP → WebRTC"]
    C["3390 控制台"] -->|"传递文件描述符与停止通知"| J
    C -->|"信令"| R
```

直采绕过本机 MJPEG HTTP 转发。目标设备上，CPU 仍负责压缩帧复制、队列管理、RTP 和 WebRTC。解码后的大块像素缓冲由两个视频模块通过 DMA-BUF 共享。服务不启用共享压缩输入、提前提交、最新帧队列、延迟复制或可选 GOP 实验。本次构建显式选用了 `rtp-stream`，没有修改默认构建选项。

## 停止顺序

原候选在点击停止时直接发送 SIGTERM，Rust 析构函数可能没有机会执行。新版控制台和引擎须配套使用。仅直采命令增加 `--uvc-stop-stdin`，标准输入只传递关闭事件。

1. 控制台核对启动会话。HTTP 202 表示已接受停止请求。监督循环通常每 250 ms 检查一次，随后关闭专用管道写端。
2. 引擎在帧边界看到 EOF 后停止提交。检查压缩输入的提交与归还数，执行 UVC `STREAMOFF`、解除映射及 `REQBUFS(0)`。已解码帧继续完成编码并归还 VDEC 槽位。尚未提交的预取帧允许丢弃。
3. 初次故障注入发现异常管道数据可让错误先于最后一帧返回。现在将该错误和采集缓冲清理错误保留至待处理帧排空，正常结束通知无法覆盖它们。引擎清理完成后才发送 `uvc_stopped`。
4. 控制台检查确认消息和退出码，等进程退出后归还硬件租约，再等硬件服务独立回复 `R`。正常停止要等到状态为 `idle`。缺确认、异常退出、超时或恢复未确认均显示 `error`。未在 2.5 秒内退出时尝试 SIGTERM，再等 2 秒后仍未退出则尝试 SIGKILL。内核不可中断等待可能超过上述时间。

## 实际验证范围

HTTP 路由、Unix 套接字传递三个描述符、Rust 引擎、WebRTC 本机对端和 FFmpeg 解码实际运行。会话元数据与硬件服务由本地桩提供，匿名内存文件、libyuv 和 x264 模拟 UVC、VDEC 与 HCODEC。以下是一次运行的帧计数，随调度变化。

| 场景 | 取帧 | 提交 / 归还 / 编码 | 残留解码槽 | 引擎确认 | 控制台最终状态 |
|---|---:|---:|---:|---|---|
| 正常停止 | 102 | 101 / 101 / 101 | 0 | 有 | idle |
| UVC 停流失败 | 40 | 39 / 39 / 39 | 0 | 无 | error |
| 释放 MMAP 失败 | 39 | 38 / 38 / 38 | 0 | 无 | error |
| 停止管道出现数据 | 33 | 32 / 32 / 32 | 0 | 无 | error |

正常组有 1 帧预取后未提交。接收端中途加入，收到 183 个 RTP 包、36 帧 H.264，共 186,364 字节视频数据。FFmpeg 解码后逐帧读取 Y、U、V 三组编号，均对应源帧 61–96，关键帧出现在接收序号 1 和 31，相对 RTP 时钟全部吻合。测试也验证了其他会话停止被拒绝、状态接口可读进程 CPU、PSS、编解码及 RTP 数据，停止后清空。

通过了 26 项 Python 测试、播放脚本、ARM64 ABI 编译检查、原生与 QEMU 各 27 项引擎测试、单独的 WebRTC 回环和 18 项命令行拒绝检查。构建仍有未使用代码和静态链接警告。合成结果无法证明 N1 的帧率、资源节省、浏览器延迟或真实驱动恢复。模拟硬件服务仅检查进程退出顺序。实际验收仍需核对登录、采集卡重新申请、浏览器呈现、驱动与服务状态。没有验证 60 fps。

## 离线复现

从本目录的干净副本开始。参考[构建环境](ARCHITECTURE.zh-CN.md)和[队列验证](UVC-LATEST.zh-CN.md)准备离线 Cargo 源、交叉工具链、QEMU、libclang、libyuv、Node、Python、NumPy、Pillow 和 FFmpeg。将匹配的两个 amd64 x264 软件包放在本目录，库路径见脚本。本轮在 WSL 编译和运行回环，用 Windows Python 生成和核验合成图。服务和测试沿用 AGPL-3.0-only。以下命令仅用于离线验证。

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in uvc-direct uvc-direct-console uvc-shared-input uvc-ahead uvc-latest rtp-stream uvc-defer uvc-refresh uvc-stop
do
    git -c core.autocrlf=false apply --check --whitespace=error-all "../$p.patch"
    git -c core.autocrlf=false apply --whitespace=error-all "../$p.patch"
done
mkdir checks gop panel
tar xzf ../uvc-latest-tests.tar.gz -C checks
tar xzf ../uvc-refresh-tests.tar.gz -C gop
tar xzf ../uvc-stop-tests.tar.gz -C panel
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
cat trial/verified-stop.json
```

静态 ARM64 引擎 SHA-256 为 `fa8299048ae461fbef43c21381b00f42620c78fbddbf20a5130819e98de3afc7`。仅发布源码、测试和统计数据。保留现有部署，旧安装脚本的版本校验不适用于这组候选。
