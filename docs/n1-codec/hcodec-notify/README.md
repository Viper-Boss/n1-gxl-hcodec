# N1 GXL · poll / wake timing

[中文报告](../HCODEC-NOTIFY.zh-CN.md) · [English](../HCODEC-NOTIFY.md) · [Kernel](kernel.patch) · [Engine](engine.patch) · [Harness](lab.patch) · [Summary](summary.json)

## 离线复核 / Offline verification

在完整仓库的当前目录使用 Linux、Python 3、Git、C 编译器、UBSan 和 sha256sum。无需 root 或视频设备。使用验证器重建候选源码、校验摘要、回放回滚与抢占测试、重算图表和报告。导出文件使用毫秒，空单元格代表无法配对，不能当成零。

Run from this directory in a full checkout on Linux with Python 3, Git, a C compiler, UBSan and sha256sum. No root or device needed. Verification reconstructs sources, checks hashes, exercises recovery and interrupted waits and regenerates statistics and chart. CSV uses milliseconds. Blank cells denote missing observations.

```sh
python3 -B verify.py
python3 -B timings.py > all-p.csv
python3 -B timings.py --late-only > late-p.csv
```

## 实验顺序 / Treatments

在[上轮 CMA](../hcodec-cma/README.md) 的补丁链之后应用 kernel.patch、engine.patch、lab.patch。按上轮方法构建，先验证目标内核配置、符号表和固件。实机只在设备空闲时临时运行，每对结束复原。实验选择码 960 加位掩码，1 为同步唤醒提示，2 为持续注册 epoll，4 为 1 ms 公平调度时间片。choice 按顺序为 960961、962964、967960、964962。后两对额外应用 wide.patch，仅在停流后解析时扩大查找范围。严禁将实验摘要当作跨内核兼容性证据。

Follow the [CMA baseline](../hcodec-cma/README.md) with kernel.patch, engine.patch and lab.patch. Use the existing build procedure with matching headers, symbols and firmware. Each pair runs under an idle hardware lease with rollback. Codes add a bitmask to 960. Bit values 1, 2 and 4 select the synchronous wake hint, persistent epoll and 1 ms fair slice. Choices were 960961, 962964, 967960 and 964962. Apply wide.patch for the last two pairs. It widens the offline lookup after streaming stops. Test hashes do not establish ABI compatibility elsewhere.

## 字段 / Fields

flow.batch 每行对应一个 P 帧。按顺序为帧号、CAPTURE 完成调用耗时、poll 返回、发起唤醒、进入可运行队列、第一次切入、末次内核就绪、切入次数、切出次数、可运行切出次数、带 + 标记的抢占次数、可运行离开 CPU 的配对总时长、全部配对离开时长、就绪标记个数。原始时间单位 ns，零点为进入 CAPTURE 完成调用。更早的唤醒可为负。时间区间可能重叠。线程标识与内存地址只在设备内短暂匹配。没有上传视频、模块、账号或凭据。

Each flow.batch row contains frame index, CAPTURE completion call duration, return to userspace from poll, waking, runnable, first switch-in, last kernel ready check, switch-ins, switch-outs, runnable switch-outs, explicit + preemptions, paired runnable time off CPU, all paired time off CPU and ready marker count. Raw times use ns relative to entry into CAPTURE completion. Early wakes can have negative offsets. Intervals overlap. Thread IDs and addresses are matched only on the device. No media, binaries or credentials are included.
