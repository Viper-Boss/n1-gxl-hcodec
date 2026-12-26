# Forced IDR 34 → 32 · 强制 IDR 上限对照

[中文报告](../HCODEC-FORCE32.zh-CN.md) · [English report](../HCODEC-FORCE32.md) · [Driver patch / 驱动补丁](../hcodec-forced/forced-idr.patch) · [Trial delta / 本轮增量](force32-lab.patch)

## Offline reproduction / 离线复算

From this directory in a Linux checkout with Python 3.11+, Git and a C compiler. No network, root or camera required. 在 Linux 仓库本目录执行，需 Python 3.11 及以上、Git 和 C 编译器。无需网络、特权或设备。

```sh
python3 -B verify.py
python3 -B chart.py
gzip -dc live.jsonl.gz | sha256sum
```

SHA-256 after decompression / 解压后摘要 `8831dedc16cc071337b1acecebf126d10ab2198cd8e4ff7ffce6066f352dae37`

## Candidate / 候选

The [existing driver patch](../hcodec-forced/forced-idr.patch) already accepts `forced_idr_cap=32`. Apply it in the [documented order](../hcodec-forced/README.md). The cap is read-only once loaded and defaults to off. The candidate is the setting 32 instead of 34. Both arms used the same kernel module, UVC helper, browser, scheduled refresh engine and firmware. No production defaults changed. The [lab patch](force32-lab.patch) applies at the repository root to a disposable checkout of the prior harness. It selects the two caps and adds the same CMA telemetry and failure guard to both. Do not apply the schedule to production.

[已有驱动补丁](../hcodec-forced/forced-idr.patch)已经支持 `forced_idr_cap=32`，按[原顺序](../hcodec-forced/README.md)应用。加载后只读，默认关闭。本轮候选仅将强制上限从 34 改为 32。两组共用同一内核模块、采集工具、浏览器、定点刷新引擎和固件，未改生产默认值。[测试增量](force32-lab.patch)用于临时检出目录，在仓库根目录对上一轮测试程序应用。它选择两档上限，为两组加入相同的 CMA 采样和失败保护。定点触发仅用于测试。

- ARM64 Linux 6.18.65-ophub, Arm GNU 15.3.Rel2. MODPOST passed with pre-existing missing-prototype warnings. A new temporary build root changed embedded paths and build ID. Rebuilding at the previous path reproduced the exact module hash. Only the matching build was loaded. Kernel code retains GPL-2.0 and the engine retains AGPL-3.0-only.
- 原构建包在临时内存盘以非特权身份重建，MODPOST 通过，原函数原型警告仍在。更换构建路径会改变模块内嵌路径和构建标识，使用原路径重建后整个哈希一致。只加载了哈希一致的版本。驱动保留 GPL-2.0，引擎保留 AGPL-3.0-only。
- HCODEC SHA-256 `0527c14066410affaea38e2cc327b91731e2f167a60d599875e01d418448aa49`
- Engine SHA-256 `4bda44627f9e1a882c4b39e4da54709792498358c0bac726823ffc4355cffef3`

## Audit / 核查

[verify.py](verify.py) reconstructs the previous build inputs, compiles the actual QP helper, applies the new test patch in temporary storage, checks the [manifest](manifest), simulates failure and rollback, recomputes the [summary](summary.json) and rejects corrupt records. Live scripts are specific to one deployment and can interrupt video. Keep the idle checks, lock, module pins, timeout and rollback. [Prior numeric schema](../hcodec-forced/README.md) plus CMA samples from /proc/vmstat and /proc/meminfo. Free and total are in KiB. The counters are system-wide cumulative allocation events. Differences are per test arm, including module setup and teardown. The low-water sample can miss shorter dips. No media or credentials included.

复算脚本还原上一轮编译输入、编译实际 QP 函数、在临时目录应用测试补丁、核对清单、模拟异常回滚、重算摘要并拒绝损坏记录。实机脚本绑定特定部署，可能中断视频，需保留空闲检查、独占锁、哈希、超时和回滚机制。沿用[原数字格式](../hcodec-forced/README.md)，增加来自 /proc/vmstat 与 /proc/meminfo 的 CMA 记录。空闲和总量单位为 KiB，成功与失败计数是整机累计分配事件，每组按装载前到卸载后取差。短于采样间隔的低点可能漏测。无采集画面或凭据。
