# N1 GXL · 事件让行与提交时序 / Event deferral and submission timing

[中文](../HCODEC-EVENT.zh-CN.md) · [English](../HCODEC-EVENT.md) · [Kernel](kernel.patch) · [Engine](engine.patch) · [Harness](lab.patch) · [Data](summary.json)

## 离线复核 / Offline verification

在完整仓库本目录、Linux 下运行。需要 Python 3、Git、C 编译器、UBSan 和 sha256sum。Node.js 可额外验证早期接收器策略。无需设备和 root。

From this directory in a full checkout, use Linux with Python 3, Git, a C compiler, UBSan and sha256sum. Node.js also exercises earlier receiver logic. No device or root required.

```sh
python3 -B verify.py
python3 -B timings.py > all-p.csv
python3 -B timings.py --late-only > late-p.csv
```

先按[上一轮](../hcodec-phase/README.md)重建，再应用这里的 kernel.patch、engine.patch、lab.patch。完整顺序见 verify.py 的 sources()。同一份可执行文件按表切换，首对 manifest 用于核验源码，其余两对更新 choice 与相应校验和。补丁仅供实验，须单独核对目标 ABI、固件和符号，并保证硬件空闲、限时和自动恢复。

Reconstruct the [previous series](../hcodec-phase/README.md), then apply kernel.patch, engine.patch and lab.patch here. See sources() in verify.py. The manifest describes the first pair. Only choice and its digest vary across pairs. These experimental patches require independent target ABI, firmware, symbol, idle, timeout and rollback checks.

| Pair | choice | N1_CPU_TRIAL | Arms |
|---|---|---|---|
| 0 | 994995 | 0, 3 | R, SN |
| 1 | 996997 | 2, 17 | N, E |
| 2 | 998995 | 19, 3 | NE, SN2 |

## 字段 / Fields

- 沿用上一轮逐帧结构，cpustats 增加事件唤醒、超时、状态已变和其他返回次数。submissions 每行是帧号、QBUF 调用到驱动、驱动到 VB2、放入就绪队列、就绪到 device_run、派发到工作线程、就绪到驱动返回、返回用户态、工作线程启动相对用户态返回的有符号时间，随后是嵌套 PID 命名空间主线程和其他线程、主机主线程和其他线程、未知任务五项耗时。最后五项统计首次唤醒后的等待，独立于提交路径。原始时间为 ns，CSV 为 ms，未配对留空。
- The earlier per-frame schema is extended with woken, expired, raced and interrupted counts in cpustats. Each submissions row contains frame index, QBUF entry, driver to VB2, enqueue, ready to device_run, dispatch to worker, ready to driver return, exit to userspace, signed worker start relative to userspace return, then nested PID namespace leader and nonleader, host leader and nonleader, and unknown time. These last five buckets cover the first wake wait independently of submission. Raw durations use ns, CSV uses ms and blanks for missing matches.
- 仅发布数值。重新解码需要本地合成码流，复核已有数值无需画面、任务名、PID 或浏览器登录。
- Numeric records only. Repeating the decode requires synthetic bitstreams. Verifying existing metrics needs no images, task names, PIDs or browser login.
