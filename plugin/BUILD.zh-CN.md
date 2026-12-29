# 构建、身份检查与回滚

[English](BUILD.md) · [操作说明](README.zh-CN.md) · [对照报告](evidence/RESULTS.zh-CN.md)

安装器只支持已锁定的 N1 环境，可从 `ea3fae1`、`plugin-034fd40d155a`、`plugin-01e692e77660`、`plugin-e5af184be033` 或校验通过的 V1.0 升级，也可全新安装。其他主机可以复现源代码、编译和离线测试。其他内核或采集卡需要重新适配与验证。仓库只发布源码、补丁、页面截图和汇总数字。

## V1.0 安装、升级与卸载

> [!IMPORTANT]
> [ARM64 升级包](https://github.com/Viper-Boss/n1-gxl-hcodec/releases/tag/v1.0) 需要下述基础模块和固件。用发布页 SHA256SUMS 校验后解压到空目录。先停止转码和预览，确认原驱动已恢复。请同时下载最新的 ARM64 包和 SHA256SUMS。原 Git 标签保持不变，重建新版安装包时使用发布页链接的对应源码。详见[实机验收](../docs/n1-codec/V1.0.zh-CN.md)。

| 命令 | 作用 |
| --- | --- |
| `upgrade.py check` | 只读取状态，核验安装包和回滚链，不改动系统 |
| `upgrade.py install` | 从已安装版本升级，健康检查失败时退回原版 |
| `upgrade.py install --new --bind … --allow …` | 全新安装，不覆盖任何已有文件 |
| `upgrade.py rollback` | 退回一个版本 |
| `upgrade.py status` | 输出版本、回滚链、设备和模块状态，不含地址和会话 |
| `upgrade.py assist-on` / `assist-off` | 恢复或关闭预设中的 CPU 辅助，两条命令都不会启动取流 |
| `upgrade.py uninstall [--purge]` | 卸载服务。不加 `--purge` 时保留历史版本和本机设置 |

`assist-on`、`assist-off`、`rollback` 和 `uninstall` 在 `/opt/n1-codec-service/current` 中运行。所有命令都以 root 执行，并先停止转码。

**自行打包，使用升级包可直接跳到校验安装**

```sh
# Repository root, clean checkout of the revision to install, engine already built.
# VETTED holds the two verified modules. On the N1 they are in
# /opt/n1-codec-service/current/profile. OUTSIDE is a directory outside the checkout.
rev=$(git rev-parse HEAD)
git diff --quiet HEAD -- plugin &&
python3 -B plugin/package.py --commit "$rev" \
  --hcodec "$VETTED/amvenc_avc.ko" --vdec "$VETTED/meson-vdec.ko" \
  "$OUTSIDE/n1-plugin-$(echo "$rev" | cut -c1-12).tar.gz"
```

```sh
# On the N1 as root, in the directory where the archive was unpacked
sha256sum --quiet -c SHA256SUMS
python3 -IB upgrade.py check
systemd-run --wait --collect --pipe -p RuntimeMaxSec=180 -p TimeoutStopSec=60 \
  -p WorkingDirectory="$PWD" /usr/bin/python3 -IB upgrade.py install
```

包内 `artifacts.json` 按文件角色和 SHA-256 识别经过实测的二进制。未知构建需要单独审核和显式指定 `--accept-unverified`，此选项不能绕过基础模块哈希核验。全新安装和升级都会开放 CPU 辅助，包括旧版已关闭辅助的情况。安装器如发现自定义辅助配置，会停止升级并保留原文件。

**全新安装**　N1 需要匹配的内核、固件和采集卡，并已运行 OneKVM 容器。如果 `/opt/one-kvm/releases` 下没有标准模块，打包时加 `--reference 目录`。请替换示例地址和网段。

```sh
python3 -IB upgrade.py install --new --bind 192.168.1.20 --allow 192.168.1.0/24
```

**可选的守护模块**　先执行下面的命令，再在 N1 上用 [build.sh](profile/build.sh) 编译，打包时加 `--guard "$OUT/guard/venc-h264/amvenc_avc.ko"`。不带它时，CPU 辅助使用已验证的编码模块。

```sh
python3 -IB plugin/profile/apply.py "$OUT" --guard \
  --vdec-source "$OPHUB/drivers/staging/media/meson/vdec"
```

## 安装或升级后检查默认配置

执行 `python3 -IB /opt/n1-codec-service/current/upgrade.py status`，确认 `"files": "verified"` 和 `"cpu_assist_offered": true`。在同一浏览器、同一主机名保留 OneKVM 登录，关闭原预览，刷新 3390。纯 MJPEG 1080p30 输入下，页面应选中硬件解码、采集卡直连、硬解增强和动态 CPU 辅助。此时采集卡仍空闲。点 **启动并播放** 后开始取流，H.264 平均目标为 3 Mbps。用完点 **停止转码**。

## 离线验收

需要 Git、Python 3.11 以上、Node.js 和 ARM64 交叉编译器。完整仓库内的 [历史源码包](../docs/n1-codec/n1-codec-source.tar.gz) 提供两个固定的 Cargo 本地依赖。`prepare.py` 校验归档哈希，只恢复 dtls 和 v4l2r，并拒绝覆盖内容不同的本地依赖。

```sh
# Linux, repository root, clean checkout
python3 -IB plugin/prepare.py
python3 -IB plugin/evidence/verify.py
(
  cd plugin
  python3 -B -m unittest discover -p 'test_*.py'
  node --test test_playback.cjs
  aarch64-linux-gnu-gcc -fsyntax-only test_uvc_abi.c
)
```

在 Windows 的 `plugin` 目录执行 `python -B test_direct_ui.py`，可选参数为 Chrome 路径。使用临时浏览器配置和模拟接口测试 320、390、768、1400 像素宽的页面，覆盖主题、趋势图、输入匹配、断线重连和启停保护。本版结果见[审查说明](../docs/n1-codec/REVIEW.zh-CN.md#离线验证)。测试期间没有连接采集卡。

## 内核模块

原始 VDEC 必须来自 [ophub 6.18 源码 2d02d0ce29a1](https://github.com/ophub/linux-6.18.y/tree/2d02d0ce29a1672d9326f865dd9be8006cd03e91/drivers/staging/media/meson/vdec)。HCODEC 基于仓库 [venc-h264](../venc-h264)。[apply.py](profile/apply.py) 在新目录内应用 HCODEC 补丁、[原 MJPEG 补丁](../docs/n1-codec/n1-gxl-mjpeg-decoder-experimental.patch) 和 PSCALE 补丁。对 33 份原始 VDEC 文件与补丁后的 9 份 HCODEC、35 份 VDEC 文件逐一核验 LF 内容。原目录不变。

```sh
# OPHUB points at the pristine source checkout described above.
# OUT is a non-existent absolute path outside the checkout.
python3 -IB plugin/profile/apply.py "$OUT" \
  --vdec-source "$OPHUB/drivers/staging/media/meson/vdec"
# On the matching ARM64 build host only, as an unprivileged build user
CROSS_COMPILE=/path/to/bin/aarch64-none-linux-gnu- sh plugin/profile/build.sh "$OUT"
```

使用测试机对应的 `/usr/src/linux-headers-6.18.65-ophub`、Arm GNU Toolchain 15.3.Rel2 / GCC 15.3.1，包含 `CONFIG_VIDEO_MESON_VDEC=m` 和 `CONFIG_VIDEOBUF2_VMALLOC=y`。构建脚本只编译、检查 MODPOST、架构、参数和版本。它没有安装、加载、刷机或写启动配置的步骤。模块包含构建路径等可能变化的信息，源码一致不保证模块逐字节一致。不匹配时先独立审核、核对 ABI 并在隔离环境复验，保留所有校验门槛。

增强档使用 `mjpeg_pscale_filter=3`，把亮度滤波器第一对系数改为 `[1,126,1,0]/128`。编码模块的只读参数 `n1_stream_fps` 默认 0，增强档由硬件服务选择 30 或 60，锁定 YM12、1080p、3 Mbps 和 4 秒 GOP。P 帧 CBR 表用统一预算 314 / 157。首帧 QP 下限 38，强制 IDR 目标 40，周期 IDR 通常上限 34，均受控制项范围约束。强制 IDR 后 12 帧平滑过渡。仅在特定停滞的强制 IDR 返回 `-EIO`、满足安全条件且确认关闭后允许以 QP 44 重试一次。任意失败并不会无限重试。固件内容未改。

## 编码引擎

在 Linux x86-64 上准备 Rust、Clang 21、QEMU 用户态、`aarch64-linux-gnu-gcc`、ARM64 静态 libyuv、JPEG、libstdc++ 与 OpenSSL。使用无空格的工作路径。依赖缓存准备好后构建脚本采用 `--locked --offline`。

```sh
# Linux x86-64, LLVM 21, Rust 1.99.1, target aarch64-unknown-linux-gnu
cd plugin
# Only when preparing an empty dependency cache on a connected build host
cargo fetch --locked --manifest-path engine/Cargo.toml
# Example paths. Use actual matching sysroots, static archives and include files.
export N1_WSL_DEPS=/path/to/llvm-bundle
export N1_ARM64_ROOT=/path/to/bookworm-sysroot
export N1_BOOKWORM_OPENSSL_DIR=/path/to/arm64-openssl
export N1_CODEC_TARGET_DIR=/path/to/private-build-cache
N1_CODEC_TEST_WEBRTC=1 sh build-engine.sh
```

在 Ubuntu 24.04 上可改用 [arm64-libs.sh](arm64-libs.sh)，从签名软件源下载 ARM64 静态库：

```sh
# Ubuntu 24.04 x86-64, no LLVM bundle or Bookworm sysroot needed
sudo apt-get install clang libclang-dev libyuv0 gcc-aarch64-linux-gnu g++-aarch64-linux-gnu qemu-user
rustup target add aarch64-unknown-linux-gnu
cd plugin
sh arm64-libs.sh /path/to/new/arm64-libs
N1_ARM64_LIBS=/path/to/new/arm64-libs N1_CODEC_TARGET_DIR=/path/to/private-build-cache sh build-engine.sh
```

[build-engine.sh](build-engine.sh) 给出具体文件布局。`N1_WSL_DEPS/root/usr/lib` 提供 LLVM 与本机测试用的 libyuv。可用 `LIBCLANG_PATH`、`N1_YUV_LIBDIR`、`N1_JPEG_LIBDIR`、`N1_CPP_LIBDIR` 指定库目录。Rust 引擎保留旧接口未使用的提示，静态链接 glibc / OpenSSL 有动态加载和名称解析相关警告。测试环境为本地 IPv4 局域网，无需互联网中继。

从 [01e692e 的 Git 归档](https://github.com/Viper-Boss/n1-gxl-hcodec/tree/01e692e77660f2d8db660da3d619788d09265e63) 在独立缓存重建，58 项 Python 测试、Node 播放测试、37 项本机 Rust 测试和单独启用的 UDP WebRTC 测试通过。QEMU 通过 37 项，网络测试只在本机执行。重建引擎和使用同一对已验证模块生成的升级包与部署版本逐字节相同。该比较复用了原模块，没有声明在不同工具链下可以重现相同内核二进制。

## 历史记录 · e5af184 的打包与启用

在独立工作树检出 [N1 Studio 源码 e5af184](https://github.com/Viper-Boss/n1-gxl-hcodec/tree/e5af184be03355600490f144be39a5f0b92fcb8e)。`VETTED` 指向已审核的模块对，`OUTSIDE` 指向仓库外目录。下列新版哈希来自本地打包。从该提交的 Git 归档独立重建后，两个升级包逐字节相同。[12 月 29 日实机验收](evidence/LIVE-20261229.zh-CN.md)确认部署和静态文件一致。

从 `01e692e` 更新时，安装器核验前版与回滚链。与前版相比，只有三份网页文件、升级脚本、提交标识和清单变化。其余八项运行文件逐字节相同，控制服务版本仍为 `2026.12.27`。请按 `current` 目标和文件哈希识别界面版本。

| 部件 | SHA-256 |
| --- | --- |
| Kernel .config | `be8885f475468b9a0ae9c9ab936adada98374b4ded67a3caa9e4a40082fc8820` |
| Module.symvers | `37241da18b946c93a872b0c1735095621d5fffef6f744f2f8e20e88726440b84` |
| Profile amvenc_avc.ko | `3d0f1a59013c77e8cc91a97624aee5db47cca8d25e8bbca5cb4635e191885997` |
| Profile meson-vdec.ko | `8ebfdfb2999dac78663e61924a8df92177615c897a6d86107910e8c5c7e1009c` |
| n1-codec-engine-arm64 | `47f42c780002ed109d879b42e9a286b9191b0a420557d159a901bdf49779b63b` |
| 01e692e SHA256SUMS | `8cf0de6bcb290efff72556322a598a181f1447571aaa4660eecef953029019b1` |
| Local n1-plugin-01e692e77660.tar.gz | `e8a43a6dadc9ca96b0f4b69502a41abd5c5a8b43c0521caa8d44a240439aac56` |
| Studio SHA256SUMS | `005bfbc17446b4ecd4833da876f4b5530940e0767eb319f12c4afda283e4169a` |
| Local n1-plugin-e5af184be033.tar.gz | `9b4db08522c5ccc31358ad0fbf8992ee6ccac32c3b16b246bcc3d2b9db151895` |

```sh
# Exact code revision, from the repository root after the engine build
rev=e5af184be03355600490f144be39a5f0b92fcb8e
test "$(git rev-parse HEAD)" = "$rev" && git diff --quiet HEAD -- plugin &&
python3 -B plugin/package.py --commit "$rev" \
  --hcodec "$VETTED/amvenc_avc.ko" --vdec "$VETTED/meson-vdec.ko" \
  "$OUTSIDE/n1-plugin-e5af184be033.tar.gz"
```

目标系统保留既有硬件套接字、`zz-direct-uvc.conf`、`/etc/default/n1-codec`、局域网访问限制、原始模块和固件。[hardware.py](hardware.py) 固定校验这些模块、内核构建指纹和固件。`/opt/one-kvm/releases/gxl-dma-preview-6.18.65-20261203` 是既有普通档模块目录，升级只读该目录。已有配置与本机不一致时检查会失败。禁止用不可信归档执行 root 操作，包内的校验和只能检查完整性。

```sh
# From an authenticated local package, in an operator-owned directory as root
set -eu
pkg=n1-plugin-e5af184be033.tar.gz
echo '9b4db08522c5ccc31358ad0fbf8992ee6ccac32c3b16b246bcc3d2b9db151895  n1-plugin-e5af184be033.tar.gz' | sha256sum -c -
d=$(mktemp -d /tmp/n1-plugin-check.XXXXXXXX)
tar --no-same-owner -xzf "$pkg" -C "$d"
cd "$d"
sha256sum --quiet -c SHA256SUMS
python3 -IB upgrade.py check
```

确认 UVC 空闲、1080p30 MJPEG，OneKVM 健康，原驱动已加载，服务未取流。检查只读取状态。使用上一个步骤的目录与同一维护窗口，明确需要部署时再运行下列命令。升级程序拒绝重复安装当前版本。

```sh
# In the checked directory, during an idle maintenance window
systemd-run --wait --collect --pipe -p RuntimeMaxSec=180 -p TimeoutStopSec=60 \
  -p WorkingDirectory="$PWD" /usr/bin/python3 -IB upgrade.py install
systemctl is-active n1-codec.service n1-codec-hardware.socket
systemctl is-enabled n1-codec.service
readlink -f /opt/n1-codec-service/current
```

[upgrade.py](upgrade.py) 按固定路径准备新目录并复核内容，在硬件锁内再查空闲，原子切换 `current`，只重启控制服务。首次升级以 [systemd 限制](systemd/zzz-verified-profiles.conf) 给编码子进程最高 nice −5 的普通调度额度。保留动态用户、私有设备、模块保护和局域网限制。更新时会复用相同引擎和两份模块的硬链接。此前从 034fd40 更新至 01e692e 的实测增量为 204 KiB。安装后检查静态资源、未授权请求、原驱动、UVC、OneKVM 身份和服务权限。检查失败时尝试切回旧版并复核。未做断电恢复保证。

## 回滚

先停止转码，确认原驱动归还、采集卡空闲且仍在 1080p30。以 root 在 N1 上执行下列步骤。每次仅退一版，先看 `previous` 的目标。安装器最多校验含候选在内的 16 个版本。回滚到支持辅助的版本时沿用当前开关状态，回滚到不支持的旧版时移除安装器管理的辅助配置。安装器故障注入与回滚在临时目录测试，线上没有为了演练额外重启。

```sh
cd /opt/n1-codec-service/current
readlink -f previous
sha256sum --quiet -c SHA256SUMS
python3 -IB upgrade.py rollback
readlink -f /opt/n1-codec-service/current
systemctl is-active n1-codec.service n1-codec-hardware.socket
```

若原驱动恢复未确认、模块忙、日志有内核告警或设备消失，停止进一步切换。保留现有文件，查 `journalctl -u n1-codec.service` 及 `n1-codec-hardware@*.service` 日志和设备占用。不要强制卸载模块、删除回滚目录或把控制台暴露在公网。
