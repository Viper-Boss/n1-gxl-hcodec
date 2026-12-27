# 3390 控制台 · 采集卡直连候选

> [现行独立插件与操作说明](../../plugin/README.zh-CN.md) · [增强档实测](../../plugin/evidence/RESULTS.zh-CN.md) · 本文保留早期版本的设计和测试记录。

[English](UVC-CONSOLE.md) · [控制台补丁](uvc-direct-console.patch) · [引擎补丁](uvc-direct.patch) · [上轮实拍](UVC-DIRECT.zh-CN.md)

[直采合并补丁、HCODEC 固定索引与对照结果](UVC-IMPORTS.zh-CN.md)

[后续候选 · 独立控制台限时共享输入与对照数据](UVC-BRIDGE.zh-CN.md)

[后续候选 · 停止回收与离线 WebRTC 联测](UVC-STOP.zh-CN.md)

**当前状态为本地验证通过，尚未部署或完成实机联测。** 这份补丁给独立控制台增加输入开关，沿用原来的三档解码模式。默认仍使用 OneKVM 的 MJPEG 流。上轮 29.99 fps 是独立直采引擎在 Chrome 上的短测结果，控制台接入后的帧率、内存和回滚行为仍需在 N1 上复核。

![直采选项的桌面预览，来自本地模拟接口，无实拍画面](uvc-direct-ui-1400.png)

[查看 390 像素宽手机预览](uvc-direct-ui-390.png)。两张图均使用本地模拟接口，演示手动勾选后的状态。页面加载时默认不勾选，也不自动取流。

## 操作方式

仅在安装匹配的候选版本并启用直采能力后适用。

1. 在同一浏览器、同一主机名下登录 OneKVM，保留纯 MJPEG。先关闭占用采集卡的预览及其他程序。设备必须已经是 1920×1080、30 fps、MJPEG 4:2:2。
2. 打开 3390，选择「硬件解码」，勾选「采集卡直连」。切到 CPU 软解或混合档会清除勾选。仅切换开关不会启动摄像头。
3. 点击「启动转码」，确认变为运行中后点击「连接播放」。未获授权、设备繁忙或格式不符时应显示错误，服务不会自动切到其他输入。
4. 用启动时的登录会话点击「停止」。断开播放仅关闭浏览器连接。停止转码才会归还采集卡并触发驱动恢复。若提示未确认恢复，请检查硬件服务日志与原模块状态，勿强制卸载或连续启动。

## 数据路径与权限

```mermaid
flowchart TD
    A["3390 独立控制台"] --> B["会话校验与来源检查"]
    B --> C{"硬解档并勾选直连？"}
    C -->|"否"| D["OneKVM MJPEG → 引擎标准输入"]
    C -->|"是"| E["硬件服务核验设备并预留 UVC 缓冲"]
    E --> F["通过 Unix 套接字传入 UVC、VDEC、HCODEC 句柄"]
    F --> G["直采引擎 → VDEC → DMA-BUF → HCODEC"]
    G --> H["H.264 / WebRTC"]
    D --> H
```

- **两个开关。** 服务端需同时使用 `--enable-engine --on-demand --direct-uvc`。页面请求 `POST /api/start` 的 JSON 为 `{"mode":"hardware","direct":true}`。省略 `direct` 时走旧路径。直采不接受软件和混合档。状态接口分别提供 `direct_enabled` 和 `direct_active`，后者表示任务已选择直采，实际出帧应核对 `state` 和编码计数。
- **鉴权。** 继续检查 Origin、OneKVM 登录会话、采集设备与串流模式。直采取流期间只读配置和串流模式，跳过设备回读和 OneKVM 视频接口。约每 15 秒复核会话，控制页离线超过 90 秒、持续 5 秒无编码进展、硬件租约断开或串流模式切换时走停止流程。
- **设备独占。** 沿用系统硬件锁、进程身份、模块与固件哈希、内核和设备检查。仅匹配此 N1 的 `345f:2109`、`/dev/video1` 和 `uvcvideo`。先检查占用，再按 ARM64 V4L2 接口读取格式与帧率，预留两个 MMAP 缓冲。失败时在切换驱动前退出。原始文件描述符通过 SCM_RIGHTS 传递给控制器，再交给引擎。服务的设备隔离和防火墙规则保持原样。
- **启动和回收。** 直采需要 WebRTC 套接字与首批 H.264 输出计数同时就绪才显示运行中。引擎退出后，控制器关闭句柄并等待硬件服务回复恢复结果。若驱动卡死或主机掉线，软件无法保证成功回滚。

## 怎样读性能数字

引擎 CPU 由进程用户态和内核态时间差计算，单核为 100%，含 WebRTC 工作。PSS 来自 `/proc/PID/smaps_rollup`，不含全部内核视频缓冲。无权限时显示空值。两项均只统计引擎，不含 OneKVM 和控制器。原有整机 CPU 和内存仍单独展示。

输入输出码率降幅按同一统计窗口的 `1 − H.264 码率 / MJPEG 输入码率` 计算，抽帧与队列丢帧也会影响数值。它不包含 RTP、加密或网络头部开销。需同时看输入帧率、编码帧率、发送帧率和浏览器呈现。

## 离线复现

在仓库外的新目录下载 [原始源码包](n1-codec-source.tar.gz) 和页首两份补丁，按顺序应用。引擎和控制台补丁分别独立维护。

```sh
mkdir service
tar -xzf n1-codec-source.tar.gz -C service
cd service
git apply --check ../uvc-direct.patch
git apply ../uvc-direct.patch
git apply --check ../uvc-direct-console.patch
git apply ../uvc-direct-console.patch
aarch64-linux-gnu-gcc -Wall -Wextra -Werror -fsyntax-only test_uvc_abi.c
python3 -B -m unittest discover -v
node test_playback.cjs
python3 -B test_direct_ui.py /path/to/chrome
```

界面测试在 Windows 上可用默认 Chrome 路径执行 `python -B test_direct_ui.py`。Linux 需指定浏览器路径。

以上命令只检查源码与本地模拟设备。可在已配置[构建依赖](ARCHITECTURE.zh-CN.md)的环境执行 `N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh`。原安装脚本绑定旧版本与固定哈希，不适用于新候选。不要直接覆盖现有部署。

本轮通过 26 项 Python 测试、ARM64 V4L2 布局断言、播放器与呈现间隔测试、桌面及手机视口 Chrome 检查。模拟测试覆盖占用拒绝、句柄顺序、会话过期、启动失败、停止和缺失恢复确认。引擎另通过 11 项原生测试、WebRTC 回环、11 项 ARM64 QEMU 测试和静态构建。

**实机验收仍待完成。** 需要在空闲 N1 验证相同文件描述符预留及重新申请缓冲、系统服务权限、真实登录、网页启停和浏览器连续播放。结束后核对采集卡、原驱动、容器及服务状态。此候选未修改 OneKVM、内核、设备树或已部署的 3390 服务。

干净重建的 ARM64 文件与上轮直采实测引擎 SHA-256 一致。

`c6d42c514271454bbf8e9705cb7bc60658acb58595bc8d4447c3f985fd0ed973`
