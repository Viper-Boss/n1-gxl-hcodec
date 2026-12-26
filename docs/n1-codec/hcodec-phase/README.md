# N1 GXL · P1 保护、让行与 OUTPUT / P1 protection, deferral and OUTPUT

[中文](../HCODEC-PHASE.zh-CN.md) · [English](../HCODEC-PHASE.md) · [Kernel](kernel.patch) · [Engine](engine.patch) · [Harness](lab.patch) · [Summary](summary.json)

## 离线复核 / Offline verification

在完整仓库的本目录运行。需要 Linux、Python 3、Git、C 编译器、UBSan 与 sha256sum。有 Node.js 时另测历史浏览器逻辑。无需设备和 root。重建源码、检查哈希、回放逐帧数据，复算汇总和图。

Run here in a full checkout with Linux, Python 3, Git, a C compiler, UBSan and sha256sum. Node.js additionally exercises an earlier viewer policy. No device or root needed. Reconstruct patched sources, check hashes and regenerate statistics and chart.

```sh
python3 -B verify.py
python3 -B timings.py > all-p.csv
python3 -B timings.py --late-only > late-p.csv
```

## 补丁顺序 / Patch order

先按[上轮步骤](../hcodec-yield/README.md)重建到 adjacent.patch，再应用本目录 kernel.patch、engine.patch 和 lab.patch。sources() 给出完整顺序。二进制不公开。其他设备仍需独立检查内核 ABI、符号、固件和回滚能力。仅允许在硬件空闲、有超时保护的独立会话中测试。

Reconstruct the [previous series](../hcodec-yield/README.md) through adjacent.patch, then apply kernel.patch, engine.patch and lab.patch here. See sources() for the full order. No binaries included. Independently check target ABI, symbols, firmware and rollback capability. Use idle hardware and a bounded session.

| Pair | choice | CPU flags | Arms |
|---|---|---|---|
| 0 | 994995 | 0, 3 | R, SN |
| 1 | 996997 | 7, 11 | P, A |
| 2 | 998995 | 15, 3 | PA, SN2 |

manifest 对应首对，后续只改 choice 和对应摘要。CPU 标志各位分别为 1 开启让行、2 将软解 nice 调整至 +3、4 保护 IDR/P1、8 根据剩余时间决定暂停。只接受表中的配置，仅在合成测试启用。

The manifest covers pair 0. Only choice and its hash change. Bits 1, 2, 4 and 8 enable deferral, software nice +3, IDR/P1 protection and adaptive pause selection. Only the listed combinations are accepted in the synthetic harness.

## 记录 / Evidence

- run*.jsonl.gz 沿用[上轮格式](../hcodec-yield/README.md)。所有组都记录前序类别。cpustats 增加保护区间命中数、保护区间暂停数、总暂停次数和累计请求微秒。实际暂停以 ns 计。
- run*.jsonl.gz extends the [previous schema](../hcodec-yield/README.md). All arms include adjacent labels. cpustats adds protected hits, protected pauses, pause count and requested µs. Actual pause time is in ns.
- outputs 数组依次是帧序号、OUTPUT 进入/回调/退出、回调内调度等待计数器增量、回调内切换次数、整段切出次数、整段离核时间、回调内离核时间、可运行离核时间，再接编码线程首次等待期间容器管理、系统服务、监控、网络管理和存储上下文耗时。后五项与 OUTPUT 是不同时间窗口，不能相加。
- outputs contains frame index, OUTPUT entry/callback/exit durations, callback run-delay counter delta and switch count, whole-call switch-out count, off-CPU duration, callback overlap, runnable off-CPU duration, then runtime, service, monitoring, network and storage time during the **first encoder wake wait**. Those last five values cover a different interval from OUTPUT.
- 逐帧 CSV 时间为毫秒，未配对留空。原始跟踪时间为纳秒。scalar、out、chrome、map、mb 是离线解码的数值产物，重新复解需重新生成合成码流。本包不含画面、线程名或 PID。
- CSV timings use ms and blanks for missing pairs. Raw trace timings use ns. The scalar, out, chrome, map and mb artifacts are numeric decoder outputs. Fresh decoding needs new synthetic taps. Published records omit images, task names and PIDs.
