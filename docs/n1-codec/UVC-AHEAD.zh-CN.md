# VDEC 提前提交一帧的直采实验

[English](UVC-AHEAD.md) · [候选补丁](uvc-ahead.patch) · [离线测试和模型源码](uvc-ahead-tests.tar.gz) · [完整推演](uvc-ahead-model.json) · [测试记录](uvc-ahead-offline.txt)

**[画面顺序与 WebRTC 回环验证](UVC-PIXEL-ORDER.zh-CN.md)** · 软件编解码、模拟设备，含六组对照和五组错帧注入。

**默认关闭，尚未在 N1 运行。** 这份引擎补丁让下一张 JPEG 有机会在上一帧像素出队前送进 ESParser。普通 MMAP 复制和 [DMA-BUF 共享输入](UVC-SHARED.zh-CN.md)都可独立测试。未更改内核、固件、OneKVM 或控制台。实际工作建议仍参考 [1080p30 直采实测](UVC-DIRECT.zh-CN.md)。

## 为什么值得试，能节省多少

旧直采收到 VDEC 压缩输入归还后，可以准备下一帧，但仍要等上一帧像素出队才提交。N1 驱动在解析器读取完成时归还压缩输入，MJPEG 中断随后按固件返回的槽号完成像素输出。下面是一种允许的用户态调用顺序。箭头只表示队列操作和数据流，固件是否并行执行尚无证据。

```mermaid
sequenceDiagram
    participant U as UVC
    participant P as ESParser
    participant D as VDEC
    participant H as HCODEC
    U->>P: JPEG A
    P->>D: A
    P-->>U: DQBUF OUTPUT A
    U->>P: JPEG B
    D-->>H: DQBUF CAPTURE A
    P->>D: B
    P-->>U: DQBUF OUTPUT B
    D-->>H: DQBUF CAPTURE B
```

[原直采的两段 60 Hz 本机测试](uvc-direct-v2.jsonl.gz)合计收到 960 帧，硬解并编码 599 帧，调度跳过 361 帧。VDEC 工作段共 16,017,836 µs，平均 26.741 ms。要达到 60 fps，每帧需缩短或重叠约 **10.07 ms**。另一次[合成桌面图 4:2:2 分段测试](vdec-segments-1080p.jsonl)的解析器入口至返回中位数为 0.834 ms，之后至 VDEC 中断为 26.267 ms。两组输入不同，仅凭解析器提早投递无法证明能达到 60 fps。

### 排队时间模型

下表为**离线情景推演**。假定固定 60 Hz、1,200 帧、每帧串行总耗时 26.741 ms。假设其中一小段准备工作可以与上一帧重叠，其他部分仍串行。每次提交选择最新可用帧。P95 从模型输入到像素出队，不含 HCODEC、网络和浏览器，也未模拟 USB 抖动、CMA、唤醒精度或固件阻塞。

| 假定可重叠 | 策略 | 模型 fps | 模型 P95 |
|---|---|---:|---:|
| 0 ms | 关闭 | 37.396 | 42.546 ms |
| 0 ms | 立即提交 | 37.396 | 69.287 ms |
| 0.75 ms | 立即提交 | 38.473 | 67.827 ms |
| 0.75 ms | 第 25 ms 起 | 38.473 | 42.825 ms |
| 1.50 ms | 立即提交 | 39.615 | 66.340 ms |
| 1.50 ms | 第 24 ms 起 | 39.413 | 42.407 ms |

如果硬件没有重叠能力，立即提交只会让旧画面等待更久。下一轮宜先比较关闭与 25 ms，再评估 24 ms 和立即提交。模型没有测量新方案的 CPU、内存、画质、带宽或帧率收益。

## 实现与保护

- 仅显式传入 `--uvc-ahead-ms=N` 才启用，取值 0 至 32。0 表示尽快提交。首帧以提交时刻为起点，已提前提交的帧以上一帧像素出队时刻为起点。若像素已就绪则优先完成本帧。没有有效待提交 JPEG 时不额外设定唤醒。轮询以毫秒计时，操作系统调度会影响实际时刻。
- 限定硬解、1920×1080、60 Hz、继承的非阻塞 UVC 描述符及 1 至 1,200 帧上限。每次最多两个未交付的解码任务，解析器最多占用一个未归还输入槽。先核对输入槽号再允许复用。下一帧的解析器归还可在本帧交付之后处理，停止时排空末帧。
- 不增加缓冲池。若已有两个或更多像素槽被下游占用，或连续两张 JPEG 合计超过 1.5 MiB，就放弃本次提前提交。为四个输出槽保留一个空位，为 2 MiB FIFO 留出至少 512 KiB 的名义余量。软件无法直接观察固件实际可用空间。
- 两条输入路径统一检查帧头、基线 4:2:2 采样、扫描头和结束标记。截断帧在入队前丢弃。每帧沿用独立的 250 ms 期限，编号、时间戳或输出错误会中止提前提交试验。驱动按 FIFO 分配时间戳，场景内容顺序还需独立验证。
- `AHEAD` 数字依次为门限毫秒、提前提交次数、从提前提交至旧帧出队的累计微秒、保护跳过次数、成功像素帧数和剩余任务标记。累计时间不等于实际节约。成功结束须核对引擎返回码、`INPUT` 提交和归还、`UVC` 缺口与调度丢帧、末尾剩余任务为零，共享模式还须看到 `DETACH 1`。提前提交会让相邻帧耗时交叠，吞吐须按输出数与墙钟计算。

## 离线验证

在有[交叉编译环境](ARCHITECTURE.zh-CN.md)的 Linux 或 WSL 从本目录运行。按顺序使用[服务源码](n1-codec-source.tar.gz)、[直采补丁](uvc-direct.patch)、[共享补丁](uvc-shared-input.patch)和本补丁。测试读取[旧诊断包](vdec-queue-diagnostic-source.tar.gz)中的四张合成图，不执行其设备脚本。引擎与测试沿用 AGPL-3.0-only。

```sh
mkdir engine-test ahead-test
tar xzf n1-codec-source.tar.gz -C engine-test
tar xzf uvc-ahead-tests.tar.gz -C ahead-test
python3 ahead-test/model.py uvc-direct-v2.jsonl.gz > reproduced.json
cmp reproduced.json uvc-ahead-model.json
cd engine-test
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for patch in uvc-direct.patch uvc-shared-input.patch uvc-ahead.patch; do
    git apply --check --whitespace=error-all "../$patch" || exit 1
    git apply --whitespace=error-all "../$patch" || exit 1
done
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash ../ahead-test/check.sh ../vdec-queue-diagnostic-source.tar.gz
```

测试通过伪造 V4L2 队列响应和内存文件检查描述符、生命周期及时间戳。四张 1080p 合成 JPEG 及截断版本用于头尾检查，队列测试使用 38 字节标记数据。未执行硬件解码。立即提交的正常模拟中，每组 120 次输入有 1 个无效帧，119 个有效输入全部归还，118 次提前提交。两槽已占用时提前提交 0 次。还检查了同时就绪、延时触发、关闭、错序、错误输入槽及输出错误。

后续需在获得实机授权后先用带可辨识顺序的合成图确认像素顺序，再按相同输入路径做实拍对照。使用独占锁、已验证模块、外部限时和恢复检查。出现异常即停止并恢复原模块与 1080p30。先比较 MMAP 组，再单独测共享输入，避免把缓冲策略的影响归给提前提交。
