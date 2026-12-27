# N1 独立代码审阅：VDEC PSCALE 锐利亮度候选与 1080p60 收敛建议

> **历史候选 · [LYJ-R 的 PR #1](https://github.com/Viper-Boss/n1-gxl-hcodec/pull/1)**
>
> 本文记录原始审阅时的验证状态。现行 3390 插件已采用模式 3，增加了模块初始化前的参数校验，并在 N1 上完成合成图实测。请使用[现行构建步骤](../../plugin/BUILD.zh-CN.md)和[现行补丁](../../plugin/profile/vdec-pscale-sharp-luma.patch)，两份补丁不能叠加。本页的离线脚本只验证同目录下的原始候选。详见[实测数据与限制](../../plugin/evidence/RESULTS.zh-CN.md)。
>
> **Historical proposal.** The current plugin uses mode 3 with earlier parameter validation. The offline test here covers the original patch only. Use the [current build](../../plugin/BUILD.md) and [N1 measurements](../../plugin/evidence/RESULTS.md). Do not stack the two patches.

[架构与历次实验](ARCHITECTURE.zh-CN.md) · [自适应校正与 30 分钟实拍](ADAPTIVE-60.zh-CN.md) · [采集卡直连](UVC-DIRECT.zh-CN.md) · [内核候选补丁](vdec-pscale-sharp-luma.patch) · [离线校验脚本](vdec-pscale-tests/verify_pscale_patch.py)

**默认关闭，未在 N1 上机验证。** 本文记录基于基线提交 `ea3fae1` 的独立审阅发现、针对 VDEC 水平亮度模糊的可选内核补丁以及 1080p60 后续收敛建议。所有未在 N1 实测的画质、CPU 与帧率预期均明确标注为「**假设 / 待真机验证**」。

本 PR 为纯增量提交，不修改 OneKVM 0.2.9、不修改已验证的基线补丁（`n1-gxl-mjpeg-decoder-experimental.patch`、`n1-gxl-h264-planar-input-experimental.patch`）、不修改 `venc-h264/`、固件、DTB 或启动项。

---

## 1. 核心发现：VDEC 水平亮度模糊的驱动源码定位

在 [ARCHITECTURE.zh-CN.md](ARCHITECTURE.zh-CN.md) 的「混合解码的亮度校正」实验中，实测发现：

- 用同一幅 4:2:2 Q55 合成图预测 VDEC 亮度输出时，权重集中在同一行的左、中、右三点：`[0.2504, 0.5002, 0.2503]`（截距约 `0.42`），当时标注为「尚不能定位到固件中的具体处理单元」。
- 在 1080p60 混合模式下，VDEC 与 `libyuv` 的亮度差异使 HCODEC 均值耗时从 `13.855 ms` 暴涨至 `23.243 ms`（`+9.388 ms`，`+40.4%`）。
- 用户态目前的绕行方案是在 CPU 解码帧上执行水平模糊校正：固定滤波让无纹理桌面文字对原图的 Y PSNR 下降 `8.27 dB`（`38.48 -> 30.21 dB`），线程 CPU 耗时均值 `2.017 ms`；后续自适应滤波（`ADAPTIVE-60.zh-CN.md`）仍需每 CPU 帧 `3.36 ms` 线程时间（`3.41 ms` 经过时间），且仅在 CPU 端近似匹配 VDEC 的模糊。

在基线补丁 [n1-gxl-mjpeg-decoder-experimental.patch](n1-gxl-mjpeg-decoder-experimental.patch) 的 `drivers/staging/media/meson/vdec/codec_mjpeg.c` 中，可直接定位到对应的驱动写入：

```c
/* Four-point triangle filter used by the MJPEG firmware. */
static const u32 filt_coef[] = {
	0x20402000, 0x20402000, 0x1f3f2101, 0x1f3f2101,
	...
};

static void codec_mjpeg_init_scaler(struct amvdec_core *core)
{
	static const u8 init_addresses[] = { 74, 82, 78, 86 };
	static const u8 phase_addresses[] = { 73, 81, 77, 85 };
	...
	amvdec_write_dos(core, PSCALE_BMEM_ADDR, 0);
	for (i = 0; i < ARRAY_SIZE(filt_coef); i++) {
		amvdec_write_dos(core, PSCALE_BMEM_DAT, 0);
		amvdec_write_dos(core, PSCALE_BMEM_DAT, filt_coef[i]);
	}
	...
	for (i = 0; i < ARRAY_SIZE(phase_addresses); i++) {
		amvdec_write_dos(core, PSCALE_BMEM_ADDR, phase_addresses[i]);
		amvdec_write_dos(core, PSCALE_BMEM_DAT, 0x10000);
	}
}
```

- `filt_coef[0] = filt_coef[1] = 0x20402000`，按 4 个 8 位 tap（除以 `0x80 = 128`）拆解恰好是 `[0x20, 0x40, 0x20, 0x00] / 128 = [0.25, 0.50, 0.25, 0.00]`。
- `phase_addresses` `{73, 81, 77, 85}` 被写入 `0x10000`（1.0× 步长，不缩放），因此在 1:1 亮度输出下始终采样 phase 0 的四点三角滤波核。
- 该值与实测回归系数 `[0.2504, 0.5002, 0.2503]` 高度吻合（误差在取整与量化噪声范围内）。

---

## 2. 可选候选补丁与模式设计

新增补丁 [vdec-pscale-sharp-luma.patch](vdec-pscale-sharp-luma.patch) 仅修改 `drivers/staging/media/meson/vdec/codec_mjpeg.c`，与 [vdec-recycle-wake.patch](vdec-recycle-wake.patch)（仅改 `vdec.c` / `vdec.h`）**完全无文件重叠**，支持双向顺序干净叠加。

新增只读模块参数 `mjpeg_pscale_filter`（`uint`，默认 `0`，权限 `0400`）：

| 模式 | `filt_coef[0..1]` | `filt_coef[2..32]` | 设计目的 |
| --- | --- | --- | --- |
| `0`（默认） | `0x20402000` | 原表不变 | 与原驱动 100% 字节一致 |
| `1` | `0x00800000`（`[0, 128, 0, 0] / 128`） | 原表不变 | Amlogic 常见单位脉冲系数，保留分数相位项供色度下采样 |
| `2` | `0x00800000` | 全部 `0x00800000` | 诊断对照：排查 1:1 亮度是否索引了非 0 相位项 |
| `3` | `0x017e0100`（`[1, 126, 1, 0] / 128`） | 原表不变 | 有符号 8 位安全回退（所有 tap 字节 `<= 0x7f = 127`） |

非法值（`> 3`）在 `codec_mjpeg_start()` 最开头直接返回 `-EINVAL`，不触碰任何硬件寄存器。

### 明确标注为「假设 / 待真机验证」的预期与风险

- **假设 A（待真机验证）**：`mode=1` 或 `mode=3` 可消除 VDEC 1:1 水平亮度模糊，提升 1080p30 桌面细字锐度，并显著缩小 VDEC 与 `libyuv` 的 Y 平面误差。
- **假设 B（待真机验证）**：若 VDEC 与 `libyuv` 亮度足够接近，1080p60 混合模式有望移除 CPU 端的亮度模糊（参考当前实测：固定 NEON 约 `2.017 ms` / 自适应约 `3.36 ms` 线程时间），同时避免触发此前约 `+9.4 ms` 的 HCODEC 退化并恢复约 `8 dB` 桌面文字清晰度。
- **硬件风险 1（tap 符号位）**：Amlogic VPP scaler 常见表项使用 `0x00800000` 作为 phase-0 单位系数，但 `PSCALE` 对单个 tap 字节是否按有符号 8 位解释（`0x80 = -128`）尚未在 GXL 硅片上核实。若 `mode=1` 出现亮度异常/反色/溢亮，立即改测 `mode=3`（最大字节 `0x7e = 126`）。
- **硬件风险 2（色度共用系数表）**：4:2:2 → 4:2:0 垂直色度抽样可能复用同一张 `filt_coef[]` 表。因此 `mode=1/3` 刻意保留 `2..32` 的原分数相位项，真机验证需重点检查 U/V 平面与彩色文字边缘。
- **硬件风险 3（是否仍有其他内部滤波）**：若 `mode=1/2/3` 均未改变 `[0.25, 0.50, 0.25]` 响应，说明该滤波位于固件内部其他单元或 `PSCALE` 固定通路，可凭实验结果直接排除 `filt_coef[]` 猜想。

---

## 3. 离线验证与复现

验证脚本 [verify_pscale_patch.py](vdec-pscale-tests/verify_pscale_patch.py) 仅依赖本仓库文件：

```sh
python3 docs/n1-codec/vdec-pscale-tests/verify_pscale_patch.py
```

校验内容包括：

1. 从基线补丁重建 `codec_mjpeg.c`，执行 `git apply --whitespace=error-all` 与 `git apply -R --check`。
2. 校验与 `vdec-recycle-wake.patch` 修改路径集合无交集。
3. 从打好补丁的源码提取实际宏、参数、`filt_coef[]`、`codec_mjpeg_filt_coef()`、`codec_mjpeg_init_scaler()`、`codec_mjpeg_start()`，使用 `cc -std=c11 -Wall -Wextra -Werror` 编译运行 C 桩测试，覆盖：
   - 默认模式为 `0` 且权限为 `0400`；
   - `mode=0/1/2/3` 均写入 33 对系数，且每项 4 字节之和严格为 `128`（DC 增益 `1.0`）；
   - `mode=0` 与原表逐字一致，`mode=1/3` 保持 `2..32` 不变，`mode=3` 所有 tap 字节 `<= 0x7f`；
   - `init_addresses`、`phase_addresses`（`0x10000`）与 `PSCALE_RST` 写入序列完全未变；
   - 非法模式 `4`、`5`、`UINT_MAX` 均返回 `-EINVAL` 且 DOS 寄存器写入次数为 `0`。

在匹配的 `6.18.65-ophub` ARM64 内核树上打补丁时，应在应用 `n1-gxl-mjpeg-decoder-experimental.patch` 后再应用 `vdec-pscale-sharp-luma.patch` 并重新编译 `meson-vdec` 模块（本机无目标内核头文件，未执行内核模块编译与 N1 加载）。

---

## 4. N1 真机 A/B 验收条件、失败判据与回退

1. **阶段一：单帧 / 短序列画质对照（不启动 WebRTC）**
   - 输入同一组 1080p 文字桌面 + 彩色细线 4:2:2 测试图，按 `mode=0 -> 1 -> 3 -> 2 -> 0` 顺序单独运行 VDEC。
   - 记录：VDEC 相对原图与 `libyuv` 的 Y/U/V MAE、PSNR、SSIM、亮度均值（排查符号位异常）及彩色边缘振铃；若 `mode=1` 异常则改用 `mode=3` 继续判定。
   - 核对固件返回的错误、超时与 `dmesg` 告警。
2. **阶段二：1080p60 混合模式去模糊对照（仅在阶段一通过后执行）**
   - 对比「原 `mode=0` + CPU 亮度校正」与「`mode=1/3` + 关闭 CPU 亮度校正」。
   - 同时记录：采集帧率、VDEC 耗时与帧率、CPU 软解耗时、HCODEC 均值/P95 耗时、浏览器呈现**真实新帧率**（重复帧不计入）、P95 帧间隔、CPU 占用、CMA/内存、温度及 RTP 实际带宽。
3. **失败判据**
   - 出现任何撕裂、反色、整体亮度偏移、明显色度伪影、内核超时或告警；
   - 或关闭 CPU 模糊后 HCODEC 耗时相对当前基线明显回退（例如回到 `> 18–20 ms`、无法稳定维持 `< 16.67 ms` 预算）。
4. **回退方式**
   - 参数回退：不传 `mjpeg_pscale_filter` 或设置 `mjpeg_pscale_filter=0` 即完全恢复默认滤波表。
   - 模块回退：卸载候选 `meson-vdec.ko` 并恢复原模块。

---

## 5. 对最新仓库（`ea3fae1`）的独立审阅与 4 步收敛建议

### 硬件边界判断

- GXL `VDEC_1` 在 `666.67 MHz` 下，1080p 4:2:2 MJPEG 分段实测约 `93%` 时间位于 `ESParser` 返回至 VDEC 完成中断之间，单路纯硬解天花板约 `31–37 fps`（[ARCHITECTURE.zh-CN.md](ARCHITECTURE.zh-CN.md)、[UVC-DIRECT.zh-CN.md](UVC-DIRECT.zh-CN.md)）。
- 因此：**1080p30 与 720p60 应走全硬解；1080p60 无法仅靠 VDEC 全硬解实现，采用混合解码（VDEC + 2 个 CPU 线程 → HCODEC）是正确的架构方向。**

### 进展分层（区分已实测与纯离线堆积）

- **高价值已上机成果（前段提交 `0752dcd..93cbfb5`）**：
  - 30 分钟 Chrome 1080p60 实拍（[ADAPTIVE-60.zh-CN.md](ADAPTIVE-60.zh-CN.md)）：全程 `57.22 fps`，后 20 分钟 `59.81 fps`；
  - `capture_vmalloc` 补丁：复杂纹理完整编码中位耗时降 `2.26 ms`、每个 CAPTURE 槽省 `1 MiB` CMA；
  - 1080p30 `uvc-direct` 直采：CPU 降 `45.8%`（`17.10% -> 9.27%`），Chrome 呈现 `29.99 fps`；
  - VDEC 分段 kprobe 确证主要耗时在固件内部。
- **待收敛的离线堆积（后段提交 `f038d85..ea3fae1`）**：
  - 连续增加了 12+ 份串联离线补丁（含数千行级控制台补丁），尚无对应 N1 实测数据，且使「1080p30 直采线」与「1080p60 混合线」出现分叉；
  - 已部署服务与 `n1-codec-source.tar.gz` 仍停留在早期基线。

### 建议的 4 步落地路线

1. **先做最小 N1 单点实验**：按本文第 4 节验证 `vdec-pscale-sharp-luma.patch`（优先测 `mode=1` 与 `mode=3`）。
2. **冻结低 ROI 离线补丁、收敛统一主线**：
   - 暂缓收益极小或引入 CMA 风险的未测候选（如 `rtp-stream` 仅微秒级拷贝节省、`uvc-shared-input` 可能增加 CMA 占用、`uvc-ahead` 尚无实测收益）；
   - 将已实测通过的组件（`capture_vmalloc`、`uvc-imports`、`uvc-stop`、`uvc-refresh`、`hybrid-cpu-pool` 以及经单次合成验证的 `compact_v4l2_cma`）收敛到统一服务主线，使同一套代码按档位支持 1080p30 全硬解与 1080p60 混合解码。
3. **定向诊断 30 分钟长测中约 230 秒跌至 `40.66 fps` 的区间**：
   - 在 [ADAPTIVE-60.zh-CN.md](ADAPTIVE-60.zh-CN.md) 中，低速窗口（合计约 `230 s`）对应 `JPEG 285,820 B`、`HCODEC 24.44 ms`（`4,404 / 4,904` 次解码后丢帧发生在此阶段）。
   - 用现有 kprobe 区分该退化来自「残留的 VDEC/CPU 色度或亮度差异」还是「复杂画面下 HCODEC P 帧运动估计的硬件耗时上限」。仅在确认属于硬件上限后，再评估 ME 参数或自适应 QP 调整。
4. **全链路真机验收并替换旧部署**：在 N1 上完成采集、硬解/软解、编码、浏览器真实新帧率、P95 帧间隔、CPU、CMA/内存、温度与 RTP 带宽的完整验收后再替换现网服务，全程保持 OneKVM 0.2.9 原样。
