# Tail timing lab / 编码与写包尖峰实验

[中文实测](../HCODEC-TAIL320.zh-CN.md) · [English results](../HCODEC-TAIL320.md) · [Summary / 汇总](summary.json) · [Chart / 图](tail.svg)

## Reproduce offline / 离线复算

Run `python3 -B verify.py` in this directory on Linux with Python 3.10+, Git, a C compiler, sha256sum and the checked-out repository. No device or network required. It restores the [previous experiment](../hcodec-me-sched/README.md) in temporary directories, checks the kernel and engine source hashes, runs selector tests and five controller tests, checks the fixture, then recomputes the report JSON and chart. The offline check does not build or insert a kernel module.

在本目录运行 `python3 -B verify.py`。需要 Linux、Python 3.10+、Git、C 编译器和 sha256sum。脚本在临时目录恢复上一轮源码并依次应用补丁，检查摘要、选择器和五项控制器测试，再复核输入、时间戳、计数、回滚、统计和图表。离线验证无需上机，不会加载模块。

## Patch order / 补丁顺序

1. Apply [tail-kernel.patch](tail-kernel.patch) after the previous ME selector. The device build used the exact 6.18.65-ophub config and Module.symvers, GNU Arm 15.3.Rel2, MODPOST and ABI checks. Existing missing-prototype warnings remain. The optional `tail_highpri` is read-only at runtime. The same work item stays on one pool per module lifetime. The default uses schedule_work. The alternate uses system_highpri_wq. The driver measures its existing CAPTURE ioctl and work path. No firmware changes.
2. Apply [tail-engine.patch](tail-engine.patch) after the instrumented egress engine. The lab enables poll-first with `N1_TAIL_POLL=1` and 1350-byte packetization with `N1_TAIL_LAN=1`. Payload defaults to 1150. Retain 1150 for unverified path MTUs. The larger setting was tested only on this LAN with interface MTU 1500. The lab build prints extra timings to stderr and is unsuitable for unattended deployment.
3. Apply [tail-lab.patch](tail-lab.patch) after the earlier worker patch. Add [replay.py](replay.py) and decompress [scene.bin.gz](scene.bin.gz) to scene.bin in an isolated working directory. The fixture contains only 12 generated images with little-endian 32-bit byte lengths. [fixture.py](fixture.py) documents generation with Pillow 12.3.0. The archived bytes are authoritative across encoder versions. The [manifest](manifest) identifies the measured artifacts. The host launcher, Chrome viewer, time limits, hardware lease and rollback follow the previous controlled lab. Neither a camera stream nor an account is needed for the replay.

内核在上一轮 ME 选择补丁后叠加 tail-kernel，默认工作队列不变。新参数只允许加载时选择，避免工作项运行中切换队列。实机构建使用匹配的配置、符号表和 GNU Arm 15.3.Rel2，MODPOST 与 ABI 通过，原有函数声明告警仍在。引擎在上一轮计时版后叠加 tail-engine，两项开关默认关闭。1350 字节只在本轮 MTU 1500 的局域网验证，路径不明时保留 1150。实验版包含逐帧日志，不适合直接常驻。控制器在上一轮 worker 补丁后应用 tail-lab，使用独立目录中的 replay.py 和解压得到的 scene.bin。压缩包只含合成图，字节长度为小端 32 位。生成脚本用于说明图像构造，复现实验请使用归档字节，避免 JPEG 库版本差异。沿用临时硬件独占锁、看门狗、浏览器和恢复流程。

## Record layout / 记录说明

The pair codes are 700701, 702700, 700704 and 707700. Each three-digit arm is 700 plus a bit mask. Bit 0 enables poll-first, bit 1 selects high-priority kernel work, bit 2 selects larger RTP payloads. The pilot stopped before the second arm. Its [manifest](pilot.manifest) differs in the controller and reader only. The formal reader checks worker settings at startup and index 2071. It samples 16 scheduled P1s, while the original refresh cadence continues to shutdown. Later forced pictures outside this window are counted in the summary's extra group. The reader retains historical uvc field names for replay counters.

每对编号由两个三位档号拼接。档号等于 700 加掩码，位 0 为先 poll，位 1 为高优先级工作队列，位 2 为大 RTP 负载。首轮仅完成首档数据收集，未通过样本数检查。正式脚本在启动和第 2071 帧核验线程设置，固定统计 16 张 P1，后续刷新继续执行并归入 extra。保留原先的 uvc 字段名用于合成输入计数。

- `tail.work` and `tail.dq` contain start/end ns relative to QBUF, runnable delay ns and switch count. Work starts at dispatch request and ends at entry, but its delay and switch counters cover work entry through the pre-copy measurement. DQ covers the inner driver call. `off` and `on` are encoder thread switch timestamps during the successful userspace CAPTURE dequeue.
- `bins` contains encoded index, sender thread CPU µs, counts below 250 µs, 250–999 µs, 1–3.999 ms and at least 4 ms, followed by the configured payload limit. See [earlier fields](../hcodec-egress/README.md) for sender and edge records.
- work 和 dq 的前两项为相对 QBUF 时间戳，后两项为可运行等待增量和切换次数。work 前两项是入队与执行入口，计数覆盖执行入口至复制前。dq 计数覆盖驱动内层。off、on 为成功出队期间编码线程切出与调入时间戳，均为纳秒。bins 按顺序记录帧号、发送线程 CPU 微秒、四档写包间隔计数和负载上限，分界为 250、1000、4000 微秒。
