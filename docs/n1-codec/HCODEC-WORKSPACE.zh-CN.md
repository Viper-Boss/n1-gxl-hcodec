# N1 直采链路的 HCODEC 紧凑工作区

[English](HCODEC-WORKSPACE.md) · [驱动补丁](n1-hcodec-compact-workspace.patch) · [离线数据与源码摘要](workspace-tests/results.json) · [测试源码](workspace-tests/verify-workspace.py)

**默认关闭，未在 N1 加载。** 每个符合条件的编码会话向 DMA 分配器请求的连续工作区从 20 MiB 降到 17 MiB，申请量减少 15%（4 KiB 页下从 5120 页降到 4352 页）。这是驱动代码及模拟分配器给出的请求大小。实际 CMA 占用、整机可用内存、CPU、温度、码率、延迟、稳定性和帧率仍需实测。补丁独立于 [3390 服务候选](UVC-IMPORTS.zh-CN.md)，不修改 OneKVM、启动项、固件或 DTB。

## 哪块内存能省

```mermaid
flowchart LR
  U["USB 采集卡"] -->|MJPEG| V["VDEC 硬解"]
  V -->|Y / U / V 三平面 DMA-BUF| E["HCODEC 硬编"]
  W["编码器私有工作区<br/>20 → 17 MiB"] --- E
  E -->|内部 1 MiB 码流区| C["V4L2 CAPTURE 队列"]
  C --> R["WebRTC"]
```

三平面 YUV420M 直接给出输入平面的 DMA 地址。该编码请求没有启用缩放，因此候选去掉了私有工作区内的 3 MiB 缩放暂存区，把后面的两块数据一起前移。VDEC 的四个输出槽、DMA-BUF 索引、像素格式、参考帧和码流拷贝均维持原样。下表为相对工作区起点的字节偏移，结束位置不计入区间。

| 用途 | 原布局 | 紧凑布局 |
| --- | --- | --- |
| DCT | `0x0000000–0x0800000` | 保持 |
| 两组参考帧 | `0x0800000–0x0b00000`、`0x0b00000–0x0e00000` | 保持 |
| 辅助区 | `0x0e10000–0x0ed0000` | 保持 |
| 编码器内部码流区 | `0x0f00000–0x1000000` | 保持 |
| 缩放暂存 | `0x1000000–0x1300000` | 删除，缩放请求返回 `-EINVAL` |
| 宏块统计 | `0x1300000–0x13a0000` | `0x1000000–0x10a0000` |
| 码率控制 | `0x13b0000–0x13b2000` | `0x10b0000–0x10b2000` |
| 总申请上限 | `0x1400000` | `0x1100000` |

1920×1080 按 1088 行处理，每组参考帧占 3,133,440 字节，距 3 MiB 上限余 12,288 字节。8160 个宏块按每块 80 字节计，统计区需要 652,800 字节，页对齐后恰好占满 655,360 字节。驱动在 `INFO_DUMP_START_ADDR`、`H264_ENC_CBR_TABLE_ADDR` 和 `H264_ENC_CBR_MB_SIZE_ADDR` 使用新地址。模拟测试无法排除固件存在固定偏移或额外写入的风险。

模块参数 `compact_v4l2_cma` 默认为关，权限 `0444`。只有显式开启、设备树匹配 `amlogic,meson-gxl`、V4L2 三平面输入、使用动态 CMA 且未启用 GE2D 时才使用小布局。三平面判断覆盖所有该格式的客户端，驱动不会识别具体上游进程。字符设备、其他格式和保留内存路径沿用原布局。原实例数量检查仍按 20 MiB 计算。申请失败会报错，不会自动重试大布局。

之前的 [CAPTURE vmalloc 实验](ARCHITECTURE.zh-CN.md) 改变的是独立输出队列的内存来源。两者可叠加打补丁，现阶段不能据此声称节省了 4 MiB 物理内存。

## 证据与边界

- 历史归档里单独的紧凑候选已用 6.18.65-ophub 头文件、Module.symvers 和 Arm GNU 15.3.Rel2 完成 MODPOST。此次核对了 AArch64 ELF、`vermagic`、`DMA_BUF` 和归档内 7 个构建输入与补丁重放结果（统一 LF）。历史日志有 13 条缺少函数原型的警告，缺少 vmlinux 跳过 BTF。本机 WSL 缺该内核头文件，未重新编译内核模块，也未发布二进制。
- 测试从打过补丁的驱动提取实际布局、实例创建、提交检查、分配记录和释放片段。内核队列、映射、DMA 和硬件以桩函数代替。每次运行覆盖 64×64 到 1920×1088 的全部 476,577 种偶数宽高，分别使用两种布局，共 953,154 个配置。另测 32 种开关组合、忙碌、分配失败、超限尺寸及缩放拒绝。保留内存仅检查布局选择。
- 原生 ASan/UBSan 与 QEMU AArch64 均通过。叠加 vmalloc 补丁的源码也通过同一工作区测试，两种叠加顺序得到相同源码。测试没有执行 vmalloc、真实中断、寄存器或固件，组合模块尚未构建。六个故意引入的错误都触发断言，覆盖格式门控、区域重叠、统计区过小、缩放保护、释放长度和申请页数。

## 离线复现

在干净的 Linux 临时目录，从本仓库根目录执行。需要 Python 3、Git、GCC、ARM64 交叉编译器、对应静态 libc 和 qemu-aarch64。以下命令不安装或加载模块。

```sh
set -eu
tmp=$(mktemp -d)
git archive HEAD venc-h264 docs/n1-codec/n1-gxl-h264-planar-input-experimental.patch \
  docs/n1-codec/n1-hcodec-compact-workspace.patch docs/n1-codec/workspace-tests \
  docs/n1-codec/n1-hcodec-capture-vmalloc-experimental.patch > "$tmp/source.tar"
cd "$tmp"
tar xf source.tar
d=docs/n1-codec
git apply "$d/n1-gxl-h264-planar-input-experimental.patch"
git apply "$d/n1-hcodec-compact-workspace.patch"
python3 "$d/workspace-tests/verify-workspace.py" venc-h264 --sanitize
python3 "$d/workspace-tests/verify-workspace.py" venc-h264 --arm64
python3 "$d/workspace-tests/test-workspace-faults.py" venc-h264
python3 "$d/workspace-tests/test_workspace_trace.py"
```

可另取干净目录，在运行测试前叠加 [CAPTURE 补丁](n1-hcodec-capture-vmalloc-experimental.patch)。若已有与目标内核匹配的 ARM64 构建树及工具链，可在打好补丁的临时目录执行 `make -C "$KDIR" ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" M="$PWD/venc-h264" modules`。需核对生成的头文件、配置、符号表、架构、编译器、MODPOST 和模块元数据。WSL 自身的内核头文件不适用。

## 后续实机验收条件

先核对设备树匹配、4 KiB 页、内核配置和现用模块，保持 CAPTURE 分配器、源图、帧率、码率与 GOP 不变。获准后，先用同一组 1080p I420 合成输入按关、开、关顺序验证。每轮单独记录实际申请、完整释放、码流可解性、帧数、画质、时延分布、错误、温度和恢复状态。任何超时、越界迹象、异常释放或驱动告警都应中止并恢复原模块。通过后再单独评估实拍与 WebRTC。

[只读解析器](workspace-tests/workspace_trace.py) 接受隔离的 ftrace 文本快照，要求保留计数头且仅含 `cma_alloc_finish` 和 `cma_release`。例子为 `python3 workspace_trace.py snapshot.txt --mib 17 --pool linux,cma --count 1`。它检查丢事件、失败、长度、起始页和配对，只输出大小与次数。并发的同尺寸分配可能混淆归属，需要独占测试窗口并另核对驱动事件。不要公开原始地址或画面。
