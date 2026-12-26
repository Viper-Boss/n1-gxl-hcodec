# Forced IDR QP cap · 强制关键帧 QP 上限

[中文](../HCODEC-FORCED.zh-CN.md) · [English](../HCODEC-FORCED.md) · [Driver delta / 驱动增量](forced-idr.patch) · [Lab schedule / 实验定点刷新](schedule.patch)

## Offline reproduction / 离线复算

From this directory in a Linux checkout with Python 3.11+, Git and a C compiler. No network, root or device required. 在 Linux 仓库的本目录运行，使用 Python 3.11 及以上、Git 与 C 编译器。无需联网、设备或特权。

```sh
python3 -B verify.py
python3 -B chart.py
gzip -dc live.jsonl.gz | sha256sum
```

SHA-256 after decompression / 解压后摘要 `0c261444724c791ec4f1eb01dea24214c23671f5876d413e2a05578e0ca8e24a`

- [check_patch.sh](check_patch.sh) applies [planar input](../n1-gxl-h264-planar-input-experimental.patch), [previous IDR controls](../hcodec-idr/hcodec-idr-control.patch) and [the new delta](forced-idr.patch) in order. Do not stack the old P1 midpoint patch. The test compiles the actual QP helper and checks both caps independently across legal limits, startup, forced and disabled states. The read-only module parameter `forced_idr_cap` uses the existing parser, accepts 0 or 32–51 and defaults to 0. Kernel changes retain GPL-2.0.
- 在临时目录依次应用三平面输入、上轮 IDR 控制和本轮增量，不叠加 P1 中点实验。脚本编译实际 QP 函数，在合法上下限、启动、强制和关闭组合下分别校验两个上限。只读模块参数 `forced_idr_cap` 沿用原解析器，允许 0 或 32–51，默认 0。驱动保留 GPL-2.0。
- The N1 used [the previous kernel configuration and symbols](../hcodec-p1/README.md), ARM64 Linux 6.18.65-ophub and Arm GNU 15.3.Rel2. The isolated non-root [build](build.sh) passed MODPOST with pre-existing missing-prototype warnings. Name, architecture, vermagic, dependencies, firmware, license and namespace were checked. Module SHA-256 `0527c14066410affaea38e2cc327b91731e2f167a60d599875e01d418448aa49`. Build scripts refer to a local toolchain. The toolchain and binaries are excluded.
- 使用上轮内核配置与符号表，在 N1 内存盘非特权隔离环境编译。MODPOST 通过，沿用代码仍有函数原型警告。核对模块名、架构、vermagic、依赖、固件、许可证及命名空间。构建脚本依赖本地工具链，未发布工具链或二进制。
- [verify.py](verify.py) reconstructs the [lab engine](../vdec-pscale-live/README.md), applies [lab refresh](../hcodec-idr/lab-refresh.patch) followed by [schedule.patch](schedule.patch) and checks Rust and harness inputs. The schedule is for measurement only. Never add it to the service. Engine code retains AGPL-3.0-only. Native and QEMU ARM64 each passed 15 tests. A separate native WebRTC loopback passed. Test engine SHA-256 `4bda44627f9e1a882c4b39e4da54709792498358c0bac726823ffc4355cffef3`.
- 复算脚本还原测试引擎后依次应用上轮按需刷新和定点测试补丁，校验 Rust 源码与测试脚本。定点触发仅用于测量，不应装入服务。引擎保留 AGPL-3.0-only。原生与 QEMU ARM64 各通过 15 项测试，另通过原生 WebRTC 回环。
- The harness inherits the [receiver and shared files](../vdec-pscale-live/lab), [common checks](../vdec-pscale-aba/run_aba.py) and [GOP harness](../hcodec-idr/gop). Keep the lock, fingerprints, idle gate, timeout and restoration checks. Live scripts temporarily replace modules on one particular host and can interrupt video. Offline tests simulate rollback and reject missing requests, changed parameters, warnings and incomplete runs.
- 测试程序沿用接收端、公共检查和上轮 GOP 脚本。需保留独占锁、设备与文件校验、空闲检查、超时及恢复机制。实机脚本绑定特定设备，会暂时切换模块，有中断风险。离线测试模拟回滚，拒绝缺失请求、错参、告警及不完整记录。
- [Numeric schema](../vdec-pscale-live/README.md) with additional `phase.forced_cap` and `force` records. Index is zero-based in completed encodes. Scheduled marks an injected request and applied marks the gate opening. Verification requires a key flag on the same frame and checks the QP captured at core entry. The first frame is included in whole-run time but excluded from probe statistics. No images or session secrets included.
- 在原数值格式上增加 `phase.forced_cap` 和 `force`。序号按成功编码帧从零计，scheduled 表示注入请求，applied 表示刷新门控已放行。核验同帧关键帧标志及核心入口请求 QP。启动首帧仅计完整耗时，不计探针统计。未包含图像或会话凭据。
