# N1 独立视频服务原理

[English](ARCHITECTURE.md) · [独立服务源码包](n1-codec-source.tar.gz)

这套设计让原版 OneKVM 继续负责 USB 采集、键盘鼠标控制和登录。N1 上另一个进程通过回环地址取得已压缩的 MJPEG 帧，用 GXL 芯片转成 H.264，再通过 WebRTC 发送给观看端。视频发送、解码档位、性能监控和 OneKVM 分别更新。

![N1 独立转码链路和各模块职责](pipeline.svg)

![N1 实机独立控制台的性能监控页面](console-n1.jpg)

截图为实机的监控状态。CPU 和内存由 N1 采样，转码数据在任务启动后出现。

## 从 HDMI 到浏览器

| 环节 | 组件 | 数据与职责 |
| --- | --- | --- |
| HDMI 输入 | Mac mini 或其他 HDMI 源、USB UVC 采集卡 | 采集卡将 HDMI 画面转成 MJPEG，N1 的 `uvcvideo` 提供视频设备。实机样机为 `345f:2109`，枚举为 USB 2.0、480 Mb/s 总线。 |
| USB 采集和鉴权 | 原版 OneKVM v0.2.9、`mjpeg_source.py` | OneKVM 持有 UVC 设备。独立服务使用已有登录会话读取本机 `/api/stream/mjpeg`，只解析 multipart 中的压缩 JPEG。适配不带 `Content-Length` 的 OneKVM 分段。 |
| 硬解 | `meson_vdec`、GXL VDEC、`vmjpeg_mc` | 候选模块提供 `MJPG` 输入，输出经验证的 YUV420M 三平面缓冲区。标准内核模块缺少该 MJPEG 路径。 |
| 软解 | `libyuv`、ARM CPU、Linux CMA DMA Heap | 以 `MJPGToI420` 将 JPEG 解码到可由编码驱动导入的 Y、U、V 缓冲区。CPU 映射写入会作 DMA-BUF 同步，复用缓冲区并填充对齐边缘。 |
| 调度与内存共享 | Rust 引擎、V4L2 M2M、DMA-BUF | 原始帧使用 `YM12` 的三平面布局。硬解导出的文件描述符由编码器导入，跨模块不需要把每像素数据复制到 CPU。压缩 JPEG 的回环传输仍有复制。 |
| 硬编码 | `amvenc_avc`、GXL HCODEC | 独立编码线程按时间戳输入帧并生成 Annex B H.264，处理请求码率、关键帧和关键帧携带的 SPS/PPS。候选模块支持 `YM12`，原模块只枚举 NV12/NV21 及其多平面变体。 |
| 网络与播放 | WebRTC、RTP、浏览器 H.264 解码器 | Rust 在同一进程中打包码流。每帧使用同一 90 kHz RTP 时间戳，大 NAL 按 FU-A 分片。浏览器通过 WebRTC 接收并解码。当前实现采用可直连的局域网和单个播放连接。 |
| 控制与监控 | Python、systemd、网页 | 独立服务展示模式、资源和帧级统计。信令经本机 Unix 套接字交给引擎。登录会话只在运行任务时存于内存。监控单元可以随系统启动。 |

## 三档如何分工

**硬件解码**由 VDEC 解 JPEG，并把 DMA-BUF 交给 HCODEC。CPU 负责帧头、队列和网络，像素解码与编码都由固定功能硬件执行。这条路径仍需要内核分配捕获缓冲区。

**CPU 软解**由多个 libyuv 工作线程解 JPEG。编码沿用 HCODEC。该档用于兼容性与同帧率 CPU 对照。

**硬解优先 ＋ CPU 补帧**在硬件忙时，把不同的原始 JPEG 帧分给空闲 CPU 线程。默认两个线程可以在不同核心上调度。软件和硬件共享一个编码器，编码线程工作时仍可继续调度解码。队列有界，拥塞时保留较新帧，过期帧计入丢帧。补的是同一输入中尚未解码的原始帧，无插帧算法。

1080p60 的 H.264 运行点需要在 SPS 中声明足够的级别。引擎保留 GXL Baseline profile，按配置尺寸、帧率和码率提高最低级别。常规码率的 1080p30 使用 Level 4.0，1080p60 使用 Level 4.2。源设为 60 Hz，只说明配置允许每秒接收 60 张 JPEG。浏览器实际收到的帧率来自运行采样。

## 指标怎么看

- **CPU／内存**是独立网页读取到的整机数据。软解的等效核心数用解码线程 CPU 时间除以实际采样时间。两个线程参与，可以合计只用不足一颗核心。
- **链路时间**分别记录 VDEC、libyuv、HCODEC 和 RTP 封包的平均处理时间。各环节并行工作，不能简单相加为 HDMI 到屏幕的端到端延迟。
- **输入和输出帧率**分别记录 MJPEG 到达、送入 H.264、编码完成、RTP 封包及发送、浏览器解码完成。分开观察可以辨认丢帧发生在哪一段。
- **码率**分别统计 JPEG/H.264 视频净载荷和 RTP 首发数据。浏览器接收统计包含其看到的 RTP 数据。浏览器数值和网卡总流量的统计范围不同。
- **内存实测**中的进程 PSS 不包含驱动持有的 CMA/DMA 缓冲区。计算整条链路的内存节省需要在相同帧率下同时测这两部分。

## 兼容与验证范围

已在 Phicomm N1（Amlogic S905D/GXL、ARM64、Linux `6.18.65-ophub`）使用合成 4:2:2 MJPEG 色卡验证三档。各档使用相同 JPEG、3 Mbps 编码目标和约 1.5 秒采样。

| 1080p 输入 | 解码档位 | 输出帧数 | 实际耗时帧率 | 时间戳帧率 | 引擎 CPU，单核计 100% | 进程 PSS | H.264 净码率 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 fps | 软解 | 46/46 | 29.38 | 30.00 | 76.1% | 4.36 MiB | 0.197 Mbps |
| 30 fps | 硬解 | 46/46 | 28.46 | 30.00 | 7.8% | 3.83 MiB | 0.389 Mbps |
| 60 fps | 硬解 | 76/94 | 45.59 | 48.39 | 9.0% | 3.88 MiB | 0.516 Mbps |
| 60 fps | 混合 | 92/94 | 55.23 | 59.32 | 70.6% | 4.48 MiB | 1.873 Mbps |

实际耗时帧率包括启动和收尾。此表码率受色卡内容影响。独立 WebRTC 在电脑浏览器上用 1080p 合成色卡验证过。真实采集卡的长时间负载、HDMI 源与浏览器组合、Mac 端播放仍需实测。

原版 OneKVM 使用 WebRTC 和 `V4L2 M2M` 时，选中的是 H.264 编码器。若正在用的内核解码模块没有 MJPEG 接口，JPEG 解码仍会由 CPU 承担。该情况可以用 V4L2 枚举和每线程占用核实。

启用独立转码时，OneKVM v0.2.9 的原生串流模式需设为 MJPEG。该版本在原生 WebRTC 模式下会让本机 MJPEG 接口返回 HTTP 503。独立服务取得 MJPEG 后，经 N1 编解码器转成 H.264 并提供自己的 WebRTC 播放。监控页的采集目标来自独立服务的预设，实际 USB 采集参数以 V4L2 查询为准。

生产监控和候选驱动分开部署。验证驱动前，先确认运行内核、模块哈希及 `vermagic`，枚举 `MJPG` 和 `YM12`，并核对视频硬件是否被其他进程持有。实机短测结束后恢复原模块，不需要重启 OneKVM。

测试机上 UVC 对应 `/dev/video1`、VDEC 对应 `/dev/video0`、HCODEC 对应 `/dev/video3`。重启或更换 USB 设备后应重新核对节点名和 V4L2 格式。使用 `install-monitor.sh LAN_ADDRESS LAN_CIDR` 可在 3390 端口部署独立监控。转码还需要兼容的驱动，以及对对应视频设备与 DMA Heap 的访问权限。

参考资料：[Linux DMA-BUF](https://docs.kernel.org/driver-api/dma-buf.html) · [V4L2 M2M](https://docs.kernel.org/userspace-api/media/v4l/dev-mem2mem.html) · [RFC 6184](https://www.rfc-editor.org/rfc/rfc6184) · [WebRTC H.264 要求](https://www.rfc-editor.org/rfc/rfc7742)

源码包含 Rust 引擎、Python 控制服务、网页资源、部署文件和测试。引擎按 `engine/LICENSE` 使用 AGPL-3.0-only，附带依赖沿用各自许可证。本仓库的内核驱动继续使用 GPL-2.0。此源码包不包含内核模块、固件或设备凭据。
