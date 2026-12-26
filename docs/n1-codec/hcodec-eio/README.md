# Forced IDR failure lab · 强制刷新失败复现

[中文报告](../HCODEC-EIO.zh-CN.md) · [English report](../HCODEC-EIO.md) · [Diagnostic patch](diagnostic.patch) · [Opt-in mitigation](forced-floor.patch) · [Summary](summary.json) · [Hashes](records.sha256)

## Offline verification / 离线复算

Run `python3 -B verify.py` from this directory in a Linux checkout with Python 3.11+, Git, sha256sum and a C compiler. No network, root or video device required. It checks decompressed hashes, restores the source overlays in temporary storage, exercises the actual C guard and simulated rollback paths, checks failed requests separately, and regenerates the numerical summary for comparison.

在 Linux 仓库本目录运行 `python3 -B verify.py`，需 Python 3.11 以上、Git、sha256sum 和 C 编译器。无需设备、特权或网络。复算核对解压后摘要，重建源码，测试实际 C 函数和模拟回滚，单独核查失败请求，并与摘要比对。

## Build order / 补丁顺序

1. Follow [the P1 source stack](../hcodec-me/check_patch.sh) on a disposable checkout. Keep all P1 switches off. 在隔离目录按上轮顺序叠加驱动补丁，三项 P1 开关全关。
2. Apply [diagnostic.patch](diagnostic.patch) and check [diagnostic.sha256](diagnostic.sha256). Then apply [forced-floor.patch](forced-floor.patch) and check [candidate.sha256](candidate.sha256). Both builds use the same [build script](../hcodec-me/build.sh). The extra sample delays only a failed request by roughly 1–2 ms. The timing limit stays 120 ms. 先加诊断再加候选，每步核对对应源码清单。两个版本沿用同一构建脚本。仅在失败路径多取一次快照，增加约 1–2 ms，超时仍为 120 ms。
3. The [original live engine](../hcodec-forced/README.md) is unchanged. For synthetic input only, apply [the previous synthetic patch](../hcodec-me/fixed-engine.patch) and then [stress.patch](stress.patch) to that engine. [Input pins](stress.manifest) include the synthetic Q55 fixture used here. No video, firmware, binaries or credentials are included. 实拍引擎未改，合成工具在上一轮固定图补丁上叠加 stress.patch。输入清单含本次合成 Q55 图的摘要，不附实拍、固件、二进制或凭据。
4. The driver remains GPL-2.0 and the engine AGPL-3.0-only. Live harnesses bind to one installation and can interrupt video. Keep the hardware lease, idle checks, pins, alarm, external timeout, first-error stop and restoration. 驱动沿用 GPL-2.0，引擎沿用 AGPL-3.0-only。实机脚本绑定特定部署，有视频中断风险，需要保留独占锁、空闲检查、哈希校验、超时、首错停止和恢复。

## Evidence map / 记录对应关系

| Records | Test | Wrapper |
|---|---|---|
| [live-diagnostic](live-diagnostic.jsonl.gz) | Two diagnostic runs at 32 / 两段原参数 | [diag](diag-trial.py) |
| [fixed-diagnostic](fixed-diagnostic.jsonl.gz) | Q55 failure at index 9 / 合成复现 | [stress-diag](stress-diag.py) |
| [2](run2.jsonl.gz), [3](run3.jsonl.gz), [4](run4.jsonl.gz), [6](run6.jsonl.gz) | Floor off, 38, 44, 44 / 关闭和分档 | [stress-first](stress-first.py) |
| [5](run5.jsonl.gz) | Slice control / 分片对照 | [stress-slice](stress-slice.py) |
| [7](run7.jsonl.gz), [8](run8.jsonl.gz), [9](run9.jsonl.gz) | Startup failure, 44, off / 启动失败和反向验证 | [stress](stress.py) |
| [live-interrupted](live-interrupted.jsonl.gz) | 32 stopped before 44 / 第一档中断 | [compare](compare-trial.py) |
| [live-comparison](live-comparison.jsonl.gz) | 44 complete, 32 failed / 回切故障 | [reverse](reverse-trial.py) |
| [live-confirm](live-confirm.jsonl.gz) | Repeat with guard / 保护复测 | [confirm](confirm-trial.py) |

Trial variants are staged as trial.py, using the [previous common harness](../hcodec-me/README.md). The candidate-manifest pins the module used in both arms. The wrapper differs in the floor sequence. Synthetic keys are [index, source, QP, bytes, encode ns, command-to-IRQ ns]. C is CPU and V is VDEC. Fault snapshots use microseconds and raw register integers. The wait field is the signed kernel wait result. A zero value on the timed path means expiry. The real camera error record does not identify the decode source.

各档脚本分别以 trial.py 运行，沿用上轮公共测试程序。candidate-manifest 锁定对照共用模块，各版本脚本的保护值顺序不同。合成关键帧字段依次为序号、来源、QP、字节数、编码纳秒、命令至中断纳秒。C 为 CPU，V 为 VDEC。故障快照记微秒和寄存器原值。wait 是内核等待返回值，限时路径返回 0 表示超时。实拍失败记录无法识别该帧的解码来源。
