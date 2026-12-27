"""Create a deterministic, allowlisted *local* upgrade archive. Does not load or install anything."""
import argparse
import gzip
import hashlib
from io import BytesIO
from pathlib import Path
import re
import tarfile

from hardware import FAST_DEC, FAST_ENC, PROFILE_HASHES
from upgrade import FILES, HERE

ENGINE_SHA256 = "47f42c780002ed109d879b42e9a286b9191b0a420557d159a901bdf49779b63b"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def contents(commit, hcodec, vdec):
    if not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("pass a full source revision")
    paths = {"profile/amvenc_avc.ko": hcodec, "profile/meson-vdec.ko": vdec,
             "zzz-verified-profiles.conf": HERE / "systemd/zzz-verified-profiles.conf"}
    hashes = {"profile/amvenc_avc.ko": PROFILE_HASHES[FAST_ENC],
              "profile/meson-vdec.ko": PROFILE_HASHES[FAST_DEC], "n1-codec-engine-arm64": ENGINE_SHA256}
    result = {}
    for name in FILES:
        if name == "commit":
            result[name] = (commit + "\n").encode("ascii")
            continue
        path = paths.get(name, HERE / name)
        if path.is_symlink() or not path.is_file():
            raise ValueError("invalid source " + name)
        data = path.read_bytes()
        if name in hashes:
            if sha(data) != hashes[name] or data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
                raise ValueError(name + " requires separate build review and on-device validation")
        elif b"\r" in data or b"\0" in data:
            raise ValueError("expected LF source " + name)
        result[name] = data
    result["SHA256SUMS"] = "".join(sha(data) + "  " + name + "\n"
                                     for name, data in result.items()).encode("ascii")
    return result


def write(files, archive):
    # Sorted regular files only. Keep operator names, host paths and timestamps out.
    if set(files) != set(FILES) | {"SHA256SUMS"}:
        raise ValueError("invalid file set")
    with archive.open("xb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w|", format=tarfile.USTAR_FORMAT) as stream:
            for name, data in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name == "n1-codec-engine-arm64" else 0o600 if name.endswith(".ko") else 0o644
                stream.addfile(info, BytesIO(data))
    with tarfile.open(archive, "r:gz") as stream:
        if stream.getnames() != sorted(files) or not all(
                e.isfile() and stream.extractfile(e).read() == files[e.name] for e in stream):
            raise ValueError("archive verification failed")
    return sha(archive.read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--commit", required=True)
    cli.add_argument("--hcodec", type=Path, required=True)
    cli.add_argument("--vdec", type=Path, required=True)
    cli.add_argument("archive", type=Path, help="new tar.gz path outside the repository")
    args = cli.parse_args()
    if args.archive.resolve().is_relative_to(HERE.parent):
        cli.error("choose a destination outside the source repository")
    bundle = contents(args.commit, args.hcodec, args.vdec)
    print("manifest", sha(bundle["SHA256SUMS"]))
    print(write(bundle, args.archive), " ", args.archive.name, sep="")
