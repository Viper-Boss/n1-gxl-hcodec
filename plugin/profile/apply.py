"""Materialize verified out-of-tree sources in a NEW directory. No module is loaded."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent


def records(filename, directory):
    entries = {}
    for line in (HERE / filename).read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        path = Path(name)
        if (not re.fullmatch("[0-9a-f]{64}", digest) or path.parent != Path(directory)
                or name != directory + "/" + path.name or name in entries
                or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]*", path.name)):
            raise ValueError("bad source record")
        entries[name] = digest
    if not entries:
        raise ValueError("empty input")
    return entries


def copy_source(root, directory, source, entries, verify):
    (root / directory).mkdir()
    for name, digest in entries.items():
        src = source / Path(name).name
        if src.is_symlink() or not src.is_file():
            raise ValueError("missing source file " + name)
        data = src.read_bytes().replace(b"\r\n", b"\n")
        if verify and hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("unmatched upstream file " + name)
        (root / name).write_bytes(data)


def patch(root, path, strip):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    for extra in (["--check"], []):
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index",
                        f"-p{strip}", *extra, "-"], cwd=root, input=data, check=True)


def verify(root, directory, entries):
    for name, digest in entries.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise ValueError("source mismatch in " + name)
    if {p.name for p in (root / directory).iterdir()} != {Path(n).name for n in entries}:
        raise ValueError("unexpected output files")
    print("Verified", len(entries), "files in", root / directory)


def apply(root, vdec_source=None, guard=False):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    enc = records("source.sha256", "venc-h264")
    copy_source(root, "venc-h264", PROJECT / "venc-h264", enc, False)
    patch(root, HERE / "n1-gxl-stream.patch", 1)
    verify(root, "venc-h264", enc)
    if guard:
        # A separate tree next to the verified encoder, which stays untouched.
        (root / "guard").mkdir()
        shutil.copytree(root / "venc-h264", root / "guard/venc-h264")
        patch(root / "guard", HERE / "n1-gxl-guard.patch", 1)
        verify(root / "guard", "venc-h264", records("source-guard.sha256", "venc-h264"))
    if vdec_source is not None:
        base = records("vdec-base.sha256", "vdec")
        copy_source(root, "vdec", vdec_source, base, True)
        patch(root, PROJECT / "docs/n1-codec/n1-gxl-mjpeg-decoder-experimental.patch", 5)
        patch(root, HERE / "vdec-pscale-sharp-luma.patch", 5)
        verify(root, "vdec", records("vdec-patched.sha256", "vdec"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path, help="new, non-existent directory outside the repository")
    cli.add_argument("--vdec-source", type=Path, help="pristine ophub drivers/staging/media/meson/vdec directory")
    cli.add_argument("--guard", action="store_true",
                     help="also write guard/venc-h264, the CANDIDATE encoder with the adaptive IDR guard")
    args = cli.parse_args()
    apply(args.destination, args.vdec_source, args.guard)
