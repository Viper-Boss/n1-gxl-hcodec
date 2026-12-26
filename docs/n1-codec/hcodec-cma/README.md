# N1 GXL · CMA / P-frame timing

[中文报告](../HCODEC-CMA.zh-CN.md) · [English report](../HCODEC-CMA.md) · [Kernel](kernel.patch) · [Harness](lab.patch) · [Summary](summary.json)

## 离线复核 / Offline verification

在此目录用 Linux 运行。验证器只读数字记录，使用临时目录，不接触视频设备。需要 Python 3、Git、C 编译器、UBSan、sha256sum 和完整仓库。运行后可导出每张 P1 与所有超时 P 帧的分段数据。表内时间单位是毫秒，空值表示没有可匹配的调度事件。后三列和 dq_inside 是细分信息，不能重复相加。

From this directory in a complete checkout on Linux, use Python 3, Git, a C compiler with UBSan and sha256sum. Verification uses temporary files and no devices. The CSV includes each observed first P and every late P. Durations use ms. Blank scheduling cells have no matched pair. The final scheduling columns and dq_inside overlap the main stages.

```sh
python3 -B verify.py
python3 -B timings.py > all-first-and-late.csv
python3 -B timings.py --late-only > late.csv
```

## 补丁顺序 / Patch order

从 [上一轮](../hcodec-wake/README.md) 的 unbound 状态接续。verify.py 在临时目录重建之前的补丁链，再应用本目录的 kernel.patch 和 lab.patch，分别核对 kernel.sha256 与 manifest 中的源文件。驱动两个新增参数均默认关闭。实验使用 940941 和 942943 两组 choice，manifest 对应首组。二进制摘要只标识此次实测构建，不能用于替代本机内核 ABI 核验。

Continue from the unbound state in the [previous round](../hcodec-wake/README.md). The verifier replays the full patch stack before applying these two deltas, checks source hashes, runs recovery and trace tests and recomputes the report. Both new module flags default off. The choice files were 940941 and 942943, with the first recorded in manifest. Binary hashes identify the test build only. Check the exact local kernel ABI before any hardware work.

## 数据 / Records

run*.jsonl.gz 为两轮采样。ledger.ranges 按页面数、分配与归还时间排列，后两项是相对启动的微秒，stop_us 使用同一时基。CMA 页地址只在设备内临时匹配。edge、tail 和 resume 对应固定编号，extra 补齐其他 P1 与超时帧。以 frames 中实际关键帧标记以及 force.applied 分类。原始阶段时间为纳秒。没有上传采集画面、码流、登录信息或内核模块。

The run archives contain counters and relative timing. Ledger tuples give page count and allocate/release times in microseconds from the local start, on the same clock as stop_us. Page addresses are matched only on the device. Fixed indices use edge, tail and resume. Additional first and late P pictures use extra. Use actual frame key flags and applied force requests for classification. Raw stage durations are ns. Only numeric measurements and source are published. Stream hashes bind the offline quality and macroblock tables to a given synthetic run. Re-decoding requires reproducing the output locally.
