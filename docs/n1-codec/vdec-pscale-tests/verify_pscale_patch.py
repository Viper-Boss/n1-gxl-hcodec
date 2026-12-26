#!/usr/bin/env python3
"""Offline verifier for docs/n1-codec/vdec-pscale-sharp-luma.patch.

Reconstructs drivers/staging/media/meson/vdec/codec_mjpeg.c directly from
docs/n1-codec/n1-gxl-mjpeg-decoder-experimental.patch, applies the candidate
patch in a temporary directory, checks disjointness against
docs/n1-codec/vdec-recycle-wake.patch, and compiles/runs a C11 stub harness
with -Wall -Wextra -Werror against the extracted driver code.
"""

from __future__ import annotations

import json
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CODEC_REL = "drivers/staging/media/meson/vdec/codec_mjpeg.c"


def find_docs_dir() -> Path:
    here = Path(__file__).resolve()
    docs_dir = here.parent.parent
    required = [
        docs_dir / "n1-gxl-mjpeg-decoder-experimental.patch",
        docs_dir / "vdec-pscale-sharp-luma.patch",
        docs_dir / "vdec-recycle-wake.patch",
    ]
    for path in required:
        if not path.is_file():
            raise FileNotFoundError(f"Missing required patch: {path}")
    return docs_dir


def extract_new_file_from_patch(patch_path: Path, rel_path: str) -> str:
    text = patch_path.read_text(encoding="utf-8")
    header = f"diff --git a/{rel_path} b/{rel_path}\n"
    start = text.find(header)
    if start < 0:
        raise ValueError(f"Could not find {rel_path} in {patch_path}")
    lines = text[start:].splitlines(keepends=True)
    in_hunk = False
    out: list[str] = []
    for line in lines[1:]:
        if line.startswith("diff --git "):
            break
        if line.startswith("@@ "):
            in_hunk = True
            continue
        if not in_hunk:
            continue
        if line.startswith("+"):
            out.append(line[1:])
        elif line.startswith("\\ No newline"):
            continue
        elif line.startswith(" ") or line.startswith("-"):
            raise ValueError(f"Unexpected non-add line in new file hunk: {line!r}")
    if not out:
        raise ValueError(f"No content extracted for {rel_path}")
    return "".join(out)


def touched_paths(patch_path: Path) -> set[str]:
    paths: set[str] = set()
    for line in patch_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("+++ b/"):
            paths.add(line[6:].strip())
        elif line.startswith("--- a/"):
            paths.add(line[6:].strip())
    return paths


def extract_slice(src: str, start_marker: str, end_marker: str, include_end: bool = True) -> str:
    s = src.find(start_marker)
    if s < 0:
        raise ValueError(f"Start marker not found: {start_marker!r}")
    e = src.find(end_marker, s)
    if e < 0:
        raise ValueError(f"End marker not found: {end_marker!r}")
    if include_end:
        e += len(end_marker)
    return src[s:e]


def find_c_compiler() -> str:
    for candidate in ("cc", "clang", "gcc"):
        found = shutil.which(candidate)
        if found:
            return found
    raise RuntimeError("No C compiler (cc, clang, gcc) found in PATH")


def run_cmd(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        args,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(args)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def build_harness_source(patched_src: str, base_codec: str) -> str:
    param_block = extract_slice(
        patched_src,
        "#define MJPEG_PSCALE_FILTER_STOCK",
        'MODULE_PARM_DESC(mjpeg_pscale_filter,',
        include_end=False,
    )
    # Trim trailing partial line cleanly if present
    param_block = param_block.rstrip() + "\n"

    # Extract filt_coef[] through end of codec_mjpeg_start()
    logic_block = extract_slice(
        patched_src,
        "/* Four-point triangle filter used by the MJPEG firmware. */",
        "static int codec_mjpeg_stop(",
        include_end=False,
    )

    reference = extract_slice(
        base_codec, "/* Four-point triangle filter used by the MJPEG firmware. */",
        "static int codec_mjpeg_stop(", include_end=False,
    ).replace("filt_coef", "stock_coef").replace("codec_mjpeg_", "stock_")

    return f"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;

#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define BIT(n) (1U << (n))
#include <stdlib.h>
struct kernel_param {{ void *arg; }};
struct kernel_param_ops {{
    int (*set)(const char *, const struct kernel_param *);
    int (*get)(char *, const struct kernel_param *);
}};
#define param_get_uint NULL
#define module_param_cb(name, ops, value, perm) \\
    static const struct kernel_param kp = {{ .arg = value }}
/* Stub the numeric conversion only. The range check is the actual driver. */
static int kstrtouint(const char *val, unsigned int base, unsigned int *result)
{{
    char *end;
    errno = 0;
    unsigned long n = strtoul(val, &end, base);
    if (val[0] == '-' || end == val || *end) return -EINVAL;
    if (errno || n > UINT_MAX) return -ERANGE;
    *result = (unsigned int)n;
    return 0;
}}

#define PSCALE_CTRL         0x3f00U
#define PSCALE_BMEM_ADDR    0x3f04U
#define PSCALE_BMEM_DAT     0x3f08U
#define PSCALE_RST          0x3f0cU
#define DOS_SW_RESET0       0x3f10U
#define AV_SCRATCH_0        0x3f14U
#define AV_SCRATCH_1        0x3f18U
#define AV_SCRATCH_4        0x3f1cU
#define MCPU_INTR_MSK       0x3f20U
#define MJPEG_DECODE_PARAM  0x3f24U
#define MJPEG_TO_AMRISC     0x3f28U
#define MJPEG_FROM_AMRISC   0x3f2cU
#define VDEC_ASSIST_AMR1_INT8 0x3f30U

struct amvdec_core {{
    int dummy;
}};

struct amvdec_session {{
    struct amvdec_core *core;
    void *m2m_ctx;
    u32 height;
    bool keyframe_found;
}};

struct reg_write {{
    u32 reg;
    u32 val;
}};

static struct reg_write g_writes[512];
static size_t g_write_count;

static void amvdec_write_dos(struct amvdec_core *core, u32 reg, u32 val)
{{
    (void)core;
    assert(g_write_count < ARRAY_SIZE(g_writes));
    g_writes[g_write_count].reg = reg;
    g_writes[g_write_count].val = val;
    g_write_count++;
}}

static unsigned ready = 4;
static int v4l2_m2m_num_dst_bufs_ready(void *ctx)
{{
    (void)ctx;
    return ready;
}}

static int amvdec_set_canvases(struct amvdec_session *sess, u32 *regs, u32 *num)
{{
    (void)sess;
    (void)regs;
    (void)num;
    return 0;
}}

/* --- Extracted from patched codec_mjpeg.c --- */
{reference}
{param_block}
{logic_block}
/* --- End extracted code --- */

static unsigned int tap_sum(u32 coef)
{{
    return ((coef >> 24) & 0xffU) +
           ((coef >> 16) & 0xffU) +
           ((coef >> 8) & 0xffU) +
           (coef & 0xffU);
}}

static bool all_taps_signed8_safe(u32 coef)
{{
    return ((coef >> 24) & 0xffU) <= 0x7fU &&
           ((coef >> 16) & 0xffU) <= 0x7fU &&
           ((coef >> 8) & 0xffU) <= 0x7fU &&
           (coef & 0xffU) <= 0x7fU;
}}

static void reset_log(void)
{{
    memset(g_writes, 0, sizeof(g_writes));
    g_write_count = 0;
}}

static void verify_scaler_writes(unsigned int mode, size_t *out_coef_count)
{{
    struct amvdec_core core = {{ 0 }};
    struct amvdec_session sess = {{ .core = &core, .height = 1080, .keyframe_found = false }};
    u32 captured[64];
    size_t n_coef = 0;
    size_t i;
    size_t pscale_ctrl_idx = SIZE_MAX;

    reset_log();
    assert(stock_start(&sess) == 0);
    size_t stock_count = g_write_count;
    struct reg_write stock[ARRAY_SIZE(g_writes)];
    memcpy(stock, g_writes, sizeof(stock));
    reset_log();
    sess.keyframe_found = false;
    char arg[] = {{ (char)('0' + mode), 0 }};
    assert(mjpeg_pscale_ops.set(arg, &kp) == 0);
    assert(amvdec_mjpeg_pscale_filter == mode);
    assert(codec_mjpeg_start(&sess) == 0);
    assert(sess.keyframe_found == true);

    for (i = 0; i < g_write_count; i++) {{
        if (g_writes[i].reg == PSCALE_CTRL) {{
            pscale_ctrl_idx = i;
            assert(g_writes[i].val == 0xc000U);
            break;
        }}
    }}
    assert(pscale_ctrl_idx != SIZE_MAX);
    assert(g_writes[pscale_ctrl_idx + 1].reg == PSCALE_BMEM_ADDR);
    assert(g_writes[pscale_ctrl_idx + 1].val == 0U);

    size_t pos = pscale_ctrl_idx + 2;
    for (i = 0; i < ARRAY_SIZE(filt_coef); i++) {{
        assert(g_writes[pos].reg == PSCALE_BMEM_DAT);
        assert(g_writes[pos].val == 0U);
        assert(g_writes[pos + 1].reg == PSCALE_BMEM_DAT);
        captured[n_coef++] = g_writes[pos + 1].val;
        pos += 2;
    }}
    assert(n_coef == 33);
    assert(g_write_count == stock_count);
    size_t changed = 0;
    for (i = 0; i < stock_count; ++i) {{
        assert(g_writes[i].reg == stock[i].reg);
        if (g_writes[i].val == stock[i].val) continue;
        size_t first = pscale_ctrl_idx + 3;
        assert(i >= first && i < pos && (i - first) % 2 == 0);
        assert(mode == 2 || i == first || i == first + 2);
        changed++;
    }}
    assert(changed == (mode == 0 ? 0 : mode == 2 ? 33 : 2));

    /* Verify init_addresses {{74, 82, 78, 86}} */
    static const u8 init_addrs[4] = {{ 74, 82, 78, 86 }};
    for (i = 0; i < 4; i++) {{
        assert(g_writes[pos].reg == PSCALE_BMEM_ADDR && g_writes[pos].val == init_addrs[i]);
        assert(g_writes[pos + 1].reg == PSCALE_BMEM_DAT && g_writes[pos + 1].val == 8U);
        assert(g_writes[pos + 2].reg == PSCALE_BMEM_DAT && g_writes[pos + 2].val == 0x60000000U);
        pos += 3;
    }}

    /* Verify phase_addresses {{73, 81, 77, 85}} keep 0x10000 */
    static const u8 phase_addrs[4] = {{ 73, 81, 77, 85 }};
    for (i = 0; i < 4; i++) {{
        assert(g_writes[pos].reg == PSCALE_BMEM_ADDR && g_writes[pos].val == phase_addrs[i]);
        assert(g_writes[pos + 1].reg == PSCALE_BMEM_DAT && g_writes[pos + 1].val == 0x10000U);
        pos += 2;
    }}

    /* Verify reset sequence unchanged */
    assert(g_writes[pos].reg == DOS_SW_RESET0 && g_writes[pos].val == BIT(10));
    assert(g_writes[pos + 1].reg == DOS_SW_RESET0 && g_writes[pos + 1].val == 0U);
    assert(g_writes[pos + 2].reg == PSCALE_RST && g_writes[pos + 2].val == 7U);
    assert(g_writes[pos + 3].reg == PSCALE_RST && g_writes[pos + 3].val == 0U);

    /* Verify DC gain = 1.0 (sum of 4 tap bytes == 128) for every entry */
    for (i = 0; i < n_coef; i++) {{
        assert(tap_sum(captured[i]) == 128U);
    }}

    if (mode == 0) {{
        assert(captured[0] == 0x20402000U);
        assert(captured[1] == 0x20402000U);
        for (i = 0; i < n_coef; i++) {{
            assert(captured[i] == filt_coef[i]);
        }}
    }} else if (mode == 1) {{
        assert(captured[0] == 0x00800000U);
        assert(captured[1] == 0x00800000U);
        for (i = 2; i < n_coef; i++) {{
            assert(captured[i] == filt_coef[i]);
        }}
    }} else if (mode == 2) {{
        for (i = 0; i < n_coef; i++) {{
            assert(captured[i] == 0x00800000U);
        }}
    }} else if (mode == 3) {{
        assert(captured[0] == 0x017e0100U);
        assert(captured[1] == 0x017e0100U);
        for (i = 0; i < n_coef; i++) {{
            assert(all_taps_signed8_safe(captured[i]));
        }}
        for (i = 2; i < n_coef; i++) {{
            assert(captured[i] == filt_coef[i]);
        }}
    }}

    *out_coef_count = n_coef;
}}

int main(void)
{{
    unsigned int invalid_modes[] = {{ 4U, 5U, UINT_MAX }};
    struct amvdec_core core = {{ 0 }};
    struct amvdec_session sess = {{ .core = &core, .height = 1080, .keyframe_found = false }};
    size_t counts[4] = {{ 0 }};
    size_t i;

    /* Default must remain stock mode 0 */
    assert(amvdec_mjpeg_pscale_filter == 0U);

    for (unsigned int mode = 0; mode <= 3; mode++) {{
        verify_scaler_writes(mode, &counts[mode]);
    }}

    const char *bad[] = {{ "4", "5", "4294967295", "0x4", "-1", "4294967296", "", "3x" }};
    reset_log();
    for (i = 0; i < ARRAY_SIZE(bad); ++i) {{
        assert(mjpeg_pscale_ops.set(bad[i], &kp) < 0);
        assert(amvdec_mjpeg_pscale_filter == 3U);
    }}
    assert(mjpeg_pscale_ops.set("0", &kp) == 0);
    for (ready = 0; ready <= 5; ++ready) {{
        if (ready == 4) continue;
        assert(codec_mjpeg_start(&sess) == -EINVAL);
        assert(g_write_count == 0 && !sess.keyframe_found);
    }}
    ready = 4;
    for (i = 0; i < ARRAY_SIZE(invalid_modes); i++) {{
        reset_log();
        amvdec_mjpeg_pscale_filter = invalid_modes[i];
        assert(codec_mjpeg_start(&sess) == -EINVAL);
        assert(g_write_count == 0);
        assert(sess.keyframe_found == false);
    }}

    printf("{{\\"default_mode\\": 0, \\"modes_verified\\": [0, 1, 2, 3], "
           "\\"coef_count\\": %zu, \\"invalid_modes_rejected\\": 3, "
           "\\"dc_sum_all_128\\": true, \\"mode3_signed8_safe\\": true, "
           "\\"start_writes_zero_on_invalid\\": true}}\\n",
           counts[0]);
    return 0;
}}
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm64", action="store_true", help="Use aarch64-linux-gnu-gcc and QEMU")
    args = parser.parse_args()
    docs_dir = find_docs_dir()
    base_patch = docs_dir / "n1-gxl-mjpeg-decoder-experimental.patch"
    cand_patch = docs_dir / "vdec-pscale-sharp-luma.patch"
    recycle_patch = docs_dir / "vdec-recycle-wake.patch"

    # 1. Disjointness check against vdec-recycle-wake.patch
    cand_files = touched_paths(cand_patch)
    recycle_files = touched_paths(recycle_patch)
    overlap = cand_files & recycle_files
    if overlap:
        raise AssertionError(f"Unexpected file overlap with vdec-recycle-wake.patch: {overlap}")

    # 2. Extract baseline codec_mjpeg.c and apply candidate patch cleanly
    base_codec = extract_new_file_from_patch(base_patch, CODEC_REL)
    cc = "aarch64-linux-gnu-gcc" if args.arm64 else find_c_compiler()
    if cand_files != {CODEC_REL}:
        raise AssertionError("Unexpected candidate paths")

    with tempfile.TemporaryDirectory(prefix="vdec-pscale-verify-") as tmp:
        tmp_path = Path(tmp)
        codec_path = tmp_path / CODEC_REL
        codec_path.parent.mkdir(parents=True, exist_ok=True)
        with codec_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(base_codec)

        # Read as text to normalize Windows checkouts for Linux git apply.
        normalized = tmp_path / "candidate.patch"
        normalized.write_bytes(cand_patch.read_text(encoding="utf-8").encode("utf-8"))
        cand_patch = normalized
        run_cmd(["git", "init", "-q"], cwd=tmp_path)
        run_cmd(
            ["git", "apply", "--check", "--whitespace=error-all", str(cand_patch)],
            cwd=tmp_path,
        )
        run_cmd(
            ["git", "apply", "--whitespace=error-all", str(cand_patch)],
            cwd=tmp_path,
        )
        run_cmd(["git", "apply", "-R", "--check", str(cand_patch)], cwd=tmp_path)

        patched_src = codec_path.read_text(encoding="utf-8")

        # Confirm module_param default is 0 and perm is 0400
        if not re.search(
            r"module_param_cb\(\s*mjpeg_pscale_filter\s*,\s*&mjpeg_pscale_ops\s*,\s*&amvdec_mjpeg_pscale_filter\s*,\s*0400\s*\)\s*;",
            patched_src,
        ):
            raise AssertionError("Expected read-only 0400 module_param_cb(mjpeg_pscale_filter, ...)")

        # 3. Compile and execute C11 harness against extracted driver logic
        harness_c = tmp_path / "harness.c"
        harness_bin = tmp_path / "harness"
        with harness_c.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(build_harness_source(patched_src, base_codec))

        run_cmd(
            [cc, *(["-static"] if args.arm64 else []), "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", str(harness_c), "-o", str(harness_bin)],
            cwd=tmp_path,
        )
        result = run_cmd([*(["qemu-aarch64"] if args.arm64 else []), str(harness_bin)], cwd=tmp_path)
        summary = json.loads(result.stdout.strip())
        # Compare with the LF blob actually used by Kbuild even on Windows.
        blob = run_cmd(["git", "hash-object", "--no-filters", str(codec_path)], cwd=tmp_path).stdout.strip()
        index = re.search(r"^index [0-9a-f]+\.\.([0-9a-f]+) ", cand_patch.read_text(), re.M)
        if not index or not blob.startswith(index[1]):
            raise AssertionError("Patch index does not identify the applied LF source")
        summary["codec_blob"] = blob
        run_cmd(["git", "apply", "-R", str(cand_patch)], cwd=tmp_path)
        if codec_path.read_bytes() != base_codec.encode("utf-8"):
            raise AssertionError("Reverse patch did not restore original source")
        summary.update(compiler=cc, bad_arguments=8, invalid_canvas_counts=5,
                       trace_differences=[0, 2, 33, 2], scope="mocked DOS writes")
        summary["candidate_files"] = sorted(cand_files)
        summary["recycle_wake_overlap"] = sorted(overlap)
        summary["apply_and_reverse_ok"] = True
        print(json.dumps(summary, indent=2, ensure_ascii=False))

    return 0


if __name__ == "__main__":
    sys.exit(main())
