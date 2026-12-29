#!/bin/sh
# Build only. Run on the matching arm64 host, in a new source directory owned by a non-root user.
set -eu
export LC_ALL=C
test "$#" -eq 1 || { echo "usage: CROSS_COMPILE=/path/to/aarch64-none-linux-gnu- sh build.sh /path/to/paired-tree" >&2; exit 2; }
test "$(id -u)" != 0 || { echo "use a non-root build user" >&2; exit 1; }
test "$(uname -rm)" = "6.18.65-ophub aarch64"
tools=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd -- "$1"
headers=/usr/src/linux-headers-6.18.65-ophub
echo "be8885f475468b9a0ae9c9ab936adada98374b4ded67a3caa9e4a40082fc8820  $headers/.config
37241da18b946c93a872b0c1735095621d5fffef6f744f2f8e20e88726440b84  $headers/Module.symvers" | sha256sum -c -
grep -x 'CONFIG_VIDEOBUF2_VMALLOC=y' "$headers/.config"
grep -x 'CONFIG_VIDEO_MESON_VDEC=m' "$headers/.config"
sha256sum -c "$tools/source.sha256" "$tools/vdec-patched.sha256"
"${CROSS_COMPILE:-}gcc" --version | grep -F '15.3.Rel2 (Build arm-15.181)) 15.3.1'
subs="venc-h264 vdec"
mods="venc-h264/amvenc_avc.ko vdec/meson-vdec.ko"
if test -d guard; then
    # Optional candidate from apply.py --guard. Never replaces the verified encoder.
    (cd guard && sha256sum -c "$tools/source-guard.sha256")
    subs="$subs guard/venc-h264"
    mods="$mods guard/venc-h264/amvenc_avc.ko"
fi
for sub in $subs; do
    test ! -e "$sub/Module.symvers"
    log="$(echo "$sub" | tr / -).build.log"
    if ! make --no-print-directory -j2 -C "$headers" M="$PWD/$sub" "CROSS_COMPILE=${CROSS_COMPILE:-}" modules >"$log" 2>&1; then
        tail -60 "$log" >&2
        exit 1
    fi
    grep MODPOST "$log"
    if grep -Ei 'warning:|error:' "$log"; then exit 1; fi
done
modinfo -F parm venc-h264/amvenc_avc.ko | grep '^n1_stream_fps:'
modinfo -F parm vdec/meson-vdec.ko | grep '^mjpeg_pscale_filter:'
if test -d guard; then
    modinfo -F parm guard/venc-h264/amvenc_avc.ko | grep '^n1_risk_flags:'
fi
for mod in $mods; do
    readelf -h "$mod" | grep 'Machine:.*AArch64'
    modinfo -F vermagic "$mod" | grep '^6\.18\.65-ophub '
    sha256sum "$mod"
done
