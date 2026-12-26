# 1080p60 · Offline analysis / 离线复算

[Report](../VDEC-PSCALE-LIVE.md) · [中文报告](../VDEC-PSCALE-LIVE.zh-CN.md)

Python 3.11+ standard library on Linux. These commands only read the numeric records, run offline tests and regenerate two SVG files. No capture device or network required.

以下命令仅用 Python 3.11 及以上标准库，在 Linux 离线复算、测试并重新生成两张 SVG，无需连接 N1。

```sh
cd docs/n1-codec/vdec-pscale-live
gzip -dc live.jsonl.gz | sha256sum
python3 -B metrics.py live.jsonl.gz | diff -u summary.json -
python3 -B test_metrics.py
python3 -B chart.py
```

Uncompressed SHA-256 / 解压后校验值 `1ae576e8fc0ba6834c9621013dcb09e1e3d380486fd55155a1aae91bb211ffc2`

## Data / 数据

The JSON lines follow two sequential phases. Each `frames.batch` row uses the following zero-based columns. Time units are ns except relative PTS in µs. PTS starts at the first encoded frame in each phase. Only non-overlapping frame windows with exactly one ordered core entry, command, IRQ and return are accepted. Each startup keyframe lacks a unique match. Its final five fields are null. Full call statistics retain both startup frames. The GOP comparison excludes the startup pair in each arm.

两组按顺序记录。`frames.batch` 每行从 0 编号。除组内首张编码帧起算的相对 PTS 为微秒外，时间均为纳秒。要求在不重叠的帧窗口内，核心入口、命令、中断、返回各有且仅有一次且顺序正确。每组首张关键帧没有唯一匹配，末五项为空。全程耗时保留启动样本，GOP 分组排除每组启动的前两帧。

| Index | Meaning | 含义 |
| --- | --- | --- |
| 0–1 | VDEC (V) or CPU (C), V4L2 keyframe flag | 来源、驱动关键帧标记 |
| 2–4 | H.264 bytes, JPEG bytes, relative PTS | 输出字节、输入字节、相对 PTS |
| 5–8 | Total call, submit, QBUF, wait | 全调用、提交、入队、等待，存在嵌套 |
| 9–12 | QBUF start → core → command → IRQ → core return | 相邻事件之间的四段时长 |
| 13 | Requested QP, planar avc_k_frame argument 7 | 三平面编码核心的第 7 个参数 |

`browser.q` stores sums of absolute error and squared error, mean block SSIM, edge count, absolute error sum at edges, reference and decoded gradient sums. Empty means no quality sample. Browser time and latency are in ms. Host time is in seconds, memory in KiB, temperature in millidegrees Celsius. Quantiles use nearest rank for p95 and p99. The deadline test is `60 × ns > 1,000,000,000`.

`browser.q` 依次为绝对误差和、平方误差和、分块 SSIM 均值、边缘数、边缘绝对误差和、参考与解码梯度绝对值总和。空数组表示未做画质抽样。浏览器时间和延迟用毫秒，主机时间用秒，内存用 KiB，温度用千分之一摄氏度。P95、P99 按最近秩法，超时按精确的 1/60 秒判断。

## Lab sources / 测试源码

**Hardware-specific audit material.** The [lab directory](lab) contains the actual overlay, without binaries or secrets. Its live path temporarily changes the camera interval and kernel modules, and can disrupt a machine. Keep the exact hardware, deployment, hash, lock, timeout and rollback checks. No live command is needed to reproduce the analysis.

**设备相关的审计材料。** [lab 目录](lab)仅含本次测试覆盖的源码和校验清单，不分发二进制或凭据。实机路径会临时切换采集帧率和内核模块，有断线风险。保留机型、部署版本、哈希、独占锁、超时及恢复检查。复算结果无需实机运行。

- Start with `engine/` from [the service source](../n1-codec-source.tar.gz), overlay the contents of `soak/` from [the adaptive bench](../hcodec-adaptive-bench.tar.gz), then place [parallel.rs](lab/parallel.rs) under `engine/src/`. The engine retains AGPL-3.0-only and its bundled LICENSE. The added INPUT log joins JPEG size and PTS to the preceding ENC record. The kernel driver retains its existing GPL terms.
- 先取[服务源码](../n1-codec-source.tar.gz)的 `engine/`，再覆盖[自适应测试包](../hcodec-adaptive-bench.tar.gz)中 `soak/` 的内容，把 [parallel.rs](lab/parallel.rs) 放入 `engine/src/`。引擎保留随包 LICENSE 和 AGPL-3.0-only，新增 INPUT 日志为上一条 ENC 补上 JPEG 字节数及 PTS。内核驱动保留原 GPL 条款。
- The same `soak/` provides `hc_trace.py`, `uvc-pipe.c` and the offline build script. Place the lab Python and HTML files and [run_aba.py](../vdec-pscale-aba/run_aba.py) beside them. The latter supplies shared checks. The mock recovery test runs there with `python3 -B test_trial.py`. Native and QEMU ARM64 builds each passed 12 tests with one ignored. The manifest pins device inputs for this run only.
- 同一 `soak/` 还提供 `hc_trace.py`、`uvc-pipe.c` 与离线构建脚本。将 lab 的 Python、HTML 和共用检查文件 [run_aba.py](../vdec-pscale-aba/run_aba.py) 放到该目录，可用 `python3 -B test_trial.py` 模拟正常及中途失败恢复。原生和 QEMU ARM64 各通过 12 项测试，各跳过 1 项。清单仅标识本次实机输入。
- The Windows receiver used disposable Chrome profiles. HTTP signaling and in-memory quality samples traveled over SSH loopback. H.264 used WebRTC on the LAN. No captures, session identifiers or credentials are included.
- Windows 接收端使用临时 Chrome 配置。HTTP 信令及画质抽样通过 SSH 回环传输，H.264 通过局域网 WebRTC 播放。此目录无采集画面、会话标识或凭据。
