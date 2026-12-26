# GXL · runnable time and optional refresh requests

[中文](../HCODEC-PRESSURE.zh-CN.md) · [English](../HCODEC-PRESSURE.md) · [Kernel](kernel.patch) · [Engine](engine.patch) · [Harness](lab.patch) · [Summary](summary.json)

## 离线复核 / Offline review

在完整仓库的本目录执行。Linux 需要 Python 3、Git、C 编译器、UBSan 和 sha256sum。无需设备和 root。检测到 Node.js 时额外模拟网页缓冲切换。重建候选源码、核对记录和摘要，复跑嵌套中断、缺口恢复、溢出、回滚和控制器测试。CSV 时间单位为毫秒，空白表示缺测。

Run here in a full checkout on Linux with Python 3, Git, a C compiler, UBSan and sha256sum. No hardware or root required. Node.js enables an additional viewer simulation. Rebuild the patched sources, verify evidence, exercise nested IRQs, gaps, overflow, rollback and controller checks, then regenerate the metrics and chart. CSV times are milliseconds. Empty means unavailable.

```sh
python3 -B verify.py
python3 -B timings.py > all-p.csv
python3 -B timings.py --late-only > late-p.csv
```

## 实验重建 / Rebuilding the experiment

沿用[上一轮](../hcodec-notify/README.md)含 wide.patch 的源码树，分别应用本目录的 kernel.patch、engine.patch、lab.patch。verify.py 中的 sources() 包含完整顺序和哈希。实验码为 980 加位标志，1 为刷新压力，2 为浏览器缓冲，4 为自适应刷新。三对 choice 依次为 980981、983985、987981。每次只改 choice 和对应摘要，复用相同二进制。manifest 对应首对。不得用本机摘要代替其他设备的内核 ABI 和固件核验。硬件实验需要独占、限时保护和原驱动恢复检查。

Start with the [previous experiment](../hcodec-notify/README.md) including wide.patch. Apply kernel.patch, engine.patch and lab.patch here. See sources() in verify.py for the full chain and hashes. Codes add a bitmask to 980. Bits 1, 2 and 4 activate request pressure, adaptive playout and the refresh guard. Pair choices were 980981, 983985 and 987981. Only choice and its digest change. The manifest covers pair one. Verify kernel ABI and firmware on each target. Hardware runs require idle hardware, a time limit and verified restoration.

## 记录 / Evidence

- run*.jsonl.gz 记录数值和枚举。occupancy 行为帧序号、标志、等待纳秒和八类耗时，分类顺序见 timings.py。低八位 1 代表可用，高位为 CPU 编号。paired 还要求与独立调度记录相符。budget 行的冷却时间在请求判定后、统计本帧字节前采样。
- run*.jsonl.gz stores numeric and categorical records. Each occupancy row holds index, flags, elapsed ns and eight category durations in timings.py order. The low byte must be 1 and upper bits give CPU ID. Paired rows also agree with scheduler events. Budget samples follow the decision and precede the current size update.
- scalar、out、mb、map 和 chrome 分别保存亮度质量、顶部条带、异常起点、宏块和浏览器离线复解数字。measure.py、onset.py、blockmap.py 和 webcheck.py 从本地合成码流生成这些文件。公开包仅含数值，复核无需原始码流。重新解码需要重新取流，调度时序会变化。
- The scalar, out, mb, map and chrome files hold luma scores, stripe checks, onset diagnostics, block maps and offline decoder samples. They come from measure.py, onset.py, blockmap.py and webcheck.py. Review uses these numeric artifacts. Fresh decoding requires new synthetic taps and will have different timings.
