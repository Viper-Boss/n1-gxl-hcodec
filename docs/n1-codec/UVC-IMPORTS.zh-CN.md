# HCODEC 固定导入索引与直采合并补丁

[English](UVC-IMPORTS.md) · [完整服务补丁](uvc-imports-full.patch) · [增量补丁](uvc-imports.patch) · [测试包](uvc-imports-tests.tar.gz) · [离线结果](uvc-imports.json) · [历史复算](uvc-imports-history.json)

[无人观看时减少直采编解码 · 默认关闭](UVC-VIEWER.zh-CN.md)

**默认关闭，离线候选，尚未部署。** 这次改动减少了 VDEC 给 HCODEC 送帧时重复绑定 DMA-BUF 的次数。在四组模拟直采中，每 101 个编码帧的换绑次数从 87 次降至 0 次。四组 WebRTC 对端收到的相同 36 帧码流逐字节一致。尚未测出这版在 N1 上的实际 CPU、内存、时延或帧率变化。

![独立控制台的固定索引统计，模拟数据](uvc-imports-1400.png)

[手机预览](uvc-imports-390.png) · 截图由本机 Chrome 用固定演示值生成，未连接任何采集卡。

## 减少哪一步开销

[共享 JPEG 输入](UVC-BRIDGE.zh-CN.md)控制的是采集卡到 VDEC 之间的压缩帧。这里改变的是解码完成后，HCODEC 如何引用 VDEC 的三平面像素缓冲。两项可以分别开启。

```mermaid
flowchart LR
    A["采集卡 · MJPEG"] -->|"MMAP 复制或共享输入"| V["VDEC"]
    V -->|"DQBUF 返回真实槽号 i"| D["已导出的 Y、U、V 三平面"]
    D -->|"同一组 DMA-BUF 始终使用索引 i"| E["HCODEC 输入 0–3"]
    E -->|"输入及码流均出队后归还 i"| V
    E -->|"一个码流输出槽"| R["H.264 → WebRTC"]
```

- 旧路径把不同组的 Y、U、V 描述符轮流交给同一个输入索引。候选为四个现有解码槽分别预留索引，按实际出队槽号选择，核对其三平面与会话导出表指向同一组对象。仍只同时提交一帧，保留一个码流输出槽。没有增加四份像素存储，但更多映射可能保留到会话结束。
- 服务参数 `--fixed-import-seconds N` 默认为 0。设置为 5–90 秒后，手动选择 1080p30 硬件直采时才生效。普通 MMAP 与共享 JPEG 两种直采均支持。与共享试验同时使用时取较短时限。引擎要求 `--fixed-imports`、专用停止管道、继承的 UVC 描述符和帧数上限。控制台设为 3,600 帧。原 OneKVM 输入、软解和混合档均不使用固定索引。
- 监控面板显示首次绑定、换绑、复用次数和累计平均入队耗时。计数按成功的 HCODEC 输入 QBUF 与该索引上次使用的解码槽统计。入队计时仅覆盖 QBUF 调用。内核实际 attach 和 map 次数仍需跟踪确认。
- 输入索引数量或出队编号不符时停止。受控直采退出时，两条队列停流后用 `REQBUFS(0)` 释放编码器导入，随后释放解码器。停流、解除导入或恢复确认失败均显示错误。定时停止无法保证卡住的内核立即返回。

## 证据分层

**本轮离线。** 合成 1920×1080、4:2:2 JPEG，30 Hz 时间戳。每组取 102 帧、提交并归还 101 帧，1 帧预取后未提交。模拟 VDEC 按 3、1、1、2、0、3、0、2 循环返回槽号，覆盖非顺序和连续重复。C 模拟设备逐帧核对三个描述符，Python 从序列独立复算换绑次数。

| 压缩输入 | HCODEC 索引数 | 首次绑定 | 换绑 | 复用 | 引擎 JPEG 复制字节 |
|---|---:|---:|---:|---:|---:|
| MMAP | 1 | 1 | 87 | 13 | 5,075,886 |
| MMAP | 4 | 4 | 0 | 97 | 5,075,886 |
| 共享 | 1 | 1 | 87 | 13 | 0 |
| 共享 | 4 | 4 | 0 | 97 | 0 |

实际运行 HTTP 控制、描述符传递、Rust 引擎和 WebRTC 回环。设备、认证元数据与硬件服务使用模拟实现，libyuv 和 x264 代替编解码器。接收端每组重组 183 个 RTP 包、186,364 字节 H.264。对照 SHA-256、相对时钟、关键帧和 FFmpeg 解码后的三平面编号，均为源帧 61–96。共享四索引组有 5 个提前到达的包，由接收端重排。23 个场景还包括自动停止、导入数量不足、输入或输出编号错误、停流和释放失败等。正常组结束时无占用中的解码槽。

**既有 N1 数据复算。** [六轮旧记录](hcodec-source-switch.jsonl.gz)使用另一版诊断引擎。仅取混合解码中来自 VDEC 的帧，单索引 138 帧有 414 次 attach，固定索引 136 帧有 24 次。平均入队从 277.103 降至 190.223 微秒，差 **86.880 微秒**。混合档全部帧的差为 249.940 微秒。旧诊断的入队区间也包括调用前准备。现场画面和帧数不同，纯硬件组仅有固定索引数据，无法得出本版纯硬解加速比例。此前[直采实测](UVC-DIRECT.zh-CN.md)的 VDEC 工作段约 26.74 ms，仍高于 60 fps 的 16.67 ms 预算。

## 离线复现

从 [原始独立服务](n1-codec-source.tar.gz) 只应用完整补丁即可。若已到共享输入控制台版本，只用增量补丁。两种方式得到的 192 个服务文件逐一核对一致，涉及 24 个新增或修改文件。合并范围是十一份直采服务补丁，内核模块、固件、OneKVM 和另行发布的混合亮度校正均未包含。服务与测试保留 AGPL-3.0-only。

按[构建说明](ARCHITECTURE.zh-CN.md)和[本地依赖说明](UVC-LATEST.zh-CN.md)准备离线 Cargo 库、交叉工具链、QEMU、libclang、libyuv、OpenSSL、两个匹配的 amd64 x264 软件包、Python、Pillow、NumPy、FFmpeg 和 Node。从本目录干净副本执行。命令仅构建及模拟，不安装。

```sh
set -eu
mkdir service
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git -c core.autocrlf=false apply --check --whitespace=error-all ../uvc-imports-full.patch
git -c core.autocrlf=false apply --whitespace=error-all ../uvc-imports-full.patch
tar xzf ../uvc-imports-tests.tar.gz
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
python3 -B panel/history.py ../hcodec-source-switch.jsonl.gz trial/history.json
cat trial/verified-imports.json
```

另用 `python -B test_direct_ui.py` 检查 Chrome 页面，可追加浏览器路径。本地通过 31 项 Python 测试、播放脚本、桌面和移动布局、ARM64 ABI 编译检查、原生和 QEMU 各 29 项 Rust 测试、单独 WebRTC 回环和 32 项命令行拒绝检查。仍有未使用代码与静态链接警告。CPU 时间、PSS、CMA、真实入队回调、浏览器呈现和驱动恢复需另行获准后上机确认。

[干净源码复测](uvc-imports-replay.json)只应用合并补丁，重跑 23 个场景，得到相同的 ARM64 二进制和 H.264 片段。

- `uvc-imports-full.patch` SHA-256 `48e8580a0ca2ea55010cc0d5b576a127874b3affd4d70ac83bab3ebb0763c781`
- `uvc-imports-tests.tar.gz` SHA-256 `15642ed06825f01c50e046fb769dfca8e4a2778c6f62cc7e0a24eecf9489ea95`
- `n1-codec-engine-arm64` SHA-256 `4244facc326346e188baf4ea354d364c85ca1e7eec09d1301eede2e953996daf`
