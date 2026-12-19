# 在 VDEC 提交前只复制选中的 JPEG

[English](UVC-DEFER.md) · [引擎补丁](uvc-defer.patch) · [离线测试源码](uvc-defer-tests.tar.gz) · [逐组结果与帧号](uvc-defer.json) · [共享输入](UVC-SHARED.zh-CN.md)

**仅离线验证，默认关闭。** 适用于 UVC 和 VDEC 之间使用 MMAP 的直采路径。在混合到帧的模拟中，待处理 JPEG 的用户态复制量减少 36.12%。按顺序逐张到达时没有节省。此改动保持解码器选择的帧和送出的码流一致，不能据此推断实机帧率、网络流量或整机 CPU 降幅。

## 为什么延后复制

[第二版直采实测](UVC-DIRECT.zh-CN.md)中，60 Hz 输入的 960 帧有 361 帧在提交前被新画面替换。原 MMAP 路径在校验每帧后立即复制，等待解码时可能反复覆盖同一个 VDEC 输入槽。历史记录没有每张被替换 JPEG 的大小，无法倒推出确切节省量。

```mermaid
flowchart LR
    A["UVC 取出 JPEG"] --> B{"头部和边界有效"}
    B -->|否| C["归还坏帧，保留旧帧"]
    B -->|是| D["暂时持有最新采集槽"]
    D -->|新有效帧到达| E["归还旧槽，跳过复制"]
    D -->|允许提交| F["复制到 VDEC 输入槽 0"]
    F --> G["归还采集槽"]
    G --> H["VDEC 解码"]
    H -->|DMA-BUF| I["HCODEC 编码"]
```

保留采集槽的索引、长度和时间戳，直到内容被替换或复制完成。采集槽归还后不再读取。遇到重复索引、归还失败或解码器拒绝即退出。结束时执行 STREAMOFF、释放映射和 REQBUFS(0)，显式测试路径停止或释放失败会报告错误。该策略把一次复制移到了提交前，可能增加提交等待，需要单独测量。

## 如何选对照组

| 引擎选项 | UVC 槽数 | 复制时机 | 混合到帧时轮询前最少仍排队的槽数 |
|---|---:|---|---:|
| 省略新参数 | 申请 2 | 每张有效帧 | 2 |
| `--uvc-mmap=defer2` | 2 | 提交前 | 1 |
| `--uvc-mmap=copy3` | 3 | 每张有效帧 | 3 |
| `--uvc-mmap=defer3` | 3 | 提交前 | 2 |
| `--uvc-shared` | 60 Hz 用 3 | 共享输入，无此复制 | 2 |

两槽延迟复制没有新增图像缓冲，但采集卡可用槽数减少，真实 USB 调度下可能丢帧。三槽模式额外请求一块 UVC 缓冲，测试为 1 MiB，实机大小取决于驱动。VDEC 输入池和四个解码输出槽保持原样。先按相同槽数比较复制策略，再比较不同槽数。能否安全使用 DMA-BUF 共享输入仍需实机确认。几种模式手动选择，不做自动重试。

## 1080p 合成压力测试

每组输入 72 张独立编号的 4:2:2 JPEG。第一张直接提交。之后模拟解码器每次就绪前到达一张、循环到达 2/1/2/1/2 张，或每次到达三张。末尾排空。这里的 Hz 是时间戳频率，模拟调度没有复现真实 USB 时序。

| 输入场景 | 编码帧数 | 立即复制字节 | 延迟复制字节 | 少复制 |
|---|---:|---:|---:|---:|
| 30 或 60 Hz 逐帧 | 72 | 3,579,561 | 3,579,561 | 0% |
| 60 Hz 混合到帧 | 46 | 3,579,561 | 2,286,614 | 36.12% |
| 60 Hz 每次三张 | 25 | 3,579,561 | 1,243,093 | 65.27% |
| 混合到帧，第 3 张损坏 | 46 | 3,530,039 | 2,286,754 | 35.22% |
| 混合到帧，提前提交 0 ms 且编码前保留最新帧 | 72 | 3,579,561 | 3,579,561 | 0% |

- 每种场景五条路径选择相同帧号，含时间戳的 H.264 输出逐字节相同。30 组正常运行中共归还 2,160 个采集槽次。FFmpeg 独立回解 1,665 帧，Y、U、V 编号及时间戳均匹配。损坏组保留了第 2 帧。模拟器在 MMAP 槽归还时立即覆写内容，并逐字节验证提交给解码器的 JPEG。
- 另外 8 组分别注入槽数不足、启动失败、归还失败、取帧失败、重复索引、四张坏帧、停止失败及释放失败，全部按预期报错。模拟设备使用匿名内存文件，解码和编码由 libyuv 与 x264 完成。未连接 N1，未改 OneKVM 或 3390。
- 新参数仅用于硬件直采、继承的非阻塞 UVC 描述符、1080p30 或 60、`--capture-limit=1..1200`，和共享输入互斥。后续授权测试须独占空闲采集卡，使用外部超时和恢复检查。记录 UVC 序列缺口、替换、CPU、PSS、CMA、浏览器帧率和延迟，重点检查两槽模式是否引起真实采集缺帧。

## 复现

按[上轮队列测试](UVC-LATEST.zh-CN.md)在新目录完成构建和合成样本生成。继续使用同一环境、`N1_CODEC_TARGET_DIR` 和 `service/` 目录。这里先应用[按需分包](RTP-STREAM.zh-CN.md)补丁以匹配测试源码，默认构建不开启该特性。服务与测试沿用 AGPL-3.0-only。

```sh
set -eu
# In service/ after the UVC-LATEST suite, with the same environment
mkdir defer
tar xzf ../uvc-defer-tests.tar.gz -C defer
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for p in rtp-stream.patch uvc-defer.patch; do
    git -c core.autocrlf=false apply --check --whitespace=error-all "../$p"
    git -c core.autocrlf=false apply --whitespace=error-all "../$p"
done
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash defer/guards.sh
bash defer/regress.sh ..
bash defer/run.sh samples
python3 -B defer/verify.py samples
```

输出为 `samples/checked.json`。新日志 `MMAP_TEST` 依次记录槽数、映射总字节、是否延后复制和被替换的有效帧字节数。检查 `MMAP_RELEASE 1` 以及 `INPUT` 中的提交数、归还数和停止结果。
