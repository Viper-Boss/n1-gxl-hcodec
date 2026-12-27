"""Measure only the pinned synthetic chart in browser luma samples (NumPy and Pillow)."""
import argparse
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image

CHART = "42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a"
MASK = "d67ff7aad0b5f0ce79ac672b579e0b0469739009924dd56dc006728868a3463e"


def tiles(y):
    if y.shape != (1080, 1920):
        raise ValueError("expected 1080p")
    return y.reshape(135, 8, 60, 32)[::4, :, :, :8].transpose(0, 2, 1, 3).copy().reshape(2040, 64)


def refs(directory):
    raw = (directory / "hcodec-allp320/text-edges.json").read_bytes().replace(b"\r\n", b"\n")
    compressed = (directory / "hcodec-tail320/scene.bin.gz").read_bytes()
    if hashlib.sha256(compressed).hexdigest() != "1ba412be3eb1d7e1ea0564b09f58127c089acfbdd9a6feeb24933254ceec33cd":
        raise ValueError("unexpected chart archive")
    blob = gzip.decompress(compressed)
    if hashlib.sha256(blob).hexdigest() != CHART or hashlib.sha256(raw).hexdigest() != MASK:
        raise ValueError("unexpected chart or edge mask")
    refs = []
    while blob:
        n, = struct.unpack_from("<I", blob)
        with Image.open(BytesIO(blob[4:4+n])) as im:
            im.draft("L", im.size)
            refs.append(np.asarray(im))
        blob = blob[4+n:]
    if len(refs) != 12:
        raise ValueError("invalid reference count")
    return np.stack([tiles(y) for y in refs]).astype("f8"), refs, np.array(json.loads(raw)).T


def observations(inputs, directory, native):
    references, lumas, (index, gradient) = inputs
    observed = []
    count = 16 if native else 6
    for number in range(count):
        if native:
            b = np.fromfile(directory / f"tiles{number}.bin", dtype="u1").reshape(2040, 64).astype("f8")
        else:
            with Image.open(directory / f"chart-{number}.png") as img:
                y = np.array(img.convert("L"))
            b = tiles(y).astype("f8")
        errors = np.square(references - b).sum((1, 2))
        k = int(errors.argmin())
        a = references[k]
        u, uu = a.sum(1), (a*a).sum(1)
        v, vv, uv = b.sum(1), (b*b).sum(1), (a*b).sum(1)
        c1, c2 = 6.5025 * 4096, 58.5225 * 4096
        ssim = ((2*u*v+c1) * (2*(64*uv-u*v)+c2) /
                ((u*u+v*v+c1) * (64*(uu+vv)-u*u-v*v+c2))).mean()
        delta = b.ravel()[index] - b.ravel()[index-1]
        item = dict(ref=k, sse=int(errors[k]), contrast=int((np.sign(gradient)*delta).sum()),
                    ssim=round(float(ssim), 6))
        if not native:
            # A narrow diagnostic for a gross white band, not a general artifact detector.
            unexpected = (lumas[k][:16] < 160) & (y[:16] > 246)
            item["top_bright_pixels"] = int(unexpected.sum())
            item["max_row_bright_pixels"] = int(unexpected.sum(1).max())
        observed.append(item)
    return observed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="pinned research checkout's docs/n1-codec directory")
    parser.add_argument("samples", type=Path, help="local synthetic samples only")
    args = parser.parse_args()
    inputs = refs(args.reference)
    print(json.dumps({name: observations(inputs, args.samples, native)
                      for name, native in (("y", True), ("canvas", False))}, indent=2))
