"""Check the two experimental engine builds and counters without hardware."""
import hashlib
import json
import math
from pathlib import Path
import statistics
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "risk30"
PLUGIN = HERE.parents[1]


def check(ok, what):
    if not ok:
        raise ValueError(what)


def verify_files(tree, manifest):
    for line in (HERE / manifest).read_text().splitlines():
        digest, name = line.split()
        check(hashlib.sha256((tree / name).read_bytes()).hexdigest() == digest, name)


def sources():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = Path("plugin/engine/src")
        (root / src).mkdir(parents=True)
        for f in ("mjpeg_v4l2.rs", "parallel.rs", "main.rs", "mjpeg_h264_dmabuf.rs"):
            data = (PLUGIN.parent / src / f).read_bytes().replace(b"\r\n", b"\n")
            (root / src / f).write_bytes(data)
        for p, manifest in [
            (BASE / "engine.patch", None),
            (HERE.parent / "periodic30/measurement-only.patch", "../risk30/engine.sha256"),
            (HERE / "01-timing-and-candidates.patch", "first.sha256"),
            (HERE / "02-one-in-flight.patch", "source.sha256"),
        ]:
            subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-p1", "-"],
                           cwd=root, input=p.read_bytes().replace(b"\r\n", b"\n"), check=True)
            if manifest:
                verify_files(root, manifest)


def evidence():
    runs = json.loads((HERE / "results.json").read_bytes())
    expected = {arm + "-" + mode for arm in "AVSMJLF" for mode in ("mixed", "uvc")}
    expected.update(arm + "-letters" for arm in "AJF")
    expected.update(["F-preview", "F-soak"])
    check(set(runs) == expected, "trial set")
    for key, d in runs.items():
        s, t = d["stats"], d["timing"]
        check(key == d["arm"] + "-" + d["mode"], key)
        check(d["restored"] and not d["allocation_failures"] and d["pool_pairs"] >= 1, key)
        check(d["in_count"] == s["input_frames"] and d["out_count"] == s["h264_frames"], key)
        drops = sum(s[k + "_drops"] for k in ("mailbox", "scheduler", "decode", "ready"))
        check(d["in_count"] == d["out_count"] + drops + s["encode_errors"], key + " accounting")
        check(t["total"][0] == s["hardware_decoded"] and s["cpu_decoded"] == 0, key)
        for row in t.values():
            if row:
                n, avg, med, p95, p99, worst, slow = row
                check(0 <= med <= p95 <= p99 <= worst and 0 <= slow <= n and 0 <= avg <= worst, key)
        check(d["mapping"] == (786432 if d["arm"] in "MJF" else 1048576), key)
        check(d["maxjpeg"] + 1543 <= d["mapping"], key)
        for name, value in (("full_fps", 1000 * s["h264_frames"]),
                            ("full_mbps", .008 * s["h264_bytes"])):
            check(math.isclose(d[name], value / s["sample_ms"], abs_tol=.000051), key + name)
        if d["mode"] == "mixed":
            check(s["input_frames"] == 330 and s["input_bytes"] == 82014678, key)
        if d["mode"] == "letters":
            check([x["index"] for x in d["quality"]] == [0, 45, 165], key)
        if d["quality"]:
            cols = list(zip(*(row for g in d["quality"] for row in g["rows"])))
            check(len(cols) == len(d["scores"]) == 3, key)
            for a, score in zip(cols, d["scores"]):
                check(score[0] == len(a) and abs(statistics.mean(a) - score[1]) <= .0000051, key)
        if "browser" in d:
            b = d["browser"]["total"]
            duration = b["t"] / 1000
            print(key, "Chrome seconds", duration, "presented fps", round((b["rendered"] - 1) / duration, 4),
                  "received Mbps", round(8e-6 * b["bytesReceived"] / duration, 4))
        print(key, d["out_count"], "/", d["in_count"], "Mbps", d["full_mbps"],
              "P95 ms", d["p95_ms"], "CMA KiB", d["cma_min"], "resets", len(d["stalls"]) // 3)
    check("ret=-5" in runs["L-uvc"]["stalls"][1] and runs["L-uvc"]["unexpected"] == 1,
          "keep the failed arm")
    f = runs["F-soak"]
    b = f["browser"]["total"]
    check(b["final"] == 1 and b["t"] >= 1800000 and len(f["browser"]["minutes"]) == 30, "duration")
    check(b["framesReceived"] >= b["framesDecoded"] >= b["rendered"] == 53993, "playback")
    check(f["camera"]["uvc_frames"] == f["in_count"] == 54450, "capture")
    check(f["stats"]["mailbox_drops"] == sum(w[6] for w in f["drop_windows"]) == 7, "loss")
    check(sum(f["idr_qp"].values()) == f["out_count"] - f["timing"]["p"][0] == 455, "IDRs")
    check(not f["stalls"] and not f["unexpected"] and not f["stats"]["encode_errors"], "soak errors")
    print(len(runs), "trials checked")


if __name__ == "__main__":
    sources()
    evidence()
