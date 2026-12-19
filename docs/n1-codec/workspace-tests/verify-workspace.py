#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile and execute selected driver code against offline DMA stubs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FILES = "compat.c compat.h encoder.c encoder.h hcodec_regs.h Makefile venc_v4l2.c".split()


def inputs(root):
    return {name: (root / name).read_text(encoding="utf-8") for name in FILES}


def hashes(sources):
    return {k: hashlib.sha256(v.encode()).hexdigest() for k, v in sources.items()}


def between(data, start, end):
    pos = data.index(start)
    return data[pos:data.index(end, pos) + len(end)]


def render(sources):
    c, h, compat, v = (sources[n] for n in ("encoder.c", "encoder.h", "compat.c", "venc_v4l2.c"))
    def function(start):
        return between(c, start, "\n}")
    defines = []
    for source, names in [(v, "MIN_W MIN_H MAX_W MAX_H"),
                          (c, "MIN_SIZE DUMP_INFO_BYTES_PER_MB CBR_TABLE_SIZE PLANAR_CMA_SIZE "
                              "PLANAR_DUMP_START PLANAR_DUMP_SIZE PLANAR_CBR_START PLANAR_CBR_SIZE")]:
        for name in names.split():
            defines.append(re.search(rf"^#define\s+{name}\s+.*$", source, re.M)[0])
    free_end = compat.index("\n}", compat.index("int codec_mm_free_for_dma(")) + 2
    types = "\n".join(defines + [
        h[h.index("struct Buff_s {"):h.index("struct encode_picinfo_s {")],
        between(h, "struct encode_picinfo_s {", "\n};"),
        between(c, "static struct BuffInfo_s amvenc_buffspec[]", "\n};"),
        between(c, "static bool compact_v4l2_cma", ";"),
        compat[compat.index("static struct { unsigned long phys;"):free_end]
    ])
    release = between(c, "if (encode_work_queue->mem.buf_start) {", "\n\t\t}\n#endif").split("#endif")[0]
    driver = "\n".join(function(name) for name in (
        "static int is_oversize(", "static void avc_buffspec_init(", "static u32 checkCMA(",
        "static struct encode_wq_s *avc_instance_open(", "static s32 avc_instance_config(",
        "struct encode_wq_s *avc_k_open(", "void avc_k_close(", "static s32 avc_k_run("))
    for source, text in [
        (v, "avc_k_open(ctx->width, ctx->height, ctx->fmt->planes == 3)"),
        (v, "V4L2_PIX_FMT_YUV420M, 3, FMT_YUV420"),
        (c, "avc_instance_open(false)"),
        (c, "module_param(compact_v4l2_cma, bool, 0444)"),
        (c, "WRITE_HREG(INFO_DUMP_START_ADDR, wq->mem.dump_info_ddr_start_addr)"),
        (c, "WRITE_HREG(H264_ENC_CBR_TABLE_ADDR, wq->mem.cbr_info_ddr_start_addr)"),
        (c, "WRITE_HREG(H264_ENC_CBR_MB_SIZE_ADDR, wq->mem.cbr_info_ddr_start_addr + CBR_TABLE_SIZE)")]:
        if text not in " ".join(source.split()):
            raise ValueError("driver contract changed: " + text)
    template = (HERE / "workspace-test.c").read_text(encoding="utf-8")
    return template.replace("// @types", types).replace("// @driver", driver).replace("// @release", release)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path, help="patched venc-h264 directory")
    parser.add_argument("--arm64", action="store_true", help="static cross-build and run under qemu-aarch64")
    parser.add_argument("--sanitize", action="store_true", help="native ASan and UBSan")
    args = parser.parse_args()
    if args.arm64 and args.sanitize:
        parser.error("use --sanitize on the host only")
    sources = inputs(args.driver)
    cc = "aarch64-linux-gnu-gcc" if args.arm64 else "gcc"
    flags = ["-std=gnu11", "-O2", "-Wall", "-Werror", "-Wno-sign-compare"]
    if args.arm64:
        flags += ["-static"]
    if args.sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-fno-omit-frame-pointer"]
    with tempfile.TemporaryDirectory() as td:
        test = Path(td) / "test.c"
        out = Path(td) / "test"
        test.write_text(render(sources), encoding="utf-8")
        subprocess.run([cc, *flags, str(test), "-o", str(out)], check=True)
        command = ["qemu-aarch64", str(out)] if args.arm64 else [str(out)]
        result = json.loads(subprocess.check_output(command, timeout=90))
    print(json.dumps(dict(scope="offline-mocked-dma", compiler=subprocess.check_output(
        [cc, "--version"], text=True).splitlines()[0], flags=flags, counts=result,
        sha256_lf=hashes(sources)), indent=2))


if __name__ == "__main__":
    main()
