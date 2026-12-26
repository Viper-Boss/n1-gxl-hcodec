#!/bin/sh
# No device access. Run from docs/n1-codec/hcodec-idr inside a checkout.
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
git apply --check "$here/hcodec-idr-control.patch"
git apply "$here/hcodec-idr-control.patch"
sha256sum -c "$here/source.sha256"
python3 -B "$here/test_idr.py" venc-h264/venc_v4l2.c
