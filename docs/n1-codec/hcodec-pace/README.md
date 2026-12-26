# N1   /   P1, RTP and Chrome

[中文报告](../HCODEC-PACE.zh-CN.md) · [English report](../HCODEC-PACE.md) · [Sender patch](pace.patch) · [Timing, viewer and harness patch](lab.patch) · [Results](summary.json)

## 离线复核

在完整仓库的这个目录内运行 `python3 -B verify.py`。需要 Linux、Git、C 编译器、UBSan 和 sha256sum。无需 root 或连接 N1。脚本会在临时目录里重建[上一轮候选](../hcodec-look/README.md)，依次应用 pace.patch 和 lab.patch，校验实验源码及回滚模拟，再从数值记录复算汇总和图表。驱动与上一轮相同。原有编译警告包括驱动缺少函数原型及引擎未使用字段。

- run0 为 900 和 901，run1 为 902 和 904，run2 为 907 和 900。每轮两个三位数拼接成 choice，更新其摘要。manifest 对应首轮，后两轮仅替换 choice 及其摘要。重建后二进制文件可能因工具链或构建目录不同而改变，禁止跳过摘要或模块校验。
- 900 加位掩码选择实验。位 0 只调整编码线程 nice，位 1 控制大关键帧分批发送，位 2 控制测试接收端抖动缓冲。全部使用 look_ahead=0 和 look_ramp=1。仅在合成实验中设置 N1_IDR_SPREAD=1 并开启历史探针时，发送器才分批。
- packets 记录帧号、是否分批、随后每个包相对于该帧开始写入的完成微秒数和 RTP 字节数。sender 使用相对入队时间加排队、准备和封包时间还原起点。edge 和 tail 对齐到同一 P1，调度等待为重叠观测，不能重复计入调用时间。summary 的 pace.stages 及 split.info 覆盖 33 次，保留的 edge 汇总使用旧版前 16 次窗口。
- 只发布数值记录。复核无需码流。重提取需自备对应哈希的本地合成 tap 文件、[合成输入](../hcodec-tail320/scene.bin.gz)解压后的 scene.bin、[文字掩模](../hcodec-allp320/text-edges.json)、Pillow、NumPy、imageio-ffmpeg 和 Windows Chrome。仅限合成输入，不要在用户画面上开启取样。

## Offline verification

Run `python3 -B verify.py` here in a full checkout on Linux with Git, a C compiler, UBSan and sha256sum. No privileges or N1 connection are needed. The verifier reconstructs the [previous candidate](../hcodec-look/README.md), applies pace.patch then lab.patch, validates source digests and rollback simulations, and recomputes the summary and plot from numeric records. The driver source stays unchanged. Existing build warnings include missing kernel prototypes and unused engine fields.

Run 0 uses 900 and 901, run 1 uses 902 and 904, run 2 uses 907 and 900. Concatenate each pair for choice. The manifest is for run 0. Only choice and its digest change later. Build paths and toolchains may change the binary hashes. Retain digest and module checks. Codes add a bit mask to 900. Bits 0, 1 and 2 select encoder nice, large keyframe spreading and the receiver jitter target respectively. All arms fix look_ahead=0 and look_ramp=1. Spreading requires both N1_IDR_SPREAD=1 and the active lab history probe.

Each packets row contains a frame index, spread flag and pairs of completion offsets in microseconds and RTP byte counts. The sender record supplies the relative enqueue time plus queue, setup and packetization intervals. Worker wait overlaps elapsed time. The pace.stages and split.info fields use all 33 scheduled P1 frames. The legacy edge aggregate retains 16.

Only numeric traces are published. Verification needs no bitstream. Re-extraction requires corresponding local synthetic tap files, scene.bin uncompressed from the [fixture](../hcodec-tail320/scene.bin.gz), the [text mask](../hcodec-allp320/text-edges.json), Pillow, NumPy, imageio-ffmpeg and Windows Chrome. Use only synthetic input. An example for run 0 follows.

```sh
python -B blockmap.py 0-900 0-901
python -B measure.py --scalar 0-900 0-901
python -B onset.py 0-900 0-901
python -B webcheck.py 0-900 0-901
```
