# ME 160 · Buffer return and WebRTC / 缓冲归还与发送队列

[中文](../HCODEC-EGRESS.zh-CN.md) · [English](../HCODEC-EGRESS.md) · [Summary / 汇总](summary.json)

## Reproduce offline / 离线复核

Run `python3 -B verify.py` here with Linux, Python 3.10+, Git, shell, sha256sum and a C compiler. It reconstructs the pinned kernel and engine trees, checks the two reduced patches in both directions, applies and verifies the instrumented patches, exercises selectors and rollback, replays rate control and computes the summary and graphic. This requires no target device. It does not build or load modules.

在此目录运行 `python3 -B verify.py`，需要 Linux、Python 3.10+、Git、shell、sha256sum 和 C 编译器。离线复核重建源码，检查精简补丁的应用与撤销、计时版摘要、回滚逻辑、码控、各段时间、队列、图表和汇总。不会连接设备或加载模块。

## Candidate files / 候选文件

- The kernel base ends at [threshold.patch](../hcodec-me-sweep/threshold.patch). Against that tree apply either [return.patch](return.patch) for the measured GPL-2.0 build or [capture-only.patch](capture-only.patch) for review. The latter excludes timing. Both keep the private hardware bitstream buffer. Only CPU-facing MMAP CAPTURE can use vmalloc. DMA-BUF input is unchanged.
- The engine base ends at [engine.patch](../hcodec-adaptive-idr/engine.patch). The independent AGPL-3.0-only [egress-engine.patch](egress-engine.patch) adds timing, optional lab queue depth and test-only pause injection. [queue-only.patch](queue-only.patch) is the alternative without instrumentation or injection. Use one patch per component. Reduced alternatives passed offline patch checks only. No production release changed.
- Board build used matching ARM64 6.18.65-ophub headers, Module.symvers, GNU Arm 15.3.Rel2, MODPOST and ABI checks. Existing prototype warnings remain. [Engine build](build-engine.sh) requires the previously prepared offline WSL dependency tree, Rust cross tools and QEMU. Native and ARM64 suites each passed 17 tests with one ignored. [Runtime hashes](manifest) identify the instrumented binaries. Build paths can affect digests.
- The lab requires the pinned hardware broker, stock modules, watchdog, exclusive idle lease, guarded temporary module swap, camera and local Chrome receiver. These scripts document this prepared target. Camera pairs used choice codes 560561, 565567 and 563561. Each code is 560 plus bit 0 for vmalloc, bit 1 for depth 8 and bit 2 for lab pauses. All arms fix ME 160. The injected pause only runs with the quality probe active. Do not use it for normal playback.

内核接在上轮阈值补丁之后，引擎沿用自适应 IDR 实验基线。每个组件只能选一个版本。带计时的两份补丁用于实机测试，两份精简补丁仅离线核验可应用和可撤销。设备与离线交叉编译环境需预先匹配，详见脚本和清单。实拍每对使用独占锁、空闲检查、超时保护、温度及 CMA 检查，结束后恢复原模块与 30 帧。选项为 560 加位标志，最低三位依次控制 vmalloc、8 帧队列和人为停顿。正常播放不应开启停顿。

## Record schema / 记录格式

- [Existing frame fields](../hcodec-adaptive-idr/README.md) retain their order. For scheduled P1, `edge.kernel` gives copy start, copy end, INPUT return start, CAPTURE return start and CAPTURE return end. `edge.user` gives last poll start/end, successful CAPTURE DQBUF start/end, INPUT DQBUF end, packet copy start/end, requeue end and pre-call timestamp. All use ns relative to input QBUF. Scheduler wake and switch-in events are filtered to the encoder worker. Use the first matching wake and subsequent switch within the return window. Scheduling overlaps buffer return. It is a separate view, never an additive component. The clock samples framing the call differ slightly from the internal elapsed timer. Signed tail and overlap values preserve this discrepancy.
- `sender.batch` rows begin with encoded index, push time relative to first PTS in µs, sampled pre-push depth and status (0 accepted, 1 full, 2 skipped awaiting IDR, 3 closed). Sent frames append push-to-pop, pop-to-pack, packing, write loop and longest inter-write interval in µs, packet count, successful writes and pause flag. The write loop includes scheduling and async waits. No packet contents or pixels are logged.

记录只含数字与固定分类。内核和用户态时间相对输入 QBUF，单位 ns。唤醒与缓冲归还可能重叠，只作旁路分析。不同取时点间的小偏差保留符号。发送记录依次为帧号、相对首帧 PTS 的入队时刻、入队前深度、状态，以及已发送帧的排队、打包前等待、打包、写包、最长相邻写入间隔、总包数、成功数和注入标记。发送侧时间单位 µs，写包包括异步等待与调度。
