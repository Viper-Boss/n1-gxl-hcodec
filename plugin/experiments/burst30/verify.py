"""Check the F baseline and burst candidates and counters without hardware."""
import hashlib
import json
import math
from pathlib import Path
import statistics
import subprocess
import tempfile
import sys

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
        root = Path(tmp) / "tree"
        subprocess.run([sys.executable, "-IB", PLUGIN / "profile/apply.py", root], check=True)
        tail = HERE.parent / "tail30"
        period = HERE.parent / "periodic30"
        src = Path("plugin/engine/src")
        (root / src).mkdir(parents=True)
        for f in ("mjpeg_v4l2.rs", "parallel.rs", "main.rs", "mjpeg_h264_dmabuf.rs"):
            data = (HERE.parent / "engine-baseline" / f).read_bytes().replace(b"\r\n", b"\n")
            (root / src / f).write_bytes(data)
        for p, manifest in [
            (period / "01-observe.patch", None),
            (period / "02-protect.patch", None),
            (BASE / "hcodec.patch", "../risk30/source.sha256"),
            (HERE / "guard.patch", "guard.sha256"),
            (BASE / "engine.patch", None),
            (period / "measurement-only.patch", "../risk30/engine.sha256"),
            (tail / "01-timing-and-candidates.patch", "../tail30/first.sha256"),
            (tail / "02-one-in-flight.patch", "../tail30/source.sha256"),
            (HERE / "assist.patch", "assist.sha256"),
        ]:
            subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-p1", "-"],
                           cwd=root, input=p.read_bytes().replace(b"\r\n", b"\n"), check=True)
            if manifest:
                verify_files(root, manifest)


def evidence():
    runs = json.loads((HERE / "results.json").read_bytes())
    expected = {arm + "-" + mode for arm in "FBRC" for mode in ("mixed", "burst", "letters", "uvc")}
    expected.add("C-preview")
    check(set(runs) == expected, "trial set")
    for key, d in runs.items():
        s, t = d["stats"], d["timing"]
        check(key == d["arm"] + "-" + d["mode"], key)
        check(d["restored"] and not d["allocation_failures"] and d["pool_pairs"] >= 1, key)
        check(d["in_count"] == s["input_frames"] and d["out_count"] == s["h264_frames"], key)
        drops = sum(s[k + "_drops"] for k in ("mailbox", "scheduler", "decode", "ready"))
        check(d["in_count"] == d["out_count"] + drops + s["encode_errors"], key + " accounting")
        check(t["total"][0] == s["hardware_decoded"] and s["cpu_decoded"] + s["hardware_decoded"] == s["encoder_input_frames"] + s["ready_drops"], key)
        for row in t.values():
            if row:
                n, avg, med, p95, p99, worst, slow = row
                check(0 <= med <= p95 <= p99 <= worst and 0 <= slow <= n and 0 <= avg <= worst, key)
        check(d["mapping"] == 786432, key)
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
        check(not d["unexpected"] and not d["stalls"], key)
        if d["arm"] in "FR":
            check(s["cpu_decoded"] == 0, key)
        check(sum(d["idr_qp"].values()) == len(d["idr_rows"]), key)
        for seq, age, forced, qp, size, nbytes, risk in d["idr_rows"]:
            if d["arm"] in "RC":
                check(qp == (40 if risk else 34), key)
                check(bool(risk & 2) == (size >= 245760), key)
                check(bool(risk & 8) == bool(forced and 0 < age <= 12), key)
            else:
                check(qp == (40 if forced and age or size >= 307200 else 34), key)
    for mode in ("mixed", "burst", "letters"):
        check(len({runs[a + "-" + mode]["stats"]["input_bytes"] for a in "FBRC"}) == 1, mode)
    check(runs["C-preview"]["browser"]["total"]["final"] == 1, "preview")
    partial = json.loads((HERE / "incomplete.json").read_bytes())
    check(not partial["preflight"]["metrics_complete"], "incomplete startup")
    for name, span in (("interrupted", 11), ("usb_disconnect", 20), ("usb_disconnect_repeat", 28)):
        trial = partial[name]
        sample = trial["last_full_sample"]
        check(not trial["metrics_complete"] and trial["stock"], name)
        check(len(trial["minutes"]) == span and sample["t"] < 1800000, name)
        check(sample["rendered"] <= trial["last_browser_samples"][-1]["rendered"], name)
        check(trial["last_browser_samples"][-1]["age"] > 5000, name + " stalled")
        check(sample["rendered"] <= sample["framesDecoded"], name)
        print(name, "last full interval", sample["t"], "ms, received Mbps",
              round(.008 * sample["bytesReceived"] / sample["t"], 4))
        if "last_engine_stats" in trial:
            stats = trial["last_engine_stats"]
            check(stats["hardware_decoded"] + stats["cpu_decoded"] <= stats["input_frames"], name)
            check(stats["h264_frames"] <= trial["output_at_stop"], name)
            check(trial["usb_submit"] == -19, name)
    print(len(runs), "trials checked")


if __name__ == "__main__":
    sources()
    evidence()
