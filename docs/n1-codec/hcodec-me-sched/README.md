# High ME thresholds and CPU scheduling / ME 高阈值与线程调度

[中文](../HCODEC-ME-SCHED.zh-CN.md) · [English](../HCODEC-ME-SCHED.md) · [Summary / 汇总](summary.json) · [Chart / 图表](me-sched.svg)

## Offline verification / 离线验证

Run `python3 -B verify.py` here with Linux, Python 3.10+, Git, shell, sha256sum and a C compiler. This reconstructs the module, engine and harness sources in a temporary directory. It checks the hashes, compiles the actual ME selector with boundary tests, runs isolated scheduling and rollback tests, and validates numeric timing, CPU readback, QP replay, camera, browser, CMA, sender and restoration records. It compares regenerated statistics and the chart against the archived files. No board, credentials or module loading needed.

本目录运行 `python3 -B verify.py`。需要 Linux、Python 3.10+、Git、shell、sha256sum 和 C 编译器。离线脚本重建源码、检查摘要、编译实际 ME 选择函数并测试边界，核验调度和回滚逻辑、码控、逐帧时间戳、浏览器、CMA、队列与恢复记录，再复算图表和统计。无需登录设备或加载内核模块。

## Patch order / 补丁顺序

1. Start with the [instrumented buffer-return experiment](../hcodec-egress/README.md). Use its measured `return.patch` and `egress-engine.patch`. The previous lightweight alternatives lack required probes.
2. Apply [me-high.patch](me-high.patch) last to the kernel tree. The GPL-2.0 selector allows four additional values in the low 12 bits of the final P1 step-2 write. Zero and unsupported values keep the incoming word. See [source hashes](source.sha256). Build on the matching 6.18.65-ophub ARM64 headers and Module.symvers with GNU Arm 15.3.Rel2. MODPOST and ABI passed with existing missing-prototype warnings. The measured module digest is in [manifest](manifest).
3. Apply [worker.patch](worker.patch) in a separate lab harness directory containing the four scripts from `hcodec-egress`. It changes only the experiment controller and measurements. The ARM64 engine is byte-identical to the previous test. The controller requires a matching hardware lease, exact verified artifacts, exclusive idle access, guarded rollback, a watchdog and the local Chrome receiver. It is intended for the prepared lab target only.
4. Arm code = 600 + 10 × mode + threshold index. Indices 0–4 mean 160, 192, 224, 256, 320. Mode 0 uses defaults, 1 pins CPU 1, 2 sets nice −5, 3 applies both. A pair concatenates two three-digit codes. The controller checks exactly one factor differs within each pair, fixes vmalloc, queue depth 8 and zero injected pauses, and rejects mismatched readback.

先还原上轮带计时的完整内核和引擎，内核最后叠加 `me-high.patch`。新增四个值只影响 P1 的 ME 第 2 步低 12 位，默认不覆盖原值。另在上轮实验脚本目录应用 `worker.patch`。引擎未重新编译，复用上一轮通过验证的同一二进制。运行环境需要已匹配的硬件独占锁、临时目录、自动回滚、超时保护和独立浏览器，不用于常驻部署。组编号等于 600 加模式乘 10 再加阈值序号。序号 0–4 对应 160、192、224、256、320，模式 0 为默认，1 为仅绑 CPU 1，2 为仅 nice −5，3 为两者同时使用。两组三位数字拼成一次测试，控制器检查组内只有一个因素改变。

## Numeric records / 数字记录

[Earlier timing fields](../hcodec-egress/README.md) are unchanged. The worker is identified by its encoder record, child task directory and thread name. After frame 0, the controller checks SCHED_OTHER, nice 0 and CPUs 0–3 before changing only the selected thread. It reads back the settings at both ends of the measurement window. Thread termination removes the temporary policy. No system-wide scheduler or IRQ changes.

`worker` records report allowed CPUs, nice and scheduling class. `coverage.cpu` counts actual switch-ins per CPU. `changes` counts successive switch-ins on different CPUs, divided by switch-ins minus one in the summary. These are whole-thread observations, not per-frame migration counts. Wake-to-run is the interval from wakeup to first observed switch-in in the P1 return window. IRQ-to-return measures a separate kernel interval and includes scheduling. The trace instance uses 4096 KiB per CPU. Raw logs contain numeric metrics and categorical labels only.

沿用上轮记录格式。第 0 帧后按引擎子进程、线程名和日志确认编码线程，校验普通调度、原始 CPU 集合与 nice。仅对该线程应用候选参数，在起始和第 3601 帧读回，进程结束即失效。`coverage.cpu` 记录各核实际调入次数，换核率为相邻两次调入位置不同的次数除以调入总次数减一。该统计覆盖整个线程，不等于每帧迁移率。用户线程的唤醒等待与驱动中断到函数返回属于两个不同区间。每核隔离跟踪缓冲为 4096 KiB。
