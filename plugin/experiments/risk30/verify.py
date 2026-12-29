"""Offline source and evidence checks. Does not install or load modules."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tarfile

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "periodic30"
PLUGIN = HERE.parents[1]
MASK = dict(A=0, B=1, C=2, D=4, E=7)


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def apply(root, patch):
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-p1", "-"],
                   input=patch.read_bytes().replace(b"\r\n", b"\n"), cwd=root, check=True)


def sources():
    fixtures = PLUGIN.parent / "docs/n1-codec/hcodec-adaptive-bench.tar.gz"
    with tarfile.open(fixtures) as archive:
        for name, expected in [
            ("desktop.jpg", "6ef1c89781afaa02855777347e35a2ab4c7127bd1e4b971a9ca83fb60b88b588"),
            ("scene-q55.jpg", "702f3de6a7d64761bfe7e1500687d1f72d1cc21eeeae3511c3840f21eb1067a8"),
        ]:
            data = archive.extractfile("fixtures/" + name).read(1048576)
            require(hashlib.sha256(data).hexdigest() == expected, name)
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "candidate"
        subprocess.run([sys.executable, "-IB", PLUGIN / "profile/apply.py", tree], check=True)
        for patch in [PREV / "01-observe.patch", PREV / "02-protect.patch", HERE / "hcodec.patch"]:
            apply(tree, patch)
        for line in (HERE / "source.sha256").read_text().splitlines():
            digest, name = line.split()
            require(hashlib.sha256((tree / name).read_bytes()).hexdigest() == digest, name)
        copy = tree / "plugin/engine/src"
        copy.mkdir(parents=True)
        for name in ["parallel.rs", "mjpeg_h264_dmabuf.rs", "main.rs"]:
            original = HERE.parent / "engine-baseline" / name
            (copy / name).write_bytes(original.read_bytes().replace(b"\r\n", b"\n"))
        apply(tree, HERE / "engine.patch")
        apply(tree, PREV / "measurement-only.patch")
        for line in (HERE / "engine.sha256").read_text().splitlines():
            digest, name = line.split()
            require(hashlib.sha256((tree / name).read_bytes()).hexdigest() == digest, name)
        c = (tree / "venc-h264/encoder.c").read_text(encoding="utf8")
        layout = {k: int(v, 0) for k, v in re.findall(r"#define PLANAR_(\w+) (0x[0-9a-f]+)", c)}
        require(layout["DUMP_START"] == 0xf00000 + 0x100000, "bitstream end")
        require(layout["DUMP_SIZE"] >= 120 * 68 * 80, "dump capacity")
        require(layout["DUMP_START"] + layout["DUMP_SIZE"] <= layout["CBR_START"], "overlap")
        require(layout["TRIM_SIZE"] - layout["CBR_START"] - layout["CBR_SIZE"] == 56 * 1024, "tail")
        require(layout["CMA_SIZE"] - layout["TRIM_SIZE"] == 256 * 1024, "saving")
    print("Verified driver and engine patch series and memory bounds")
def check_run(arm, mode, sample):
    run = sample["run"]
    before, after = sample["before"], sample["after"]
    require(before["arm"] == run["arm"] == arm and before["mode"] == run["mode"] == mode, "arm")
    require(after["stock"] and after["unchanged"] and not after["unexpected"], "rollback")
    require(after["cma"]["fail"] == before["cma"]["fail"], "CMA failure")
    extent = 0x10c0000 if MASK[arm] & 4 else 0x1100000
    pair = [f"n1pool {op} bytes={extent}" for op in ("alloc", "free")]
    require(after["pool"] and after["pool"] == pair * (len(after["pool"]) // 2), "DMA release")
    stats = run["stats"]
    require(run["in_count"] == stats["input_frames"] and run["out_count"] == stats["h264_frames"], "counts")
    require(round(stats["h264_frames"] * 1000 / stats["sample_ms"], 4) == run["full_fps"], "fps")
    require(round(stats["h264_bytes"] * .008 / stats["sample_ms"], 5) == run["full_mbps"], "bitrate")
    frames = []
    for event in run["events"]:
        if event.startswith("n1gop reset "):
            require("wait=0 " in event and "status=5 " in event and "stalled=1" in event, "unexpected reset")
            continue
        f = {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)", event)}
        first = f["age"] == 0
        periodic = bool(f["age"] and not f["forced"] and f["idr"])
        require(f["periodic"] == int(periodic), "GOP type")
        adapt = (first and MASK[arm] & 2) or (periodic and MASK[arm] & 1)
        require(f["adapt"] == int(bool(adapt)), "flag")
        target = 38 if first else 40
        if adapt:
            target = 34 if 4 <= f["jpeg"] < 307200 else 40
        if f["retry"]:
            require(frames and frames[-1]["stalled"] and frames[-1]["ret"] == -5 and
                    frames[-1]["seq"] == f["seq"] and not frames[-1]["retry"] and
                    frames[-1]["jpeg"] == f["jpeg"], "retry without preceding stall")
            target = 44
        require(f["qp"] == target and f["jpeg"] > 0, "unexpected QP or missing hint")
        require(f["ret"] in (0, -5), "unexpected return")
        frames.append(f)
    failures = sum(f["ret"] != 0 for f in frames)
    require(failures == sum("reset " in s for s in run["events"]), "failure accounting")
    require(len([f for f in frames if not f["ret"]]) == len(run["key_index"]), "key count")
    require(all(s["seq"] in run["key_index"] for s in sample["samples"]), "quality index")
    if mode == "live":
        require(run["camera"]["uvc_frames"] == run["in_count"] and
                not run["camera"]["invalid"] and run["camera"]["sequence_gaps"] == int(arm == "B"), "capture")
    if mode == "mix":
        require([f["jpeg"] for f in frames] == [206031, 206031, 206031, 315597], "mixed input")
    if mode == "cold":
        require(all(f["jpeg"] == 315597 for f in frames), "cold input")
    print(mode, arm, run["out_count"], run["full_fps"], run["full_mbps"], "first errors", failures,
          "retries", sum(f["retry"] for f in frames), "QP", [f["qp"] for f in frames])


def evidence():
    runs = json.loads((HERE / "runs.json").read_text(encoding="utf8"))
    for mode in ("mix", "cold", "live"):
        for arm in MASK:
            check_run(arm, mode, runs[mode][arm])
    for arm in ("A", "E"):
        sample = runs["letters"][arm]
        check_run(arm, "letters", sample)
        require([p["seq"] for p in sample["samples"]] == [0, 45, 165], "text samples")
        for p in sample["samples"]:
            require(len(p["text"]) == 4 and all(v[2] > 0 for v in p["text"]), "text edges")
    for i in range(1, 6):
        case = f"boot{i}"
        check_run("E", case, runs[case]["E"])
    joint = [trial["E"] for trial in runs.values()]
    require(len(joint) == 9 and sum(t["run"]["out_count"] for t in joint) == 2037, "E output")
    attempts = [line for t in joint for line in t["run"]["events"]]
    require(len(attempts) == 25 and all("ret=0 " in line and "retry=0 " in line
                                        for line in attempts), "E attempts")
    require(all(t["run"]["stats"]["encode_errors"] == 0 for t in joint), "E errors")
    for arm in ("A", "E"):
        require(all(point[2] == 91051 for sample in runs["letters"][arm]["samples"]
                    for point in sample["text"]), "edge mask")
    print("Evidence checks passed")


if __name__ == "__main__":
    sources()
    evidence()
