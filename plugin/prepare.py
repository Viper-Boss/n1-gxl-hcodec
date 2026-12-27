"""Restore the two local Cargo dependencies from the verified source archive."""
import hashlib
from pathlib import Path
import shutil
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "docs/n1-codec/n1-codec-source.tar.gz"
DIGEST = "2429c6bdff359ad843fff1d350c2e5eaa63ee27368d3b4210e14f8de13883bdd"


def prepare():
    vendor = HERE / "engine/vendor"
    with ARCHIVE.open("rb") as stream:
        if hashlib.sha256(stream.read()).hexdigest() != DIGEST:
            raise ValueError("unexpected source archive")
        stream.seek(0)
        with tarfile.open(fileobj=stream) as t, tempfile.TemporaryDirectory(dir=vendor.parent) as temp:
            root = Path(temp)
            for member in t:
                if not member.name.startswith(("engine/vendor/v4l2r/", "engine/vendor/dtls/")):
                    continue
                if member.isdir():
                    continue
                if not member.isfile() or ".." in member.name or "\\" in member.name:
                    raise ValueError("invalid vendor entry")
                dest = root / member.name
                dest.parent.mkdir(exist_ok=True, parents=True)
                with t.extractfile(member) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
                if vendor.exists():
                    local = HERE / member.name
                    if not local.is_file() or local.read_bytes() != dest.read_bytes():
                        raise ValueError(f"local dependency differs at {member.name}")
            fresh = root / "engine/vendor"
            for crate in ("dtls", "v4l2r"):
                if not (fresh / crate / "Cargo.toml").is_file():
                    raise ValueError(f"missing crate {crate}")
            if not vendor.exists():
                fresh.rename(vendor)
    print("Verified dtls and v4l2r from the pinned local archive")


if __name__ == "__main__":
    prepare()
