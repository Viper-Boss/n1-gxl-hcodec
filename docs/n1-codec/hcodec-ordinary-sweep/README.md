# Ordinary P sweep · 普通 P 帧阈值扫描

[English report](../HCODEC-ORDINARY-SWEEP.md) · [中文报告](../HCODEC-ORDINARY-SWEEP.zh-CN.md)

## Offline check / 离线复核

From this directory on Linux or WSL with Python 3, Git, a C compiler and sha256sum, run the following command. It never accesses the N1. 在本目录运行下列命令，仅在临时目录重建补丁链并复算数值、图表和恢复检查，不连接设备。

```sh
python3 -B verify.py
```

- [ordinary.patch](ordinary.patch) applies **after** [allp320.patch](../hcodec-allp320/allp320.patch) and its prerequisites. [verify.py](verify.py) lists the exact order. Use a disposable tree. Only the kernel patch is a driver change. The old experimental boolean is replaced by a read-only numeric parameter. Zero and unsupported thresholds preserve the original ordinary field. 候选补丁依赖上轮实验链，不能直接应用于生产树。普通帧参数默认关闭。
- [tap.patch](tap.patch) and [lab.patch](lab.patch) are synthetic-only instrumentation. The controller verifies the replay hash, uses an exclusive tmpfs output and leaves the camera idle. Never enable this diagnostic output on a live source. Pairs use choices 320192, 256224 and 288320. The original per-pair timeout and recovery checks remain in force. 仅用于合成图实验，禁止将码流采样补丁用于真实采集。保留超时保护和逐对回滚。
- [manifest](manifest) records the measured deployment hashes. Only code, charts and numeric records are published. Raw streams and executable artifacts are excluded. The offline check validates the recorded measurements and their consistency, without recreating missing pixels or claiming a fresh hardware run. 清单为实测版本摘要，公开包不含码流或二进制驱动。离线校验不会重新产生硬件测量值。

## Files / 数据

Pair numbers 0, 1 and 2 follow the order above. Each runN.jsonl.gz includes two arms, counters, timing, browser samples and restoration. For each pair and level, q contains FFmpeg 7.1 default measurements, scalar repeats with CPU flags disabled, chrome contains WebCodecs preference results, mv holds PyAV edge and motion statistics, mb holds onset macroblock counts. In summary.json use continuous.chrome.p1_60 and continuous.chrome.position for the primary Chrome measures. Position 0 means IDR, positions 1–89 are predicted pictures. The separate continuous.position describes default FFmpeg. 逐帧主结果取 Chrome 分支，位置 0 为 IDR，位置 1～89 为 P 帧。每个位置跨 16 个周期汇总。两套 FFmpeg 输出独立保留。

For a new authorized synthetic reproduction, the matching local tapN-LEVEL.bin file contains repeated little-endian timestamp i64 in ns, size u32 and Annex B bytes. Use the corresponding numeric log in a scratch directory. The example assumes the sibling fixture and text mask are available. Python packages include numpy, Pillow, imageio-ffmpeg and av. The WebCodecs step uses a disposable Windows Chrome profile and a loopback server. Rebuild metrics only in a private copy. 重新提取画质需要同一轮的本地合成码流与日志，以下为单档示例。请在副本运行，避免覆盖已发布记录。

```sh
python -B measure.py 0-320
python -B measure.py --scalar 0-320
python -B webcheck.py 0-320
python -B probe.py 0-320
python -B onset.py 0-320
```

The onset parser expects the FFmpeg 7.1 macroblock debug layout. It excludes the initial probing context and checks the frame count. 解码器版本可能改变调试格式和像素结果。解析器过滤探测阶段并核对实际帧数。