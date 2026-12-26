#!/usr/bin/env python3
"""Recompute reference-only luma/latency evidence from published numeric data."""
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1]
FIT = DOCS / "hcodec-luma.jsonl.gz"
LIVE = DOCS / "hcodec-adaptive-30min.jsonl.gz"


def read(path):
    with gzip.open(path, "rt", encoding="utf-8") as src:
        yield from map(json.loads, src)


def response(g):
    # Stored X'X columns: CPU 5x5 neighborhood, constant 1, observed VDEC Y.
    n = g[25][25]
    if n <= 0 or len(g) != 27 or any(len(row) != 27 for row in g):
        raise ValueError("Unexpected Gram matrix")
    result = {"points": n}
    for name, indices, taps in [
        ("identity", (12,), (128,)),
        ("horizontal", (11, 12, 13), (32, 64, 32)),
        ("vertical", (7, 12, 17), (32, 64, 32)),
    ]:
        # Prediction minus observed. Use integer arithmetic until the last step.
        w = dict(zip(indices, taps))
        w[26] = -128
        err = sum(a * g[i][25] for i, a in w.items())
        sq = sum(a * b * g[i][j] for i, a in w.items() for j, b in w.items())
        result[name] = {
            "rmse": round(math.sqrt(sq / n) / 128, 5),
            "offset_to_add": round(-err / (128 * n), 5),
            "rmse_after_offset": round(math.sqrt((sq*n - err*err) / (n*n)) / 128, 5),
        }
    return result


def windows(rows):
    keys = ("sample_ms", "input_frames", "input_bytes", "h264_frames", "h264_bytes",
            "h264_encode_us", "h264_submit_frames", "h264_submit_us", "h264_wait_frames",
            "h264_wait_us", "ready_drops")
    groups = {k: Counter() for k in ("below45", "45to55", "atLeast55")}
    for a, b in zip(rows, rows[1:]):
        d = {k: b[k] - a[k] for k in keys}
        if min(d.values()) < 0 or d["sample_ms"] <= 0:
            raise ValueError("Counter reset or unordered samples")
        if d["sample_ms"] < 3000:
            continue
        fps = 1000 * d["h264_frames"] / d["sample_ms"]
        c = groups["below45" if fps < 45 else "45to55" if fps < 55 else "atLeast55"]
        c.update(d)
        c["windows"] += 1
    out = {}
    for name, c in groups.items():
        frames = c["h264_frames"]
        if not frames or not c["input_frames"] or not c["h264_wait_frames"] or not c["h264_submit_frames"]:
            raise ValueError("Incomplete counter group")
        out[name] = dict(
            windows=c["windows"], seconds=c["sample_ms"]/1000,
            fps=round(1000*frames/c["sample_ms"], 3),
            jpeg_bytes=round(c["input_bytes"]/c["input_frames"]),
            h264_bytes=round(c["h264_bytes"]/frames),
            ready_drops=c["ready_drops"],
            total_ms=round(c["h264_encode_us"]/frames/1000, 5),
            submit_ms=round(c["h264_submit_us"]/c["h264_submit_frames"]/1000, 5),
            wait_ms=round(c["h264_wait_us"]/c["h264_wait_frames"]/1000, 5),
        )
    return out


if __name__ == "__main__":
    matrix = next(x["fit"][0] for x in read(FIT) if "fit" in x)
    data = windows([x for x in read(LIVE) if x["kind"] == "codec"])
    print(json.dumps({
        "scope": "historical only, no PSCALE override",
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (FIT, LIVE)},
        "q55": response(matrix), "edge4": data,
    }, indent=2))
