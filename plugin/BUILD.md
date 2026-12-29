# Build, identity checks and rollback

[中文](BUILD.zh-CN.md) · [Guide](README.md) · [Results](evidence/RESULTS.md)

The installer supports the pinned N1 host only, from the known releases `ea3fae1`, `plugin-034fd40d155a`, `plugin-01e692e77660`, `plugin-e5af184be033` and verified V1.0 installations, or as a first installation. Other hosts can reconstruct sources and run offline tests. Other kernels or capture cards require separate validation. The public update includes code, patches, UI screenshots and aggregate measurements.

## V1.0 installation, upgrade and removal

> [!IMPORTANT]
> The [ARM64 upgrade](https://github.com/Viper-Boss/n1-gxl-hcodec/releases/tag/v1.0) needs the reference modules and firmware below. Check the outer SHA256SUMS before extracting into an empty directory. Stop streams and previews and verify stock drivers. Download the ARM64 asset and SHA256SUMS together. The original Git tag remains unchanged. Use the package source linked on the release page for the updated installer. See [device acceptance](../docs/n1-codec/V1.0.md).

| Command | Effect |
| --- | --- |
| `upgrade.py check` | Reads state and verifies the bundle and the rollback chain. Changes nothing |
| `upgrade.py install` | Upgrades from the installed release and returns to it if the health check fails |
| `upgrade.py install --new --bind … --allow …` | First installation. Existing files are never replaced |
| `upgrade.py rollback` | Returns one release |
| `upgrade.py status` | Prints release, chain, devices and module state without addresses or sessions |
| `upgrade.py assist-on` / `assist-off` | Restores or withdraws CPU assist for the preset. Neither command starts a stream |
| `upgrade.py uninstall [--purge]` | Removes the service. Releases and local settings stay unless `--purge` is given |

`assist-on`, `assist-off`, `rollback` and `uninstall` run from `/opt/n1-codec-service/current`. Run every command as root while transcoding is stopped.

**Build a package, or skip to verification if using the release archive**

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

The catalog tracks tested binaries by role and SHA-256. Rebuilds may have different digests. Unknown builds require separate review and explicit `--accept-unverified`. This does not override the standard module pins. Both installation paths enable CPU assist, including upgrades from a release where it was off. A custom assist override blocks the upgrade.

**First installation.** The N1 needs the pinned kernel, firmware and USB card, and a running OneKVM container. If it lacks the standard modules under `/opt/one-kvm/releases`, add `--reference DIR` when packaging. Replace the example address and subnet.

```sh
python3 -IB upgrade.py install --new --bind 192.168.1.20 --allow 192.168.1.0/24
```

**Optional guard module.** Build it on the N1 with [build.sh](profile/build.sh) after the command below, then pass `--guard "$OUT/guard/venc-h264/amvenc_avc.ko"` to package.py. Without it CPU assist uses the verified encoder.

```sh
python3 -IB plugin/profile/apply.py "$OUT" --guard \
  --vdec-source "$OPHUB/drivers/staging/media/meson/vdec"
```

## Check the preset after either installation path

Run `python3 -IB /opt/n1-codec-service/current/upgrade.py status` and check for `"files": "verified"` and `"cpu_assist_offered": true`. Keep OneKVM signed in on the same host, close its preview and reload port 3390. With pure 1080p30 MJPEG, hardware decoding, direct capture, enhancement and dynamic CPU assist should be selected. The card stays idle until you click **启动并播放**. The video payload target is 3 Mbps on average. Stop with **停止转码**.

## Offline checks

Use Git, Python 3.11 or newer, Node.js and an ARM64 cross compiler. The full checkout includes the [original source archive](../docs/n1-codec/n1-codec-source.tar.gz) for two local Cargo inputs. The preparation script checks the archive digest, restores only dtls and v4l2r, and refuses to overwrite differing local contents.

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

On Windows run `python -B test_direct_ui.py` from `plugin` with an optional Chrome executable argument. A disposable browser profile and mock API cover 320, 390, 768 and 1400 pixel widths, themes, trend inspection, input changes, reconnects and start/stop safeguards. Results for this release are in the [review](../docs/n1-codec/REVIEW.md#offline-verification). No capture card was accessed.

## Kernel pair

Use pristine VDEC from [ophub Linux 6.18 revision 2d02d0ce29a1](https://github.com/ophub/linux-6.18.y/tree/2d02d0ce29a1672d9326f865dd9be8006cd03e91/drivers/staging/media/meson/vdec) and [venc-h264](../venc-h264) from this repository. [apply.py](profile/apply.py) uses a new directory and applies the HCODEC patch, [base MJPEG patch](../docs/n1-codec/n1-gxl-mjpeg-decoder-experimental.patch) and PSCALE change. It verifies normalized LF content for 33 VDEC inputs and 9 HCODEC plus 35 VDEC outputs without changing either source tree.

```sh
# OPHUB points at the pristine source checkout described above.
# OUT is a non-existent absolute path outside the checkout.
python3 -IB plugin/profile/apply.py "$OUT" \
  --vdec-source "$OPHUB/drivers/staging/media/meson/vdec"
# On the matching ARM64 build host only, as an unprivileged build user
CROSS_COMPILE=/path/to/bin/aarch64-none-linux-gnu- sh plugin/profile/build.sh "$OUT"
```

Use the matching `/usr/src/linux-headers-6.18.65-ophub`, Arm GNU Toolchain 15.3.Rel2 / GCC 15.3.1, `CONFIG_VIDEO_MESON_VDEC=m` and `CONFIG_VIDEOBUF2_VMALLOC=y`. The build script compiles and checks MODPOST, architecture, parameters and vermagic. It performs no module installation, loading, flashing or boot changes. Module binaries can embed build paths and toolchain details. Treat any changed digest as a separate build requiring ABI review and isolated hardware validation. Preserve the checks.

Enhanced sessions use `mjpeg_pscale_filter=3`, changing the initial luma filter pair to `[1,126,1,0]/128`. The read-only encoder parameter `n1_stream_fps` defaults to zero. The broker selects 30 or 60 with YM12, 1080p, 3 Mbps and a four-second GOP. P-frame CBR table budgets are uniform at 314 / 157. Startup uses a QP floor of 38, forced IDR targets 40 and periodic IDR normally caps at 34 within the allowed controls. Twelve P frames after a forced IDR use a smooth transition. A specific stalled forced IDR with `-EIO` may be retried once at QP 44 after the guard checks and confirmed shutdown. There is no general retry loop. Firmware was unchanged.

## Engine

Prepare Rust, Clang 21, QEMU user mode, `aarch64-linux-gnu-gcc`, static ARM64 libyuv, JPEG, libstdc++ and OpenSSL on Linux x86-64. Use paths without spaces. Builds run with `--locked --offline` after the dependency cache has been prepared.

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

On Ubuntu 24.04, [arm64-libs.sh](arm64-libs.sh) downloads the static ARM64 libraries from the signed archive instead:

```sh
# Ubuntu 24.04 x86-64, no LLVM bundle or Bookworm sysroot needed
sudo apt-get install clang libclang-dev libyuv0 gcc-aarch64-linux-gnu g++-aarch64-linux-gnu qemu-user
rustup target add aarch64-unknown-linux-gnu
cd plugin
sh arm64-libs.sh /path/to/new/arm64-libs
N1_ARM64_LIBS=/path/to/new/arm64-libs N1_CODEC_TARGET_DIR=/path/to/private-build-cache sh build-engine.sh
```

[build-engine.sh](build-engine.sh) shows the expected layout. `N1_WSL_DEPS/root/usr/lib` supplies LLVM and the host libyuv. Use `LIBCLANG_PATH`, `N1_YUV_LIBDIR`, `N1_JPEG_LIBDIR` and `N1_CPP_LIBDIR` for library overrides. The Rust build warns about unused legacy decoder interfaces. Static glibc / OpenSSL linkage warns about dynamic loading and name resolution. The measured environment used LAN IPv4 without an internet relay.

An independent cache and [01e692e Git archive](https://github.com/Viper-Boss/n1-gxl-hcodec/tree/01e692e77660f2d8db660da3d619788d09265e63) passed 58 Python tests, Node playback tests, 37 native Rust tests plus a separately enabled UDP WebRTC test. QEMU passed 37 tests. The network test ran natively. The rebuilt engine and the upgrade archive assembled with the same two verified modules were byte-identical to the deployment artifacts. This comparison reused the vetted modules and does not establish binary reproducibility across kernel build environments.

## Historical packaging and activation of e5af184

Use an isolated checkout of [N1 Studio e5af184](https://github.com/Viper-Boss/n1-gxl-hcodec/tree/e5af184be03355600490f144be39a5f0b92fcb8e). Set `VETTED` to the reviewed module pair and `OUTSIDE` to a directory outside the repository. [December 29 device acceptance](evidence/LIVE-20261229.md) confirmed deployment and matching assets. An independent package build from the Git archive of this revision produced a byte-identical archive.

When upgrading from `01e692e`, the installer verifies the predecessor and rollback chain. Only the three web assets, updater, commit marker and manifest changed. The eight other runtime files are byte-identical. The service still reports `2026.12.27`. Check the `current` target and asset hashes to identify the UI build.

| Component | SHA-256 |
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

The host retains its existing broker socket, `zz-direct-uvc.conf`, `/etc/default/n1-codec`, LAN restrictions, reference modules and firmware. [hardware.py](hardware.py) verifies the module and firmware hashes and kernel build fingerprints. The existing standard profile directory `/opt/one-kvm/releases/gxl-dma-preview-6.18.65-20261203` is read-only to this upgrade. Unexpected configurations fail preflight. Only use a package of authenticated origin as root. An internal hash list checks integrity only.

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

Preflight reads the idle UVC state, 1080p30 MJPEG, OneKVM health, stock modules and controller state. Proceed only for a planned update in the same directory and idle maintenance window. The installer rejects activation over the same active revision.

```sh
# In the checked directory, during an idle maintenance window
systemd-run --wait --collect --pipe -p RuntimeMaxSec=180 -p TimeoutStopSec=60 \
  -p WorkingDirectory="$PWD" /usr/bin/python3 -IB upgrade.py install
systemctl is-active n1-codec.service n1-codec-hardware.socket
systemctl is-enabled n1-codec.service
readlink -f /opt/n1-codec-service/current
```

[upgrade.py](upgrade.py) stages and verifies a fixed-layout release. It rechecks idle under the hardware lock, atomically changes `current` and restarts the controller alone. The first update sets a [systemd ceiling](systemd/zzz-verified-profiles.conf) for nice −5 on the ordinary scheduler. Dynamic user, private devices, module protections and LAN restrictions remain. The updater reuses the matching engine and two modules through hard links. The previous update from 034fd40 to 01e692e used an additional 204 KiB. The updater checks assets, unauthorized requests, stock driver, UVC, OneKVM identity and service protections. Failed activation triggers an attempted return and verification. This is not a power-loss guarantee.

## Rollback

Stop transcoding first. Confirm stock driver restoration and an idle 1080p30 camera. Review the target of `previous` before rolling back one level as root. The installer verifies up to 16 releases including the candidate. Rollback keeps the assist setting on compatible releases and removes the managed override for older ones. Failure injection and rollback used temporary directories. The deployed service was spared an extra restart for a rehearsal.

```sh
cd /opt/n1-codec-service/current
readlink -f previous
sha256sum --quiet -c SHA256SUMS
python3 -IB upgrade.py rollback
readlink -f /opt/n1-codec-service/current
systemctl is-active n1-codec.service n1-codec-hardware.socket
```

If driver restoration is unconfirmed, modules are busy, kernel warnings appear or devices disappear, stop switching. Preserve the releases and check `journalctl -u n1-codec.service`, the relevant `n1-codec-hardware@*.service` logs and device ownership. Do not force module removal, delete rollback directories or expose the console to the public internet.
