#!/usr/bin/env python3
"""Disposable Kbuild check. Never install, load or retain a module."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

DOCS = Path(__file__).resolve().parents[1]
VDEC = Path("drivers/staging/media/meson/vdec")
TARGET = "6.18.65-ophub"
BASE = "n1-gxl-mjpeg-decoder-experimental.patch"
FILTER = "vdec-pscale-sharp-luma.patch"
WAKE = "vdec-recycle-wake.patch"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def run(cmd, cwd, data=None):
    p = subprocess.run(cmd, cwd=cwd, input=data, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, env={**os.environ, "LC_ALL": "C"})
    output = p.stdout.decode(errors="replace")
    if p.returncode:
        raise RuntimeError(output)
    return output.strip()


def stage(root, source, patches):
    dest = root / VDEC
    dest.mkdir(parents=True)
    for f in source.iterdir():
        if f.suffix in (".c", ".h") or f.name == "Makefile":
            check(not f.is_symlink() and f.is_file(), f"Invalid input {f.name}")
            (dest / f.name).write_bytes(f.read_bytes().replace(b"\r\n", b"\n"))
    run(["git", "init", "-q"], root)
    for patch in patches:
        run(["git", "apply", "--whitespace=error-all", "-"], root,
            (DOCS / patch).read_bytes().replace(b"\r\n", b"\n"))
    return dest


def digest(folder):
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.iterdir()}


def build(kdir, dest, cross, release, expect_filter, expect_wake):
    log = run(["make", "-j4", "-C", kdir, "ARCH=arm64", "CROSS_COMPILE=" + cross,
               "M=" + str(dest), "modules"], dest)
    check("MODPOST" in log, "Missing MODPOST")
    module = dest / "meson-vdec.ko"
    check("AArch64" in run(["readelf", "-h", module], dest), "Unexpected architecture")
    fields = {key: run(["modinfo", "-F", key, module], dest)
              for key in ("name", "vermagic", "depends", "parm")}
    check(fields["name"] == "meson_vdec", "Unexpected module")
    check(fields["vermagic"].split()[0] == release, "Wrong vermagic")
    params = {s.partition(":")[0] for s in fields.pop("parm").splitlines()}
    check(("mjpeg_pscale_filter" in params) == expect_filter, "Missing/unexpected filter")
    check(("mjpeg_recycle_wake" in params) == expect_wake, "Missing/unexpected wake")
    notices = [s.strip() for s in log.splitlines() if "warning:" in s.lower() or "Skipping BTF" in s]
    return fields, notices


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="Unpatched meson/vdec directory")
    parser.add_argument("kdir", type=Path, help="Prepared ARM64 kernel build tree")
    parser.add_argument("--cross", default=os.environ.get("CROSS_COMPILE", ""))
    parser.add_argument("--api-only", action="store_true", help="Allow another 6.18 ophub point release")
    args = parser.parse_args()
    kdir = args.kdir.resolve()
    release = (kdir / "include/config/kernel.release").read_text().strip()
    check(release == TARGET or (args.api_only and release.startswith("6.18.") and
          release.endswith("-ophub")), "Wrong kernel release, refusing target check")
    check(f'#define UTS_RELEASE "{release}"' in (kdir / "include/generated/utsrelease.h").read_text(),
          "Inconsistent release")
    check((kdir / "Module.symvers").stat().st_size > 0, "Missing symbol table")
    config = (kdir / ".config").read_text().splitlines()
    for flag in ("ARM64=y", "MODULES=y", "PAGE_SIZE_4KB=y", "VIDEO_MESON_VDEC=m"):
        check("CONFIG_" + flag in config, f"Missing {flag}")
    with tempfile.TemporaryDirectory(prefix="pscale-build-") as tmp:
        root = Path(tmp)
        base = stage(root / "base", args.source, [BASE])
        trial = stage(root / "trial", args.source, [BASE, FILTER])
        both = stage(root / "both", args.source, [BASE, FILTER, WAKE])
        reverse = stage(root / "reverse", args.source, [BASE, WAKE, FILTER])
        check(digest(both) == digest(reverse), "Different patch order results")
        versions = [build(kdir, path, args.cross, release, path != base, path == both)
                    for path in (base, trial, both)]
        check(all(fields == versions[0][0] for fields, _ in versions), "Module metadata differs")
        notices = sorted({s for _, messages in versions for s in messages})
        if not args.api_only:
            check(not any("warning:" in s.lower() for s in notices), str(notices))
        print(json.dumps(dict(scope="API only" if args.api_only else "target compile only",
                              metadata=versions[0][0], notices=notices, patch_orders_equal=True,
                              modpost=["base", "filter", "filter+wake"]), indent=2))


if __name__ == "__main__":
    main()
