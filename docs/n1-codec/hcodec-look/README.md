# N1  /  IDR forecast and P1

[中文实测](../HCODEC-LOOK.zh-CN.md) · [English report](../HCODEC-LOOK.md)

On Linux run `python3 -B verify.py` with Git, a C compiler, UBSan and sha256sum. The offline verifier reconstructs the [prior B candidate](../hcodec-mb/README.md), applies [look.patch](look.patch) and [lab.patch](lab.patch), tests the extracted C helpers, checks build input hashes and rollback simulations, and replays the numeric traces including QP changes before checking summary.json and look.svg. 无需连接设备。离线复核包括源码、预算、过渡、回滚模拟、逐帧 QP、指标与图表。

- Both look_ahead and look_ramp default off. The modes are 800 + bit 0 forecast + bit 1 ramp. Choices 800801 then 802803 keep mb_trial=25 and mb_reserve=1. The second session reuses identical binaries, updating choice and its digest. The device build passed MODPOST, module metadata and firmware checks. 原驱动仍有函数缺少声明的警告。四档共用同一模块和引擎，仅两个只读加载开关不同。
- runN holds numeric traces. map contains macroblock counts and QP summaries. out contains top-row measures and CRCs. mb stores bright-onset labels. scalar and chrome hold quality measurements. The plot uses 33 cycles for QP and 16 for contrast. 图中虚线为 85% 目标。原始码流与设备凭据不进入仓库。
- Re-extraction requires matching local synthetic tapN-CODE.bin, scene.bin and text-edges.json plus Pillow, numpy, imageio-ffmpeg and Windows Chrome. Example commands are `python -B blockmap.py 1-803`, `python -B measure.py --scalar 1-803`, `python -B onset.py 1-803` and `python -B webcheck.py 1-803`. Use the tap only with synthetic content. 仅使用同轮合成输出，严禁用于私人桌面取流。
