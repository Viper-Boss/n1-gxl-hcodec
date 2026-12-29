"""Create a deterministic, allowlisted *local* upgrade archive. Does not load or install anything."""
import argparse
import gzip
import hashlib
import json
from io import BytesIO
from pathlib import Path
import re
import tarfile

from hardware import FAST_DEC, FAST_ENC, DEC, ENC, HASHES, PARAMS, PROFILE_HASHES
from upgrade import CATALOG, FILES, HERE, OPTIONAL

# Engine builds that passed a run on the N1. Any other build is packaged as
# unverified, and the installer then asks for --accept-unverified.
VERIFIED_ENGINES = {
    "47f42c780002ed109d879b42e9a286b9191b0a420557d159a901bdf49779b63b",
    "f8518674fe5decaced902e74d7a8bd785b9dec94de20a799476bbca0411f153a",
}
VERIFIED_GUARDS = {"86c3cc1bfdb8e62b66194db2e99fb9b64957a279f481118bb7fd4ba1036e138a"}
ENGINE = "n1-codec-engine-arm64"
GUARD = "profile/amvenc_avc-guard.ko"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def arm64(name, data):
    if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
        raise ValueError(name + " is not an ARM64 ELF file")


def contents(commit, hcodec, vdec, guard=None, reference=None):
    if not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("pass a full source revision")
    paths = {"profile/amvenc_avc.ko": hcodec, "profile/meson-vdec.ko": vdec,
             "zzz-verified-profiles.conf": HERE / "systemd/zzz-verified-profiles.conf"}
    pinned = {"profile/amvenc_avc.ko": PROFILE_HASHES[FAST_ENC],
              "profile/meson-vdec.ko": PROFILE_HASHES[FAST_DEC]}
    names = [name for name in FILES if name != CATALOG]
    if guard is not None:
        paths[GUARD] = guard
        names.append(GUARD)
    if reference is not None:
        for path in (DEC, ENC, PARAMS):
            name = "reference/" + path.name
            paths[name], pinned[name] = reference / path.name, HASHES[path]
            names.append(name)
    result, artifacts = {}, {}
    for name in names:
        if name == "commit":
            result[name] = (commit + "\n").encode("ascii")
            continue
        path = paths.get(name, HERE / name)
        if path.is_symlink() or not path.is_file():
            raise ValueError("invalid source " + name)
        data = path.read_bytes()
        if name in pinned and sha(data) != pinned[name]:
            raise ValueError(name + " requires separate build review and on-device validation")
        if name.endswith(".ko") or name == ENGINE:
            arm64(name, data)
        elif b"\r" in data or b"\0" in data:
            raise ValueError("expected LF source " + name)
        if name in (ENGINE, GUARD):
            known = VERIFIED_ENGINES if name == ENGINE else VERIFIED_GUARDS
            artifacts[Path(name).name] = {"sha256": sha(data), "verified_on_hardware": sha(data) in known}
        result[name] = data
    result[CATALOG] = (json.dumps(artifacts, indent=2, sort_keys=True) + "\n").encode("ascii")
    result["SHA256SUMS"] = "".join(sha(data) + "  " + name + "\n"
                                     for name, data in result.items()).encode("ascii")
    return result


def write(files, archive):
    # Sorted regular files only. Keep operator names, host paths and timestamps out.
    required = {*FILES, "SHA256SUMS"}
    if not required <= set(files) <= required | set(OPTIONAL):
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
    cli.add_argument("--guard", type=Path, help="Optional amvenc_avc.ko from profile/apply.py --guard")
    cli.add_argument("--reference", type=Path,
                     help="directory with the pinned standard modules, for an N1 that lacks them")
    cli.add_argument("archive", type=Path, help="new tar.gz path outside the repository")
    args = cli.parse_args()
    if args.archive.resolve().is_relative_to(HERE.parent):
        cli.error("choose a destination outside the source repository")
    bundle = contents(args.commit, args.hcodec, args.vdec, args.guard, args.reference)
    for name, entry in json.loads(bundle[CATALOG]).items():
        if not entry["verified_on_hardware"]:
            print("NOT verified on hardware:", name)
    print("manifest", sha(bundle["SHA256SUMS"]))
    print(write(bundle, args.archive), " ", args.archive.name, sep="")
