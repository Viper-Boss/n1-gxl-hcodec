# HCODEC ME step 2 · 运动估计第 2 步

[English](../HCODEC-ME-SWEEP.md) · [中文](../HCODEC-ME-SWEEP.zh-CN.md) · [Summary / 数字汇总](summary.json) · [Patch / 候选补丁](threshold.patch)

## Offline verification / 离线验证

Run `python3 -B verify.py` here on Linux with Python 3.10+, Git, sha256sum, a C compiler and shell. It reconstructs the candidate from the repository in temporary directories, checks the exact test scripts, exercises the actual C field selector and rollback paths, replays P QPs, validates probe pairing, packet and CMA counts, and regenerates the numbers and chart in memory. No account, camera or kernel module loading is needed.

在本目录运行 `python3 -B verify.py`。需要 Linux、Python 3.10+、Git、sha256sum、C 编译器和 shell。脚本在临时目录里按顺序重建候选，核验脚本和源码摘要，测试位域和回滚逻辑，复算 P 帧码控、探针配对、帧数、CMA、数字和图表。离线验证不操作设备。

## Build and test identity / 构建与实测版本

1. Follow [the preceding experiment](../hcodec-inside/README.md) through `progress.patch`, then apply [threshold.patch](threshold.patch). Check [source.sha256](source.sha256) and the [build script](../hcodec-me/build.sh). The GPL-2.0 patch modifies only the candidate encoder. Production sources, firmware, the standalone engine and OneKVM remain unchanged.
2. The board built the module with verified ARM64 6.18.65-ophub headers and Module.symvers, Arm GNU 15.3.Rel2, MODPOST and vermagic checks. Existing missing-prototype warnings remain. [Runtime manifest](manifest) and [fixture manifest](stress.manifest) identify the artifacts. The SHA-256 of the tested module is `48705c9b77654476b38d05793e1ede9af58cecd02814007b878e0215bb481a6b`. A rebuilt module can differ, including from build paths. No module binary is distributed.
3. [trial.py](trial.py) and [stress.py](stress.py) document an isolated hardware lease on the prepared N1. They depend on pinned local files, a matching broker, stock rollback modules, watchdog, temperature and CMA guards, exclusive access and a loopback Chrome receiver for camera work. They are lab scripts. Leave the production service unchanged.
4. The lab uses a checksummed choice file. Code = 400 + threshold. Camera pairs concatenate two three-digit codes. The numeric field `mask` now records the literal threshold. The scripts require every other experiment switch off and check sysfs after loading. A single controlled retry at QP 44 remains available only for the previously diagnosed IDR stall.

在上轮 `progress.patch` 之后叠加本轮补丁，复用原固件和引擎。设备端使用与运行内核匹配的头文件、符号表和 Arm GNU 15.3.Rel2 编译，完成 MODPOST 和模块校验，仍有原有的函数原型警告。清单给出本轮测试文件摘要。重编路径等差异可能影响模块摘要。设备脚本依赖已准备好的独占锁、原驱动、超时保护、温度与 CMA 监测、浏览器回环接收环境，不用于生产部署。选项文件使用 400 加阈值，实拍按两组三位数字拼接。记录里的 `mask` 直接保存阈值。仅在匹配已知 IDR 停滞特征时允许一次 QP 44 重试。

## Records / 数据格式

- [Frame fields](../hcodec-adaptive-idr/README.md) retain the earlier order. The fixed run adds `keys.p1_hw_ns` for command to IRQ, one entry per P1. Skip its first value after startup. Each fixed sample is [index, origin, IDR, bytes, call ns, QP attempts]. No browser is involved in fixed tests.
- Live records contain numeric timing, counters and aggregate luma errors. Use only the scheduled refresh indices for the P1 comparison. `p1_qp16` is a secondary subset by actual QP and origin. C means CPU and V means VDEC. Timing uses 1/60 s before rounding.
- 固定组的 `keys.p1_hw_ns` 记录每次 P1 的命令至中断纳秒数，剔除启动后的首项。每帧依次记录索引、来源、关键帧标志、字节、整帧纳秒和各次尝试的 QP。实拍仅保留数字，按计划强制刷新的位置统计 P1，另列实际 QP 16 的子集。C 表示 CPU，V 表示 VDEC。判定预算时使用未舍入的 1/60 秒。
