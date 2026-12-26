# P1 register trials · P1 寄存器对照

[中文报告](../HCODEC-ME.zh-CN.md) · [English report](../HCODEC-ME.md) · [Driver patch / 驱动补丁](p1-me-mb-skip.patch) · [Synthetic control / 合成对照](fixed-engine.patch)

## Offline replay / 离线复算

Run in this directory on Linux with Python 3.11+, Git, a C compiler and sha256sum. No camera, root or network required. 在 Linux 仓库本目录执行，需 Python 3.11 以上、Git、C 编译器和 sha256sum，无需设备、特权或网络。

```sh
python3 -B verify.py
python3 -B chart.py
# Optional / 可选
python3 -B firmware_audit.py /lib/firmware/meson/venc/gxl_h264_enc.bin
```

[check_patch.sh](check_patch.sh) applies planar input, IDR control, forced IDR and the new P1 patch, in that order, in a temporary tree. It validates [source hashes](source.sha256) and tests the actual C helpers over all flag combinations. [build.sh](build.sh) records the target header pins and compiler checks. For the bench, use the [prior engine stack](../hcodec-forced/README.md) and the [live manifest](manifest). Only the synthetic branch additionally applies [fixed-engine.patch](fixed-engine.patch) to the soak source and uses [these pins](fixed.manifest). Driver GPL-2.0, engine AGPL-3.0-only. No firmware, compiled modules or video included.

在临时目录依次应用三平面输入、IDR 控制、强制 IDR 和 P1 补丁，校验源码哈希，编译实际 C 函数并覆盖全部开关组合。构建脚本记录了目标内核头文件和编译器校验。实拍沿用[上一轮引擎](../hcodec-forced/README.md)和本轮清单，只有合成对照在 soak 源码上额外应用 fixed-engine.patch。驱动保留 GPL-2.0，引擎保留 AGPL-3.0-only。未附固件、编译产物或画面。

## Records / 记录

[SHA-256 of decompressed records / 解压后摘要](records.sha256)

- [ME](me.jsonl.gz) · [MB](mb.jsonl.gz) · [Skip](skip.jsonl.gz) · [Combined / 联用](joint.jsonl.gz). Each has a matching JSON summary. [Prior schema](../hcodec-forced/README.md) with CMA, mask (bits 0/1/2 for ME/MB/Skip), and setup count. 每份对应同名 JSON 摘要，沿用原格式，另记 CMA、位掩码和 P1 配置次数。
- [Fixed](fixed.jsonl.gz) uses windows of IDR, P1, P2 with fields [QP, bytes, total ns, command-to-IRQ ns]. It stores the SHA-256 of each complete synthetic stream. 合成窗口按 IDR、P1、P2 排列，字段为 QP、字节、总纳秒、命令至中断纳秒，附整段合成码流摘要。
- [MB interrupted / 宏块中断](interrupted.jsonl.gz) · [Skip interrupted / Skip 中断](skip-interrupted.jsonl.gz). [Baseline interrupted / 联测基线中断](joint-interrupted.jsonl.gz). Kept for stability analysis and rejected by the comparison script. 仅用于稳定性核查，复算拒绝计入成对结果。

Live wrappers are deployment-specific evidence. They temporarily replace video modules and can interrupt service. Preserve the idle gate, exclusive lock, hash checks, timeout, warnings and rollback. Never install the lab schedule in production. 实机脚本绑定特定设备，临时换模块有中断风险。必须保留空闲检查、独占锁、哈希校验、超时、告警和回滚，定点刷新只用于实验。
