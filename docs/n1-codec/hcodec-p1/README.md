# HCODEC · P1 QP experiment / 首张 P 帧 QP 实验

[中文报告](../HCODEC-P1.zh-CN.md) · [English report](../HCODEC-P1.md) · [GPL-2.0 patch](hcodec-p1-midpoint.patch) · [Interrupted trials / 中断记录](audit.json)

## Offline checks / 离线复算

From this directory in a Linux checkout with Git, a C compiler and Python 3.11+. No SSH, root, device or network is needed. 在 Linux 仓库的本目录执行，需 Git、C 编译器和 Python 3.11 及以上，无需联网、设备或特权。

```sh
sh check_patch.sh
python3 -B audit.py | diff -u audit.json -
python3 -B metrics.py live.jsonl.gz | diff -u summary.json -
python3 -B test_metrics.py
python3 -B chart.py
```

Full comparison SHA-256 after decompression / 完整实测解压后 SHA-256

`12c8ae44ddedc03abaf5ecb8087be988fd72f1e97e06e664a0f35f16025b5a26`

The check applies [planar support](../n1-gxl-h264-planar-input-experimental.patch) to the checkout in a temporary directory, then applies the P1 patch. It verifies all seven Kbuild source digests and compiles the exact midpoint function. The test covers 71,656 ordered combinations of P, IDR and upper bound in 0–51 including every upper bound ≥ P. The actual driver control range is 10–51. The helper never lowers P. The module parameter is read-only after load and defaults to off.

临时目录依次应用[三平面补丁](../n1-gxl-h264-planar-input-experimental.patch)和 P1 补丁。脚本核验七份编译输入的哈希，提取实际中点函数编译，遍历 0–51 中上限不低于原 P 值的 71,656 组参数。驱动实际控制范围为 10–51。过渡不会降低原 P 值。模块参数默认关闭，加载后只读。

## Device provenance / 实机来源

The Phicomm N1 ran ARM64 Linux `6.18.65-ophub`. The isolated, non-root tmpfs build used the running kernel build tree with Arm GNU 15.3.Rel2 (15.3.1). MODPOST passed. Existing missing-prototype warnings remain in encoder.c. BTF was skipped without vmlinux. The isolated build could not read the installed reference module. The separate host verification compared name, vermagic, dependencies, firmware, namespace and license, checked AArch64 and the new parameter and pinned the resulting module hash before use.

斐讯 N1 运行 ARM64 Linux `6.18.65-ophub`。在内存盘中用非特权隔离服务、运行内核构建目录和 Arm GNU 15.3.Rel2（15.3.1）编译。MODPOST 通过，encoder.c 仍有原先缺少函数原型的警告。缺少 vmlinux，跳过 BTF。构建隔离环境无法读取现用参考模块，随后在主机单独核对模块名、vermagic、依赖、固件、命名空间、许可证、AArch64 架构和新参数，加载前绑定候选哈希。

| SHA-256 | Input / 输入 |
| --- | --- |
| `be8885f475468b9a0ae9c9ab936adada98374b4ded67a3caa9e4a40082fc8820` | .config |
| `37241da18b946c93a872b0c1735095621d5fffef6f744f2f8e20e88726440b84` | Module.symvers |
| `f35c5bb7f3407dc83ff4fe31662eeec1f006d9c774be70e372391c641f71e99e` | amvenc_avc.ko |
| `8ebfdfb2999dac78663e61924a8df92177615c897a6d86107910e8c5c7e1009c` | meson-vdec.ko |

## Data and harness / 记录与测试程序

[Lab files](lab) overlay the [previous Windows receiver and N1 harness](../vdec-pscale-live/README.md). Reuse its unchanged engine, UVC pipe, trace helper, run_aba.py and host/receiver scripts. Use the current trial.py, soak.py, viewer.html, manifest and test_trial.py. In the assembled directory, `python3 -B test_trial.py` mocks hardware, normal completion, early shutdown and the exact startup recovery guard. Hardware scripts temporarily replace modules and require a dedicated idle N1, verified hashes and an explicit test window. The manifest identifies local artifacts, not a public binary distribution.

[本轮文件](lab)覆盖[前轮 Windows 接收端与 N1 测试程序](../vdec-pscale-live/README.md)。沿用原引擎、UVC 直采、跟踪助手、run_aba.py、host.py 和 receiver.py，覆盖 trial.py、soak.py、viewer.html、manifest 和 test_trial.py。组合后可用 `python3 -B test_trial.py` 模拟正常结束、两阶段中途退出和首帧恢复保护。实机程序会临时切换内核模块，要求空闲设备、匹配的哈希与明确测试窗口。清单只标识实测文件，不发布模块二进制。

Frame columns and image metrics follow the [previous schema](../vdec-pscale-live/README.md). The smooth field is 0 for A and 1 for B. A successful encode's zero-based index determines its GOP position. Each GOP targets one picture, rotating P1 through P5. A matched browser RTP timestamp and the UVC nanosecond timestamp establish the wrapping 90 kHz clock origin using the sender's integer-millisecond conversion. The receiver accepts only exact timestamp matches and rejects quality samples with over 1 ms media-time skew. Reported per-position image metrics use these samples only. Periodic latency uses separate non-targeted callbacks. A missing browser callback or late announcement can lose a sample. The five positions span different GOPs.

帧数组及图像指标沿用[前轮格式](../vdec-pscale-live/README.md)。smooth 为 0 表示 A，为 1 表示 B。按成功编码的帧从 0 起编号，每个 GOP 只选一帧，在 P1 到 P5 间轮转。根据已匹配的 RTP 时间戳和 UVC 纳秒时间，按发送端整毫秒换算方式还原会回绕的 90 kHz 时钟起点。接收端只接受时间戳精确匹配、媒体时间偏差不超过 1 ms 的画质样本。常规延迟单独使用非定向回调。回调缺失或通知过迟会漏样，五个位置来自不同 GOP。

The replay recomputes every P request from a starting P QP of 28, using the original eight-P feedback window across IDRs and a 5,952-byte P target. It compares requests with argument 7 of the planar kernel entry. Encoding time covers the application call. The nested command-to-IRQ interval includes interrupt delivery. No step measures firmware macroblock QP. The deadline is exactly one sixtieth of a second.

复算从 P 帧 QP 28 开始，按原码控每八张 P 帧累计反馈，跨越 IDR，单张 P 目标 5,952 字节。逐张对比三平面内核入口的第七个参数。编码耗时覆盖应用调用，命令到中断包含中断送达，两段有重叠。无法测量固件宏块级实际 QP。超时阈值取精确的 1/60 秒。
