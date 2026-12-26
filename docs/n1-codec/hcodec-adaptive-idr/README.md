# Adaptive forced IDR experiment · 自适应强制刷新实验

[English](../HCODEC-ADAPTIVE-IDR.md) · [中文](../HCODEC-ADAPTIVE-IDR.zh-CN.md)

## Offline reproduction / 离线复核

From this directory on Linux, with Python 3.10+, Git, a C compiler, POSIX shell and sha256sum, run `python3 -B verify.py`. No board, credentials or network are needed. It applies the overlays in temporary directories, checks sources and recovery guards and recomputes [summary.json](summary.json) from allowlisted numeric traces. It does not build a module or play video.

在本目录用 Linux 运行 `python3 -B verify.py`。脚本在临时目录还原源码并核对摘要，运行重试条件和回滚单测，从纯数字记录复算结果。不连接设备，不加载驱动，不读取采集卡。依赖 Python 3.10+、Git、C 编译器、POSIX shell 和 sha256sum。

- Kernel / 内核 GPL-2.0 · Start with the exact files in [hcodec-me](../hcodec-me/source.sha256). Apply planar input, IDR control, forced IDR, ME/MB/skip, [diagnostics](../hcodec-eio/diagnostic.patch), [forced floor](../hcodec-eio/forced-floor.patch), then [retry.patch](retry.patch) in the order in [verify.py](verify.py). Check [adaptive.sha256](adaptive.sha256) before using the [prior build script](../hcodec-me/build.sh) with matching ARM64 headers and Module.symvers. Keep the lab retry parameter off outside the test.
- Engine / 独立引擎 AGPL-3.0-only · Reconstruct the standalone and soak sources, replace parallel.rs with the PSCALE version, apply lab refresh, schedule, fixed-engine and stress, then [engine.patch](engine.patch). Check [engine.sha256](engine.sha256). Use the existing locked WebRTC build with the AArch64 toolchain. No new Rust dependencies. The [manifest](manifest) records tested file hashes, not a promise of bit-identical builds on other hosts.
- Historical only / 仅用于追溯 · run0–2 used the rejected pilot kernel with v2 engine. **Do not load the pilot**. run3 used the corrected kernel with v2. run4–8 used v3, a shared size cutoff. run9–10 used the final feedback engine. The engine patches are alternatives on the same base. Pilot and final kernel patches are also alternatives. Never stack alternative versions.
- [stress.py](stress.py) and [trial.py](trial.py) show the fixed and live protocols. [soak.py](soak.py) and [host.py](host.py) show collection and receiver control. These are board-specific lab records requiring the existing broker, a private working directory, matching digests, an idle board, a watchdog and a verified rollback path. They are not installers. The local choice file selects the policy, one digit for fixed and two for live, and must itself be pinned in the runtime manifest.
- 设备端脚本依赖原实验环境、空闲租约、超时保护、匹配的固件与原模块。不要在生产系统直接执行。内核补丁二选一，引擎补丁三选一。仅使用最终版复核，早期试错包含失败路径。策略位 1 表示提前保护，位 2 表示允许一次重试。实拍每位对应一组。
- Numeric records / 数字记录 · `frames.batch` fields in order are source (C CPU or V VDEC), key flag, output bytes, JPEG bytes, relative PTS µs, call ns, submit ns, QBUF ns, wait ns, entry ns, preparation ns, command-to-IRQ ns, IRQ-to-return ns and QP. Multi-attempt frames have no single hardware split. See `attempt`, paired `gxl_fault` and `gxl_retry`. Fixed `keys.samples` rows are frame, source, key flag, bytes, total ns and probe QPs. The fixed QBUF-based window can include the next P1 probe. Verification accepts a single matching P1 tail and checks retry sequence IDs independently. The live window is clipped at the next submission.
- No captured images, stream payloads, login details, kernel binaries or private addresses are published. 实拍仅发布数字，不含图像、码流、凭据或驱动二进制。
