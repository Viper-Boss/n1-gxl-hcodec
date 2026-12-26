# N1 HCODEC · Offline reproduction / 离线复算

[English report](../HCODEC-IDR.md) · [中文报告](../HCODEC-IDR.zh-CN.md) · [Kernel](hcodec-idr-control.patch) · [Service engine](engine-refresh.patch) · [Instrumented engine](lab-refresh.patch)

From this directory in a Linux checkout with Git, a C compiler and Python 3.11+. No network, root or device required. 在 Linux 仓库的本目录运行，需要 Git、C 编译器和 Python 3.11 及以上，无需设备、网络或特权。

```sh
python3 -B verify.py
python3 -B chart.py
```

The verifier applies the [planar patch](../n1-gxl-h264-planar-input-experimental.patch) followed by the [IDR patch](hcodec-idr-control.patch) in a temporary directory. Do not stack the P1 midpoint experiment. It verifies the seven kernel inputs, compiles the actual QP helper, exercises floor, ceiling, fresh, forced and off cases, applies each Rust overlay separately, checks the Python and HTML inputs against each manifest, tests rollback with mocks, rejects damaged data and regenerates each summary in memory. The compressed records use the [earlier schema](../vdec-pscale-live/README.md). The service run has no per-frame probes. It reports the most recent RTP sample.

校验器在临时目录依次应用[三平面补丁](../n1-gxl-h264-planar-input-experimental.patch)和[关键帧补丁](hcodec-idr-control.patch)，不叠加 P1 中点实验。它核对七份编译输入，提取实际 QP 函数编译，覆盖上下限、新实例、强制刷新和关闭分支，分别应用两份 Rust 补丁，按清单核对 Python 与 HTML，模拟异常回滚，拒绝损坏记录，并在内存中重算各组摘要。数值记录沿用[此前字段](../vdec-pscale-live/README.md)。服务引擎组没有逐帧探针，RTP 计数采用末次采样。

| Data / 记录 | SHA-256 after decompression / 解压后 |
|---|---|
| [QP](idr/live.jsonl.gz) | `0208f2652ad0deb23cd1fe1b7b63d3c3e1ca998e0f223a06ec462474c66ce1e3` |
| [GOP](gop/live.jsonl.gz) | `81d9f3e861b5fb7d2bb1d262d16095a671f8484a2cd24f758104809d82c61d18` |
| [Service / 引擎复测](accept/live.jsonl.gz) | `6c01a86b5d2e29177a835b3042fbcd6d558a6db2a062d3bcb5ce2292cb5aace6` |
| [Excluded / 中断未计入](accept/interrupted.jsonl.gz) | `000367a98ccf0286e193b718387f03351af9f0fdcf30a4a35aaf31ed890f2753` |

## Builds / 构建

- Phicomm N1, ARM64 Linux `6.18.65-ophub`, [same kernel .config and Module.symvers](../hcodec-p1/README.md), Arm GNU 15.3.Rel2, non-root tmpfs build. MODPOST passed with existing encoder.c missing-prototype warnings. BTF skipped without vmlinux. Candidate module SHA-256 `f2f633e58bef066c3ad31c3d0595d599890bff2f211daa71e670b7fa2866fbb2`. Both driver parameters default to off and are read-only after load. The periodic QP cap accepts zero or 32 through 51. Kernel changes retain GPL-2.0.
- 斐讯 N1 在非特权内存盘环境中用运行内核的构建目录编译，配置和符号表见上方链接。MODPOST 通过，encoder.c 原有函数原型警告仍在，缺少 vmlinux 跳过 BTF。两个驱动参数均默认关闭，加载后只读，周期上限允许 0 或 32–51。驱动沿用 GPL-2.0。
- For the service engine, unpack [the source](../n1-codec-source.tar.gz) into a fresh directory and apply `engine-refresh.patch` at its root. The new optional argument `--refresh-seconds=1|2|4` requires `--webrtc-socket`. Omit it for the previous policy. For the lab build only, use the [prior lab overlay](../vdec-pscale-live/README.md) and apply `lab-refresh.patch` instead. Service and lab passed 13 and 15 tests respectively on native and QEMU ARM64, plus separate native loopback tests. Engine changes retain AGPL-3.0-only and the bundled license.
- 服务引擎从干净的[源码包](../n1-codec-source.tar.gz)根目录应用 `engine-refresh.patch`。可选参数 `--refresh-seconds=1|2|4` 仅用于 WebRTC 输出，省略即沿用原策略。测试引擎在[前一版测试源码](../vdec-pscale-live/README.md)上单独应用 `lab-refresh.patch`。服务与测试引擎分别在原生和 QEMU ARM64 通过 13 和 15 项测试，另通过原生回环测试。引擎保留 AGPL-3.0-only 和随包许可证。
- [Shared receiver and harness](../vdec-pscale-live/lab) with [common checks](../vdec-pscale-aba/run_aba.py). Live scripts document one particular device and temporarily switch kernel modules. Preserve the hardware lock, pinned inputs, idle checks, timeouts and rollback. No binaries, credentials or images are provided.
- [接收与测试程序](../vdec-pscale-live/lab)复用[公共检查](../vdec-pscale-aba/run_aba.py)。实机脚本仅供核查特定设备，涉及临时切换内核模块，须保留硬件锁、输入校验、空闲检查、超时和回滚。未分发二进制、凭据或采集画面。
