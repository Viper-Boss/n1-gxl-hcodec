# 采集卡与 VDEC 共用 MJPEG 缓冲区

[English](UVC-SHARED.md) · [候选补丁](uvc-shared-input.patch) · [离线测试与日志](uvc-shared-tests.tar.gz) · [内存预算与历史数据](uvc-shared-budget.json)

[后续候选 · 独立控制台限时共享输入与对照数据](UVC-BRIDGE.zh-CN.md)

[MMAP 对照 · 在 VDEC 提交前只复制选中的 JPEG](UVC-DEFER.zh-CN.md)

**[VDEC 提前提交一帧](UVC-AHEAD.zh-CN.md)** · 默认关闭的独立实验，含离线队列测试和延迟推演。

**只完成离线验证，默认关闭。** 这份引擎候选尝试省掉一次用户态压缩帧复制。没有在 N1 运行，没有修改 OneKVM、内核或 [3390 控制台候选](UVC-CONSOLE.zh-CN.md)。目前有实拍依据的方案仍是[第二版直采](UVC-DIRECT.zh-CN.md)的 1080p30。

## 数据怎么走

```mermaid
flowchart LR
    U["uvcvideo / MJPEG"] -->|"DMA-BUF i"| B["VDEC OUTPUT i"]
    B -->|"parser"| D["VDEC"]
    B -.->|"DQBUF i → UVC QBUF i"| U
    D -->|"YM12 / DMA-BUF"| H["HCODEC"]
    H -->|"H.264"| W["WebRTC"]
```

第二版把每个有效 JPEG 从 UVC 的 MMAP 缓冲复制到 VDEC 输入槽，包括后来被更新帧替换的 JPEG。新方案由 VDEC 分配压缩缓冲，导出 DMA-BUF 给 UVC。两个队列用相同的编号指向同一份存储。USB 驱动仍需处理数据包，CPU 仍要检查 JPEG 头尾、管理队列和发送网络包。这里消除的是引擎里的整帧 JPEG 复制。无法据此推断 USB 控制器到编码器全程零复制。

1. 仅读取已打开、非阻塞的 uvcvideo 描述符。要求 1920×1080、MJPG、30 或 60 Hz。启动时复查采集格式、帧率和缓冲大小，不写采集参数。
2. 解码器的 MJPG 格式固定为 1 MiB。用 `CREATE_BUFS` 单独增加槽容量，回读 `G_FMT` 并检查每个导出的长度。当前 N1 驱动的格式超过 1 MiB 会将内部 FIFO 从 2 MiB 增至 16 MiB。格式变化、槽数不符、导入失败或摄像头声明的容量超过 4 MiB 都会中止。
3. UVC 出队后核对编号、描述符、长度、序号与时间戳。仅在 DMA-BUF CPU 读同步区间内检查基线 4:2:2 采样和 JPEG 结束标记。为解析器预留 1,543 字节，有效 JPEG 最大 1,047,033 字节。无效帧直接归还，连续或累计出现异常时按引擎保护规则停止。
4. VDEC 提交后必须等同一输入槽完成 `DQBUF(OUTPUT)` 才能归还 UVC。等待解码结果期间，新帧可以替换尚未提交的旧帧。四个解码输出槽仍由 HCODEC 通过三平面 DMA-BUF 读取。正常退出尝试停流、解除导入，启动中途失败也会清理已申请的 UVC 队列。

## 可省多少搬运

下表只复算[第二版实拍记录](uvc-direct-v2.jsonl.gz)中直采到本机的两组重复试验，未计入 WebRTC。每秒搬运量按有效输入总字节除以输入帧数，再乘标称采集频率。旧记录缺少每个被跳过帧的大小。

| 输入 | 输入帧 | H.264 输出帧 | 调度跳过 | 原 JPEG 复制量 | 平均解码耗时 |
|---|---:|---:|---:|---:|---:|
| 1080p30 | 480 | 480 | 0 | 6.265 MiB/s | 26.818 ms |
| 1080p60 | 960 | 599 | 361 | 12.529 MiB/s | 26.741 ms |

这些数字只表示可以移除的用户态复制量。网络带宽、CPU、延迟和最终帧率都要另测。60 fps 每帧只有 16.67 ms 的时间，单路串行 VDEC 仍然超出预算。旧直采在 60 Hz 输入时实测约 37.39 fps。

## 内存代价

设 U 为按页对齐的采集 `sizeimage`，单位 MiB。旧路径按两个 UVC 槽加一个 VDEC 槽估算，共 2U + 1。新路径为 N × max(U, 1)，30 Hz 用两槽，60 Hz 试用三槽为待提交帧留出空间。下表只计算压缩缓冲，排除 USB 传输、解析器 FIFO、原始像素、编码器和映射开销。

| U | 旧总量 | 新总量 30 / 60 | VDEC 连续存储增量 30 / 60 |
|---:|---:|---:|---:|
| 1 MiB | 3 MiB | 2 / 3 MiB | +1 / +2 MiB |
| 2 MiB | 5 MiB | 4 / 6 MiB | +3 / +5 MiB |
| 4 MiB | 9 MiB | 8 / 12 MiB | +7 / +11 MiB |

采集卡实际声明的容量及分配器的 CMA 消耗待核实。即使总量下降，连续内存压力也可能增加。将来应先测同为两槽的 30 Hz，60 Hz 还需增加三槽复制对照，分离队列深度的影响。

## 离线复现

从本目录的干净副本开始，按[构建说明](ARCHITECTURE.zh-CN.md)配置 Rust 离线依赖、交叉工具链、QEMU 和脚本里的库路径。使用[服务源码](n1-codec-source.tar.gz)依次应用[直采第二版](uvc-direct.patch)与本补丁。无需控制台补丁。服务代码和测试沿用 AGPL-3.0-only，内核驱动仍为 GPL-2.0。

```sh
mkdir service offline
tar xzf uvc-shared-tests.tar.gz -C offline
python3 offline/analyze.py uvc-direct-v2.jsonl.gz > budget.json
cmp budget.json uvc-shared-budget.json
tar xzf n1-codec-source.tar.gz -C service
cd service
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
git apply --check ../uvc-direct.patch
git apply ../uvc-direct.patch
git apply --check --whitespace=error-all ../uvc-shared-input.patch
git apply --whitespace=error-all ../uvc-shared-input.patch
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash ../offline/check.sh
```

- 本机 13 项、独立 WebRTC 回环 1 项、ARM64 QEMU 13 项通过，静态 ARM64 引擎构建成功。回环只检查传输。
- 测试脚本仅在临时源码副本的测试程序中拦截 ioctl 和 poll。以匿名内存模拟缓冲，用 24 字节的标记数据检查传递顺序，不解码真实 JPEG。本机与 ARM64 各跑两档，每档 12 个场景。正常场景输入 120 个缓冲，破坏一个结束标记，119 次提交全部归还。模拟多到一帧时再跳过一帧，118 次提交全部归还。两种情形引擎复制计数均为零。
- 每档还覆盖格式漂移、解码槽不足、拒绝导入、采集槽不足、部分入队失败、启动失败、错误描述符、越界长度、错误归还编号和读同步失败。另测了 6 个命令行拒绝条件。模拟无法验证真实缓存一致性、硬件时序、画质或设备恢复。

## 后续实机验收条件

仅供获准的空闲实验机。沿用原有独占锁、已验证模块、限时监督和恢复检查。显式参数为 `--mode=hardware --uvc=fd:N --capture-limit=240 --uvc-shared`，N 由父进程传入，允许 1 至 3600 帧。帧数限制不能代替外部超时。省略共享参数即走原直采复制路径。

记录 `SHARED 槽数 sizeimage 总映射字节` 和 `INPUT 共享标记 复制字节 提交字节 提交帧 归还帧 停流成功`。要求复制为零、提交与归还一致、停流成功且出现 `DETACH 1`。另核对 UVC 序号、丢帧、PSS、CmaFree、CPU、编码码率和浏览器呈现帧率。任意导入或清理异常均需停止，恢复原驱动并确认 1080p30。上游接口只能说明设计依据，目标内核的实际兼容性仍需验证。

[Linux v6.18 UVC](https://github.com/torvalds/linux/blob/v6.18/drivers/media/usb/uvc/uvc_queue.c#L222-L241) · [vb2-vmalloc](https://github.com/torvalds/linux/blob/v6.18/drivers/media/common/videobuf2/videobuf2-vmalloc.c#L346-L410) · [vb2-dma-contig](https://github.com/torvalds/linux/blob/v6.18/drivers/media/common/videobuf2/videobuf2-dma-contig.c#L403-L485) · [N1 VDEC](n1-gxl-mjpeg-decoder-experimental.patch)
