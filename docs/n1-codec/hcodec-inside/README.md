# GXL command progress / GXL 编码内部进度

[English](../HCODEC-INSIDE.md) · [中文](../HCODEC-INSIDE.zh-CN.md) · [Numeric results / 数据汇总](summary.json)

Run `python3 -B verify.py` from this directory on Linux with Python 3.10+, a C compiler, Git, shell and sha256sum. No board or account required. It applies the patches in a temporary tree, checks source hashes, compiles the exact ME field selectors, runs rollback tests, replays P QPs and recomputes the summary and chart. It does not build, install or load a kernel module.

在本目录用 Linux 运行 `python3 -B verify.py`。需要 Python 3.10+、C 编译器、Git、shell、sha256sum。离线复核会重建源码、核对摘要、编译位域函数、运行回滚单测、复算码控、结果和图表。不会操作设备。

## Reproduction / 复核顺序

1. Reconstruct [the QP sweep](../hcodec-qp-sweep/README.md) and apply [progress.patch](progress.patch) last. The GPL-2.0 overlay changes encoder.c only. Check [source.sha256](source.sha256) including the original [build script](../hcodec-me/build.sh). The independently licensed standalone engine is unchanged. No microcode modifications.
2. The board build used matching 6.18.65-ophub ARM64 headers, Module.symvers, Arm GNU 15.3.Rel2, MODPOST and ABI checks. Existing missing-prototype warnings remain. The [fixed](fixed-manifest) and [live](manifest) manifests identify tested files. Required shared inputs come from previous directories in verify.py. No kernel or camera binary is shipped here.
3. Lab scripts depend on the existing hardware lease, pinned files, thermal/CMA checks, an idle board, systemd watchdog, exact rollback files and local Chrome receiver. They are evidence of this board's protocol, not deployment scripts. A separate choice file was included in each runtime checksum list. Use only offline verification on an unprepared host.
4. Codes 400, 432, 433, 434, 440 and 448 select no sampling, sampled baseline, step 2 at 32, 16×16 weight at 64, step 2 at 64 and step 1 at 16 respectively. For the reverse camera pair, codes 408 and 400 use step 2 at 64 and baseline respectively, both without sampling. Live-only code 444 uses sampled baseline with forced IDR 44. Other codes use 40. Two three-digit codes form a camera pair. Every switch defaults off. Retain the unmodified production driver outside the isolated lease.

在上一轮五档 QP 候选上叠加本次补丁，复用原独立引擎和固件。固定样本与实拍使用同一个内核模块。固定测试使用 fixed-trial.py，随后为实拍增加 444 这一参考画面对照选项。实拍反向对照 408 和 400 分别是关闭采样的第 2 步阈值 64 和原始基线。运行环境需匹配原板的独占锁、监控、硬件空闲预检和自动恢复机制。所有新增参数默认关闭，设备端脚本不适合直接部署。

## Timing schema / 记录格式

- [Existing frame fields](../hcodec-adaptive-idr/README.md) are unchanged. Numeric records contain no pixels, DMA addresses, H.264 payload or credentials. Runs 0 and 1 retain only the unsuccessful trace bring-up evidence and are excluded from the analysis. The inherited probe-list limit of four omitted the new fifth event. The final script checks the exact list.
- `inside.index` identifies the submitted picture. `hw` is start-command function entry to IRQ in ns. `setup` contains protection and encoder register programming, deblock plus reference canvas setup, and total pre-command time in ns. The first two are subsets of the third. `swap` times the post-completion picture bookkeeping including the reference swap, outside the IRQ interval.
- Each `samples` item holds elapsed ns, VLC_PIC_POSITION, DBLK_MB_XY, MC_OM_MB_XY, IE_MB_POSITION, ME_STATUS and VLC_TOTAL_BYTES. Only the final successful attempt contributes a progress trace. Retry time stays in whole-call metrics. Timestamps start immediately before entering the command function. Their small alignment offset and the 400 µs timer period limit precision. The timer stores at most 100 observations per picture and is cancelled synchronously before reset or shutdown. The worker emits the stored records after its wait. This extra work can affect whole-call times.
- Positions use the low byte of MC_OM_MB_XY as inferred row and its next byte as column. Compare against 120 × 68 for this padded frame and cross-check with IE. Discard samples at or after the IRQ interval and reject broken row trajectories from the band means. The four durations run from the issue marker to the first observed row ≥17, then ≥34, then ≥51, then IRQ. The last includes completion latency. These are spatial slices of a concurrent pipeline. They cannot isolate module cycle counts.

记录顺序为相对纳秒、VLC 位置、去块位置、运动补偿位置、帧内估计位置、ME 状态、已写字节。四段采用运动补偿位置的低字节估计宏块行，按首次观测到的第 17、34、51 行划分。去掉中断后的采样点，异常轨迹不计入分段均值。时间包含采样量化误差，最后一段包含收尾。各阶段可以并行，不能将四段解释为四个硬件模块的独立耗时。
