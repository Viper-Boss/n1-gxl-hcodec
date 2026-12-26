# N1 forced IDR QP sweep · 强制关键帧量化对照

[English](../HCODEC-QP-SWEEP.md) · [中文](../HCODEC-QP-SWEEP.zh-CN.md) · [Results / 结果](summary.json)

## Offline verification / 离线复核

Run `python3 -B verify.py` here on Linux with Python 3.10+, a C compiler, Git and sha256sum. No device, network or login is needed. The script reconstructs the sources, compiles the exact transition arithmetic for exhaustive checks, tests rollback and stream-off handling, replays the P controller including every successful retry, and recomputes the summary from the numeric records. A staged source tree is sufficient. It does not build or install modules.

在本目录执行 `python3 -B verify.py`。需要 Linux、Python 3.10+、C 编译器、Git 和 sha256sum。脚本离线还原源码，编译并穷举量化过渡函数，验证回滚和关流判断，逐帧复算码控并比对汇总。无需设备、网络和凭据，不会安装模块。

## Patch order / 补丁顺序

- Reconstruct the [previous adaptive candidate](../hcodec-adaptive-idr/README.md) first. Apply [p1.patch](p1.patch) last to that kernel tree, and verify [source.sha256](source.sha256) including the [build script](../hcodec-me/build.sh). Use only the exact matching target headers, Module.symvers and compiler. No change to firmware, DTB, the independent AGPL engine or OneKVM. The kernel overlay follows GPL-2.0.
- 先按[上一轮文档](../hcodec-adaptive-idr/README.md)还原正式候选源码，再叠加本目录的内核补丁。不要叠加早期失败的 pilot 版本。加载参数 `adaptive_forced_p1` 默认关闭。本次仅测强制刷新，未调整启动、周期帧、运动估计或 Skip 参数。
- The [manifest](manifest) pins the module, engine, camera helper and scripts. Shared files are reconstructed by [verify.py](verify.py). Hardware runs require the existing board-specific exclusive lease, supervisor, idle checks and stock-driver recovery. These records are not an installer. The choice file is hashed separately at runtime. Each three-digit code is ten times the forced floor plus the transition bit. Two consecutive codes define a live pair. The engine's JPEG classifier is disabled so every forced refresh exercises the requested floor. Retry at 44 remains enabled in both arms.
- 每个三位数配置为保护 QP 乘十加过渡开关，实拍按两组顺序拼接。控制文件另行校验。引擎关闭 JPEG 风险分类，强制所有非启动按需刷新使用相应下限，以确保逐档对照。重试始终开启。设备脚本依赖原实验环境、空闲锁、超时和恢复机制，请勿在生产设备直接运行。

## Data / 数据

Fixed samples contain index, source (C CPU or V VDEC), IDR flag, H.264 bytes, encode call ns and all observed QPs. The probe window ends no later than the next submission. [Live frame schema](../hcodec-adaptive-idr/README.md) is unchanged. The QP controller accumulates actual output over eight P pictures. A changed P1 can affect later estimates. An IDR retry counts against first-pass stability even if the output was recovered. No frames or bitstreams are published.

固定样本依次记录序号、来源、关键帧标志、编码字节数、调用纳秒数和实际探针 QP 序列。探针窗口在下一帧提交前截止。实拍沿用上轮结构，重试成功仍算首次编码失败。只保存数字，不发布画面或码流。
