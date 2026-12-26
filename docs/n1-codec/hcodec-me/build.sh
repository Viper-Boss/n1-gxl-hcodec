#!/bin/sh
set -eu
test "$(uname -rm)" = "6.18.65-ophub aarch64"
headers=/usr/src/linux-headers-6.18.65-ophub
test ! -e /sys/module/amvenc_avc
echo "be8885f475468b9a0ae9c9ab936adada98374b4ded67a3caa9e4a40082fc8820  $headers/.config
37241da18b946c93a872b0c1735095621d5fffef6f744f2f8e20e88726440b84  $headers/Module.symvers" | sha256sum -c -
sha256sum -c source.sha256
(cd toolchain && sha256sum --status -c compiler.sha256)
prefix=$PWD/toolchain/bin/aarch64-none-linux-gnu-
"${prefix}gcc" --version | grep -F '15.3.Rel2 (Build arm-15.181)) 15.3.1'
mkdir tmp
export TMPDIR=$PWD/tmp
if ! make --no-print-directory -j2 -C "$headers" M="$PWD/venc-h264" "CROSS_COMPILE=$prefix" modules >build.log 2>&1; then
    tail -60 build.log
    exit 1
fi
module=venc-h264/amvenc_avc.ko
modinfo -F vermagic "$module"
modinfo -F parm "$module" | grep -E '^(p1_me|p1_mb|p1_skip|p1_writes|forced_idr_cap|periodic_idr_cap|protect_start):'
readelf -h "$module" | grep 'Machine:.*AArch64'
grep MODPOST build.log
grep -Ei 'warning:|error:|BTF' build.log | head
sha256sum "$module"
test ! -e /sys/module/amvenc_avc
