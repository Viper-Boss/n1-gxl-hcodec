# N1   /   IRQ to scheduled execution

[中文实测](../HCODEC-WAKE.zh-CN.md) · [English report](../HCODEC-WAKE.md) · [Candidate](wake.patch) · [Numeric summary](summary.json)

## 离线复核

在完整仓库的本目录执行 `python3 -B verify.py`。需要 Linux、Git、C 编译器、UBSan 和 sha256sum。无需 root，不连接设备。验证器在临时目录重建[上一轮实验](../hcodec-pace/README.md)，再应用 wake.patch，运行回滚模拟、调度配对测试、逐帧 QP 与缓冲检查，核验数值摘要和图表。驱动沿用[平滑候选](../hcodec-look/look.patch)和更早的[工作队列开关](../hcodec-tail320/tail-kernel.patch)。此处新增补丁控制实验参数、调度跟踪与验证，驱动和发送器源码未变。

每轮的 choice 是两个三位编号直接拼接，依次为 920922、921924、927920、923922。manifest 对应首轮，第二、三轮只更新选择及其摘要。第四轮应用 [unbound.patch](unbound.patch)，仅在白名单新增 923，清单为 unbound.manifest。编号为 920 加三位掩码。最低位调整用户态编码线程 nice，第二位切换内核高优先级工作队列，第三位绑定用户态编码线程到 CPU 1。只允许编号 920、921、922、923、924、927。编译目录和工具链可能影响模块摘要，复现实机实验须重新核验模块和固件。

run 文件仅保留数值和枚举。resume.index 为编码帧序号，原始时间单位 ns，起点为 enc_isr 入口。monitor、worker、user 各为唤醒偏移、首次切入偏移、切入 CPU、内核调度优先级。线程号只在内存中配对。缺失配对使用空数组。tasklet 为延迟处理入口偏移。done 与 poll 分别对应 avc_k_frame 返回和用户态 poll 返回。summary 中各延迟单位为 ms。resume、pace.stages、split.info 覆盖 33 次刷新，旧版 edge 汇总仍只覆盖前 16 次。

## Offline verification

Run `python3 -B verify.py` in this directory of a full checkout on Linux with Git, a C compiler, UBSan and sha256sum. No root or device access is needed. The verifier reconstructs the [previous experiment](../hcodec-pace/README.md) in a temporary directory, applies wake.patch, tests rollback and event matching, checks QPs and buffers, and recomputes the summary and plot. The existing [ramp](../hcodec-look/look.patch) and [queue switch](../hcodec-tail320/tail-kernel.patch) remain in the driver. This patch selects settings and adds tracing and checks. Driver and sender sources are unchanged.

Choices are 920922, 921924, 927920 and 923922. Pairs 2 and 3 only change choice and its digest from the first manifest. Pair 4 adds code 923 to the allowlist with [unbound.patch](unbound.patch) and uses unbound.manifest. Codes add a three-bit mask to 920. Bit 0 adjusts userspace encoder nice, bit 1 selects the high priority workqueue and bit 2 pins the userspace encoder to CPU 1. Allowed codes are 920, 921, 922, 923, 924 and 927. Build paths and toolchains may change binary hashes. Revalidate modules and firmware before device work.

Each resume row identifies an encoded index. Times are ns from enc_isr entry. The monitor, worker and user arrays contain wake offset, first switch-in offset, destination CPU and scheduler priority. Missing pairs are empty. Thread IDs stay in memory. The tasklet offset marks deferred handler entry. The done and poll offsets mark avc_k_frame and userspace poll returns. Summary delays are in ms. The resume, pace.stages and split.info sections span 33 refreshes. Legacy edge aggregates span the first 16.

## 合成码流复解 / Synthetic re-extraction

仅使用对应哈希的合成 tap 文件，禁止对用户画面取样。离线验证不需要码流。Re-extraction needs matching local synthetic taps, scene.bin from the [fixture](../hcodec-tail320/scene.bin.gz), [text-edges.json](../hcodec-allp320/text-edges.json), Pillow, NumPy, imageio-ffmpeg and Windows Chrome. Verification works without raw taps.

```sh
python -B blockmap.py 0-920 0-922
python -B measure.py --scalar 0-920 0-922
python -B onset.py 0-920 0-922
python -B webcheck.py 0-920 0-922
```
