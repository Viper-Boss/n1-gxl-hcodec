#!/bin/sh
# No device access. Run from docs/n1-codec/hcodec-forced inside a checkout.
set -eu
here=$(pwd)
work=$(mktemp -d)
trap 'rm -f "$work"/venc-h264/* "$work"/planar.patch; rmdir "$work/venc-h264" "$work"' EXIT
mkdir "$work/venc-h264"
for f in compat.c compat.h encoder.c encoder.h hcodec_regs.h Makefile venc_v4l2.c; do
    tr -d '\r' < "../../../venc-h264/$f" > "$work/venc-h264/$f"
done
tr -d '\r' < ../n1-gxl-h264-planar-input-experimental.patch > "$work/planar.patch"
cd "$work"
git apply --check planar.patch
git apply planar.patch
git apply --check "$here/../hcodec-idr/hcodec-idr-control.patch"
git apply "$here/../hcodec-idr/hcodec-idr-control.patch"
git apply --check "$here/forced-idr.patch"
git apply "$here/forced-idr.patch"
grep "  venc-h264/" "$here/source.sha256" | sha256sum -c -
python3 -B "$here/test_idr.py" venc-h264/venc_v4l2.c
