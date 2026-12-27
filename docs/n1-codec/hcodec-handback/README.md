# N1 GXL · 完成通知与只读观察 / Completion and readiness observers

[中文](../HCODEC-HANDBACK.zh-CN.md) · [English](../HCODEC-HANDBACK.md) · [Kernel](kernel.patch) · [Engine](engine.patch) · [Harness](lab.patch) · [Summary](summary.json)

## 离线复核 / Offline checks

在完整仓库本目录使用 Linux、Python 3、Git、C 编译器、UBSan 和 sha256sum，无需 root 或 N1。有 Node.js 时额外验证历史浏览器策略。重建源码、核对哈希、逐帧校验、复算图表与统计。

Run here in a full checkout with Linux, Python 3, Git, a C compiler, UBSan and sha256sum. No root or N1 required. Node.js exercises an earlier viewer policy when present. Reconstruct the sources, check hashes, validate frames and reproduce the chart and summary.

```sh
python3 -B verify.py
python3 -B evidence.py
python3 -B timings.py > all-p.csv
python3 -B timings.py --late-only > late-p.csv
```

在[上一轮](../hcodec-event/README.md)补丁之后依次应用 kernel.patch、engine.patch、lab.patch。详见 verify.py 的 sources()。manifest 对应首对，其余两对只改 choice 和相应哈希。测试限定合成源、单编码上下文和单张在途帧，须独立验证 ABI、固件、空闲和恢复能力。请勿用试验模块替换开机驱动。

Apply kernel.patch, engine.patch and lab.patch after the [previous series](../hcodec-event/README.md). See sources() in verify.py. The manifest covers pair 0. Only choice and its digest change. Requires synthetic input, one encoder context and one in-flight frame. Check ABI, firmware, idle state and restoration before any hardware trial. Keep the experimental module out of boot configuration.

| Pair | choice | N1_CPU_TRIAL | Arms |
|---|---|---|---|
| 0 | 994995 | 0, 2 | R, N |
| 1 | 996997 | 3, 19 | SN, NE |
| 2 | 998999 | 33, 35 | V, VN |

- handbacks 依次记录帧号、OUTPUT 归还开始、最终 poll 回调进入、就绪检查结束、计时标记结束和五类主机任务占用。前四个时间以 CAPTURE 归还入口为零点，原始单位 ns。分类只计编码线程首次可运行后至切入的配对区间。CSV 使用 ms，未配对留空。
- Each handbacks row contains frame index, OUTPUT completion start, final poll callback entry, readiness checked, end of marker work, then five host categories. The four timestamps are ns relative to CAPTURE completion entry. Categories cover matched first runnable waits only. CSV uses ms and leaves unmatched values blank.
- cpustats 中 woken 对 NE 表示 futex 正常返回，对 V/VN 表示 ppoll 读就绪。到期或中断不重试。只发布数值，不包含进程标识、服务路径、登录信息或采集卡画面。独立复解需要本地合成码流。
- In cpustats, woken counts successful futex returns for NE and readable ppoll returns for V/VN. No retry after timeout or interruption. Published measurements omit process identifiers, service paths, credentials and capture images. Repeating decode requires local synthetic bitstreams.
