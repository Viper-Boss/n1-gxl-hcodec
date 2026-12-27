"""Materialize a fresh out-of-tree source directory. Never loads a module."""
import argparse
import hashlib
from pathlib import Path
import subprocess


def apply(root):
    here = Path(__file__).resolve().parent
    project = here.parent.parent
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "venc-h264").mkdir()
    hashes = {}
    for line in (here / "source.sha256").read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        if not name.startswith("venc-h264/") or Path(name).parent != Path("venc-h264"):
            raise ValueError("bad source path")
        hashes[name] = digest
        (root / name).write_bytes((project / name).read_bytes().replace(b"\r\n", b"\n"))
    patch = (here / "n1-hybrid60.patch").read_bytes().replace(b"\r\n", b"\n")
    for extra in (["--check"], []):
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", *extra, "-"],
                       cwd=root, input=patch, check=True)
    for name, digest in hashes.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise ValueError("source mismatch in " + name)
    print("Verified", len(hashes), "files in", root / "venc-h264")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path, help="new, non-existent directory outside the repository")
    apply(cli.parse_args().destination)
