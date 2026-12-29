# N1 Studio 开发交接 · 给 Claude 和后续维护者

> 本文保留早期设计与试验记录。当前版本请看 [V1.0 实机验收](V1.0.zh-CN.md)。

**从这里开始**　默认分支 `n1-gxl-linux-6.18`，本文核对的代码基线为 [638a46a](https://github.com/Viper-Boss/n1-gxl-hcodec/commit/638a46acb5eb6e4ed3751a37254ed41af13fd63a)。请先复现离线检查，再处理 USB 掉线后的安全退出和恢复。**C 候选通过了两组固定复杂画面对照，尚未通过连续 30 分钟真实播放验收。**

> **2026-12-29 更新**　USB 识别、故障诊断、退出恢复、C 的 CPU 辅助与关键帧保护、控制台指标和安装器已整合到正式源码，见[独立审查与改动说明](REVIEW.zh-CN.md)（[English](REVIEW.md)）。这些改动只做过离线验证，下文的实机验收要求仍然全部有效。

## 1. 先分清三个版本

| 位置 | 已有内容 | 接手时注意 |
|---|---|---|
| [正式插件](../../plugin/README.zh-CN.md) | 独立网页、控制服务、硬件租约、Rust 引擎、增强档和升级工具 | 上次实机核对的安装版本为 `plugin-e5af184be033`。重新连接后先确认当前版本 |
| [实验目录](../../plugin/experiments/) | 周期 IDR 修复、E、F、C 各轮补丁、源码哈希和实验数据 | C 尚未整合到正式引擎、服务、页面和安装包。单独下载最后两个补丁缺少依赖 |
| [GitHub Release v0.1.0-n1](https://github.com/Viper-Boss/n1-gxl-hcodec/releases/tag/v0.1.0-n1) | 早期 `amvenc_avc.ko` 和校验文件 | 不能用它部署当前 Studio 或复现 C |

**目标设备**　斐讯 N1，Amlogic S905D/GXL，aarch64，Linux `6.18.65-ophub`，USB 采集卡 `345f:2109`，1920×1080 MJPEG 4:2:2、30 fps。OneKVM 0.2.9 使用 3389，独立 Studio 使用 3390。以上均为上次实测环境，不保证其他设备、内核或输入格式相同。

**操作边界**　保持 OneKVM 原程序、配置、容器和端口不变。禁止刷机、替换运行内核或 DTB、重启设备、加载未经验证的模块。先备份，在独立分支工作。本文不授予新的实机操作权限。实机测试须处于用户授权范围，硬件空闲、身份及哈希核验通过后再取流。采集画面仅在内存处理，不保存或公开画面、地址、凭据、Cookie、SDP 和原始设备日志。

## 2. 先在干净检出中复核

从仓库根目录执行，使用 Git 和 Python 3.11+。以下命令只在临时目录重建候选源码并核对历史数据，不连接 N1，不执行实拍。

```sh
git status --short --branch
git log -1 --oneline
git merge-base --is-ancestor 638a46a HEAD
python3 -IB plugin/experiments/periodic30/verify.py
python3 -IB plugin/experiments/risk30/verify.py
python3 -IB plugin/experiments/tail30/verify.py
python3 -IB plugin/experiments/burst30/verify.py
```

最后一项应显示 `17 trials checked`，另列三次未完成的播放。运行时以 [burst30/verify.py 的 sources()](../../plugin/experiments/burst30/verify.py) 为准。脚本退出后临时源码树自动清除。需要继续开发时，在隔离目录复现其顺序，保留可审查的基线差异。

| 路径 | 叠加顺序，补丁路径相对 `plugin/experiments/` |
|---|---|
| HCODEC | [profile/apply.py](../../plugin/profile/apply.py) 生成基础树 → `periodic30/01-observe.patch` → `periodic30/02-protect.patch` → `risk30/hcodec.patch` → [burst30/guard.patch](../../plugin/experiments/burst30/guard.patch) |
| 引擎 | [plugin/engine/src](../../plugin/engine/src/) → `risk30/engine.patch` → `periodic30/measurement-only.patch` → `tail30/01-timing-and-candidates.patch` → `tail30/02-one-in-flight.patch` → [burst30/assist.patch](../../plugin/experiments/burst30/assist.patch) |

**不要将测量输出带入生产。** `measurement-only.patch` 会将码流送进本机测量管道。正式移植时提取功能差异，去掉测试强制刷新、码流旁路和高频日志，保留必要计数。完整内核、VDEC 源码版本、头文件、工具链、用户态测试和构建命令见 [构建与回滚](../../plugin/BUILD.zh-CN.md)。此前 ARM64 引擎 QEMU 测试 40 项通过、1 项跳过，模块通过 MODPOST。离线复核不能替代重新构建或实机验收。

## 3. 实际链路与实验开关

正式服务可从 OneKVM 已有的 MJPEG 流读取，也有单独的直采路径。最近长测在隔离环境由独立采集程序读取空闲 UVC，向引擎的 JPEG 输入管道送帧，使用独立信令和局域网 UDP 转发到 Windows 无头 Chrome 159。**尚未验证从正式 3390 页面启动 C 的全链路。**

```text
MJPEG → 最新帧邮箱 → VDEC 或单个 CPU 辅助线程
      → 按输入顺序交接 → DMA-BUF → HCODEC → H.264 → RTP/WebRTC → Chrome
```

F 固定 VDEC 滤波模式 3、四个解码输出槽、768 KiB 压缩输入、HCODEC 16.75 MiB 工作区、1 MiB 码流区、GOP 120 和 3 Mbps。压缩输入需预留 1,543 字节，单张 JPEG 上限 784,889 字节。超限停止，不得截断。实验引擎设 `N1_TAIL_VDEC=1`、`N1_TAIL_DEFER=2`、`N1_TAIL_CMA=1`，使用 `--mode=hardware --hardware-30 --jpeg-bt601-full-range`。这套参数只用于本轮 1080p30 路径，原有 60 fps 混合模式另行维护。

| 组 | N1_BURST_CPU | n1_risk_flags | 目的 |
|---|---:|---:|---|
| F | 0 | 7 | 本轮重新测量的基线 |
| B | 1 | 7 | 仅增加 CPU 辅助 |
| R | 0 | 15 | 仅改变关键帧保护 |
| C | 1 | 15 | 联合候选 |

- **调度**　引擎收到某帧后等到派发给 VDEC 已达 10 ms，下一帧到来时该任务仍未完成且有软件槽，才允许 CPU 接管新帧。硬解完成或一次 CPU 提交即解除触发。最多两个在途任务，按输入顺序交接。额外预留一套 I420 DMA 平面及第 5 个编码输入描述符，待命也消耗约 3 MiB CMA。
- **IDR**　首帧、周期和强制刷新共用判断。提示缺失或小于 4 字节、JPEG ≥ 240 KiB、码率控制累计欠账 ≥ 96,000 字节、距上个 IDR 仅 1–12 帧再次强制刷新，任一命中目标 QP 40，否则 34。保留原控制上下限和受控重试。曾触发 `-EIO` 的 256,977 字节样本只留下数字，不能声称已对原图复测。

## 4. 已知成绩与失败证据

| 同一批输入 | F | C |
|---|---:|---:|
| 先文字后复杂画面，输出 / 输入 | 324 / 330 | 330 / 330，CPU 14 帧 |
| 复杂段内请求刷新，输出 / 输入 | 323 / 330 | 330 / 330，CPU 13 帧 |
| 两段本地 P95 延迟 | 83.53 / 84.27 ms | 63.95 / 65.08 ms |
| 固定文字平均 / 最低保留率 | 91.60% / 84.19% | 94.01% / 92.26% |
| 强制 IDR 文字保留率 | 85.31% | 92.49% |

各配置每个固定输入仅跑一次。B 在文字组仍覆盖了 1 帧。12 张文字样本测量的是指定区域的边缘对比度，不能代表整场实拍。C 的独立 24 秒实拍输出 720/720，平均 2.674 Mbps，本地 P95 为 83.20 ms。详见 [完整对照](../../plugin/experiments/burst30/README.zh-CN.md) 和 [结果 JSON](../../plugin/experiments/burst30/results.json)。

**C 的三次长测均未完成。** 下列时长取最后一个完整浏览器采样，不能拼接。上一轮 [F 的 30 分钟成绩](../../plugin/experiments/tail30/README.zh-CN.md) 不能用于 C 验收。

| 有效播放 | 现象 | 已知与未知 |
|---|---|---|
| 11 分 55 秒 | 写引擎输入管道触发 `BrokenPipe` | 引擎退出原因未确定。需保留首个异常、退出码、管道关闭顺序和最后进度 |
| 20 分 03 秒 | UVC 连续报 `-71`，USB 断开，提交 URB 报 `-19` | 设备重新枚举。供电、线材、采集卡和主控尚未区分 |
| 28 分 12 秒 | USB 再次断开，恢复时设备编号互换 | 末次 IDR 序号 50,827，QP 40，返回 0。已恢复系统驱动和原设备顺序 |

最长一轮呈现 50,760 帧，接收均值 2.535 Mbps，秒级峰值 9.475 Mbps，接收至预计显示均值 53.67 ms。末次周期统计 CPU 解码 13 帧、编码错误和各类丢帧计数均为 0，整机 CPU 约 22.73%，30 秒采样最高 54°C，最低 CMA 7,824 KiB。中断时仍有在途帧，未完成排空与整场画质结算。三轮停流都超过 5 秒，浏览器冻结计数仍为 0。见 [中断快照](../../plugin/experiments/burst30/incomplete.json) 和 [最后一轮前 28 分钟曲线](../../plugin/experiments/burst30/playback.svg)。

## 5. 建议按以下顺序交付

### 第一项　先让断线与回滚可验证

1. 从 [hardware.py](../../plugin/hardware.py) 的 `baseline / preflight / reserve_camera / lease` 和 [control.py](../../plugin/control.py) 的 `_watch_feed / _watch_direct / _run` 入手。上次正常状态为 video0 系统解码器、video1 UVC 视频、video2 UVC 附属节点。异常时 UVC 占用 video0 和 video1，系统解码器变为 video2。
2. 用模拟设备树和文件描述符测试编号互换、同型号多卡、设备忙、拔出、重枚举、错误格式和回滚失败。按 USB 身份、物理路径、V4L2 能力及格式联合识别，区分视频和元数据节点。无法唯一识别时停止。不能仅凭编号加载模块、抢占设备或自动解绑 USB。
3. 建立明确的失败状态。停止新输入、结束子进程、回收 DMA 槽和文件描述符、释放租约并复核系统驱动与节点。若会话仍有效、用户未点停止且硬件空闲，才考虑有限次数退避恢复。保留现有心跳、手动停止和权限检查。先写失败用例，再改代码。

### 第二项　把 C 接到正式服务，保留回退

- [控制端](../../plugin/control.py) 的 `REQUESTS["hardware30"]` 和 [硬件端](../../plugin/hardware.py) 的 `NODES[b"P"]` 目前只传解码器、编码器两个 FD。辅助还需受控 DMA heap FD 和 `--dma-heap=fd:N`。设计独立、可选、两端一致的请求，保持旧协议可用。C 的实验分支要求 `camera.is_none()`，不要假定原生 `--uvc` 直采路径已覆盖。
- [parallel.rs](../../plugin/engine/src/parallel.rs) 处理有序交接，[mjpeg_h264_dmabuf.rs](../../plugin/engine/src/mjpeg_h264_dmabuf.rs) 处理第五个输入描述符。核对软件帧的真实 JPEG 长度随帧送入驱动。CMA 不够时安全回退或拒绝启动，测试软件槽被占用、逆序完成和编码背压。
- 在 [monitor.py](../../plugin/monitor.py) 与 [网页](../../plugin/web/) 区分硬解、CPU 帧、邮箱覆盖、就绪丢弃、重试、USB 中断和最后一帧时间。保留纯硬解及旧混合档。C 默认关闭，待验收后再决定是否启用。
- [upgrade.py](../../plugin/upgrade.py) 当前针对旧版本的定向升级，含仅允许 UI 等少量文件变化的校验。新增运行时版本必须同步更新 [打包器](../../plugin/package.py)、版本迁移、哈希、回滚和 [升级测试](../../plugin/test_upgrade.py)。不要简单删除校验或把旧包当成全新安装器。

### 第三项　重做可重复的实机验收

仓库有候选补丁、固定样本、统计和离线核验脚本。此前设备专用的 SSH、采集、Chrome 测试程序和原始逐秒日志没有全部公开。先补一个不含私有配置、可在本地记录纯数字的测试入口。先在匹配的系统原驱动上用相同采集卡做纯 MJPEG 持续采集对照，记录 UVC 序号、实际帧率、USB 事件和时间戳。若再次掉线，先排查 USB，每次只改变一个条件。

- [ ] 复现 F/B/R/C 两组 330 帧压力样本与 180 帧文字组，再测空闲采集卡。记录哪一组、哪个输入、是否有强制刷新。不要把自然变化的实拍当作逐像素同源对照。
- [ ] 从正式服务启动一次独立、连续至少 1,800 秒的 Chrome WebRTC 播放，使用真实 1080p30 输入。候选目标为满帧、平均视频码率 ≤ 3 Mbps、固定文字每个样本 ≥ 90%、无掉帧、无 `-EIO`、无断流。按实际输入速率区分 29.97 和 30。
- [ ] 分别报告采集、软硬解、编码、RTP 和呈现计数，核对分母、时钟和排空。记录首试错误与重试、平均及峰值码率、各段 P95、CPU、温度、CMA 低点和分配失败。浏览器最后帧年龄必须独立监测，分段延迟不能直接相加。
- [ ] 退出后确认候选模块已卸载、系统解码器与采集节点可用、OneKVM 健康且容器启动时间和重启次数未变、3390 空闲。发布脱敏的中英文结果和补丁，明确未通过项，保留上一版回滚路径。

**建议第一份 PR 只覆盖设备识别、失败诊断和退出恢复的离线测试与实现。** 保持编解码参数不变，便于判断问题来自采集还是调度。后续再单独合入候选、界面和升级包。
