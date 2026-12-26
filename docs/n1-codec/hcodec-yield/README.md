# GXL · 软件线程让行与编码尾部 / Software scheduling and encoder tail

[中文结果](../HCODEC-YIELD.zh-CN.md) · [English results](../HCODEC-YIELD.md) · [Kernel](kernel.patch) · [Engine](engine.patch) · [Lab](lab.patch) · [Summary](summary.json)

## 复核 / Verification

使用完整仓库，在本目录下执行。需要 Linux、Python 3、Git、sha256sum、C 编译器和 UBSan。安装了 Node.js 时还会复核上轮浏览器控制器。无需加载驱动、无需 root。

Use this directory in a full checkout. Requires Linux, Python 3, Git, sha256sum, a C compiler and UBSan. Node.js enables the previous viewer simulation. No kernel loading or root required.

```sh
python3 -B verify.py
python3 -B timings.py > all-p.csv
python3 -B timings.py --late-only > late-p.csv
```

## 候选 / Candidates

在[上轮压力实验](../hcodec-pressure/README.md)的已打补丁源码树上依次应用 kernel.patch、engine.patch、lab.patch，完整顺序见 verify.py 的 sources()。实验只在固定合成场景下启用。第一档 990 为 R，低两位用相对 990 的偏移表示。加 1 开启相位让行，加 2 开启软解 nice +3。保持全核和现有调度策略，进程退出即撤销。首对摘要见 manifest。二进制仅在实验设备验证，不能从本仓库的摘要推断其他设备 ABI 匹配。

Apply kernel.patch, engine.patch and lab.patch after the [pressure series](../hcodec-pressure/README.md). See sources() for exact reconstruction. The synthetic-only mask is the offset from 990. Add 1 for phase deferral, 2 for software nice +3. CPU masks and policy stay unchanged. Thread settings expire on exit. The manifest covers the first pair. Target ABI and firmware must be verified independently. Only run with idle hardware, a timeout and automatic rollback.

## 记录 / Evidence

- run*.jsonl.gz 存放数值与枚举。每个 segments 数组从编码帧号开始，后接软解、VDEC、控制器、其他 Python、SSH 占用，IRQ 到 tasklet、监控线程唤醒及运行、工作线程唤醒及运行和工作返回，最后是 CAPTURE 进入、回调、退出、OUTPUT、CAPTURE 内离核次数和离核时间。原始单位为 ns，CSV 为 ms，缺失留空。前五类是 occupancy 内已有类别的子集。
- Each segments row holds frame index, SW JPEG, VDEC, controller, other Python and SSH durations, IRQ-relative tasklet, monitor wake/run, worker wake/run and return offsets, CAPTURE entry/callback/exit, OUTPUT, off-CPU count and duration during CAPTURE. Raw timings are ns, CSV ms. Missing values stay blank. The first five durations subdivide the existing occupancy totals.
- cpuplan 保存软解设置回读，cpustats 记录任务数、命中数、累计和最长暂停时间。PID、进程名和画面不进入公开记录。scalar、chrome、out、map、mb 为合成码流复解数值。复核不依赖本地码流，重新解码需重新采集。
- cpuplan carries software readbacks. cpustats records jobs, hits, cumulative pause and longest pause. Published records omit task IDs, names and pictures. The scalar, chrome, out, map and mb files are numeric replay outputs. Verification uses these summaries. A fresh decode requires fresh synthetic taps.

## 反序复测 / Reversed pair

前两对的 choice 依次是 990991、992993。第三对 993990 额外应用 adjacent.patch，只在停流、关闭跟踪后处理原有调度事件。adjacent.manifest 与首对相比只允许 choice、trial.py 和 hc_trace.py 变化。CSV 的 previous_class 只在末对可用。该类别是编码线程首次切入时换下的任务，仅表示相邻关系，不给它分配整段等待时间。

Choices are 990991, 992993 and 993990. Apply adjacent.patch for the last pair. Its extra processing runs only after streaming and tracing stop. Only choice, trial.py and hc_trace.py differ in adjacent.manifest. The last pair adds previous_class to the CSV. It identifies the task switched out immediately before the encoder first runs, without assigning all waiting time to that task.

| Code | 类别 | Class |
|---|---|---|
| 0 | 缺测 | Missing |
| 1 | 空闲或内核常用线程 | Idle / common kernel threads |
| 2 | 引擎相关线程 | Engine-related |
| 3 | Python | Python |
| 4 | SSH | SSH |
| 5 | 容器管理进程 | Container runtime |
| 6 | 系统管理、日志 | System services and logs |
| 7 | 性能监视 | Monitoring |
| 8 | 网络管理 | Network management |
| 9 | 容器内其余任务 | Other container context |
| 10 | 其余系统服务 | Other system service |
| 11 | 其余分组 | Other group |
| 12 | 任务已退出或无法读取 | Gone / unavailable |

按固定前缀分类后，对未匹配者仅在停流后检查其进程分组。任务退出、名称截断或 PID 重用可能影响分类。两种归因方法分开保留，不能把最后切出的任务直接当成延迟原因。

Unmatched prefixes fall back to process group metadata after the run. Exit, truncated names and PID reuse can affect classification. Keep this separate from actual interval accounting.
