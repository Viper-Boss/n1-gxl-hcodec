# ME 320 scope experiment / 普通 P 帧 ME 320 对照

[中文报告](../HCODEC-ALLP320.zh-CN.md) · [English report](../HCODEC-ALLP320.md) · [Data](summary.json) · [Figure](allp.svg)

## Verification / 离线验证

Run `python3 -B verify.py` here on Linux with Python 3.10+, a C compiler, Git, sha256sum and the repository checked out. It applies patches in a temporary directory, checks hashes, compiles the real gate, exercises counters and rollback, then recomputes the JSON and SVG. The [previous timing lab](../hcodec-tail320/README.md) supplies the fixed fixture, engine and shared metrics. Offline checks do not install software or touch hardware.

在此目录执行 `python3 -B verify.py`，需要 Linux、Python 3.10+、C 编译器、Git、sha256sum 和完整仓库。脚本在临时目录按顺序还原源码和补丁，检查摘要、实际 C 条件、驱动计数和回滚，再复算 JSON 与 SVG。复用上轮固定输入、引擎与统计代码。离线验证不安装软件、不操作设备。

## Candidate / 候选补丁

1. Apply [allp320.patch](allp320.patch) after the previous tail-kernel patch. Only the step-2 low 12 bits in the final HCODEC_ME_SAD_ENOUGH_23 write are eligible. With p1_step2_sad=320, extend_me320=0 keeps P1 only and extend_me320=1 includes ordinary three-plane FMT_YUV420 non-IDR pictures. The new switch defaults off and is read-only after loading. The P1-only switches, counters, QP rules and headers retain their previous scope. The experiment has a single encoder context. Its ordinary_me320_writes counts driver overrides, not hardware register readbacks.
2. Apply [scope-lab.patch](scope-lab.patch) after the previous tail-lab patch. Inject the contents of [text-edges.json](text-edges.json) without surrounding whitespace in place of the viewer template token, as in verify.py. Baseline code 800, candidate 801. The two sessions use 800801 and 801800. The [manifest](manifest) identifies the artifacts. Only the module, controller and measurement page hashes changed. Both arms use the same binaries and page.
3. [text_mask.py](text_mask.py) optionally regenerates the edge list with Pillow 12.3.0. Run it from a scratch directory with the path to [scene.bin.gz](../hcodec-tail320/scene.bin.gz) as the argument. Keep the recorded mask for exact reproduction. The [safety checks](test_gate.py) test the C decision and field preservation. On-device trials additionally require the existing matching firmware, ABI, hardware lease, Chrome receiver, timeout guard and stock restoration. These patches are for the controlled test harness.

内核在上轮 tail-kernel 后应用 allp320.patch。新开关默认关闭，仅加载时可选。在 p1_step2_sad=320 下，extend_me320=0 只覆盖 P1，设为 1 时也覆盖三平面 FMT_YUV420 的普通非 IDR 预测帧。仅改最终寄存器低 12 位，P1 其他试验项、QP 逻辑和头部保持原样。单编码实例下的 ordinary_me320_writes 统计驱动发出的覆盖写入次数，不代表硬件回读。

上轮 tail-lab 之后应用 scope-lab.patch，按 verify.py 将文字边缘列表去掉首尾空白后填入浏览器模板。800 为基线，801 为候选，两次按相反顺序运行。与上轮相比，仅内核模块、控制器和测量页的摘要改变。两档共用完全相同的二进制和测量页。需要复核文字参考时，可在独立临时目录中使用 Pillow 12.3.0 运行 text_mask.py，参数为上轮 scene.bin.gz 路径。实机仍需匹配的固件、ABI、硬件独占锁、限时保护和恢复流程。

## Numeric records / 数字记录

Each [run](run0.jsonl.gz) has two phases. [Run 1](run1.jsonl.gz) reverses the order. Existing fields retain the [tail timing format](../hcodec-tail320/README.md). New fields include extend at start and completion, ordinary and writes in setup, and text on sampled Chrome frames. The five text counters are edge count, reference absolute gradient sum, received gradient sum projected on the reference direction, absolute gradient error sum and flat or reversed edge count. Indices address the 130,560 luma bytes in the sampled tiles. No camera images are included.

每个文件含两档，第二个文件调换顺序。extend 为生效范围，setup 记录普通 P 帧数和改写数。浏览器 text 的五项依次为文字边缘数、参考梯度绝对值之和、按参考方向投影的接收梯度和、梯度绝对误差和、消失或反向边缘数。索引对应采样块的 130,560 个亮度字节。记录中没有采集卡画面。
