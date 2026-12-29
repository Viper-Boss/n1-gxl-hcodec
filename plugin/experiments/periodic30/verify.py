"""Offline verification. Creates a temporary source tree only."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[1]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def apply(tree, patch):
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-p1", "-"],
                   cwd=tree, input=(HERE / patch).read_bytes().replace(b"\r\n", b"\n"), check=True)


def source():
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ("instrumented", "standalone"):
            out = Path(tmp) / mode
            subprocess.run([sys.executable, "-IB", str(PLUGIN / "profile/apply.py"), str(out)], check=True)
            wrapper = out / "venc-h264/venc_v4l2.c"
            if mode == "standalone":
                apply(out, "standalone.patch")
                check("idr && (forced || n1_stream_fps == 30)" in wrapper.read_text(encoding="utf8"), mode)
                continue
            for name, expected in (
                ("01-observe.patch", "5aa2e0d5eef808753dc491660e7830c45186818dd0770a89e700b75ee311cd59"),
                ("02-protect.patch", "ba95b3cd7c597f038faa087d9ff4c6afa839eba6731c40127b9da8f30e6286ce"),
            ):
                apply(out, name)
                check(hashlib.sha256(wrapper.read_bytes()).hexdigest() == expected, name)
                check(hashlib.sha256(wrapper.with_name("encoder.c").read_bytes()).hexdigest() ==
                      "00a840ab627113ec11a2e98fccab46442235d0f995c77a52d6bacf87fa0b37ed", "encoder.c")
        for profile in (False, True):
            for rate in (0, 30, 60):
                for age in (0, 1, 119, 120, 240):
                    for force in (False, True):
                        idr = not age or force or age >= 4 * rate
                        periodic = profile and rate == 30 and age and not force and idr
                        active = bool(profile and age and idr)
                        observed = active and (force or bool(periodic))
                        standalone = active and (force or rate == 30)
                        check(observed == standalone, "protection mismatch")
                        check((observed != (active and force)) == bool(periodic), "unexpected policy delta")
    print("Source checks passed")


def values(event):
    return dict(field.split("=", 1) for field in event.split()[2:])


def evidence():
    from statistics import mean
    runs = json.loads((HERE / "runs.json").read_text(encoding="utf8"))
    for case, pair in runs.items():
        for arm, entry in pair.items():
            back = entry["rollback"]
            r = entry["run"]
            st = r["stats"]
            check(back["stock"] and back["unchanged"] and not back["unexpected"], "rollback")
            check(entry["before"]["cma"]["fail"] == back["cma"]["fail"], "CMA failure")
            check(r["out_count"] == st["h264_frames"] and st["input_frames"] == r["in_count"], "counts")
            if case in ("q55_natural", "q55_refresh"):
                seq = "120" if case == "q55_natural" else "165"
                key, = [values(x) for x in r["events"] if "periodic=1" in x]
                check((key["seq"], key["age"], key["forced"]) == (seq, "120", "0"), "GOP")
                if arm == "observe":
                    reset = next(values(x) for x in r["events"] if "reset " in x)
                    check((key["qp"], key["ret"], key["stalled"]) == ("34", "-5", "1"), "fault")
                    check(reset["status"] == "5" and reset["wait"] == "0" and
                          0 < int(reset["bytes"]) == 65085 < int(reset["limit"]), "reset snapshot")
                else:
                    check((key["qp"], key["ret"], key["retry"]) == ("40", "0", "0"), "candidate")
                    check(not st["encode_errors"] and not any("reset " in x for x in r["events"]), "retry")
            if case != "live":
                continue
            camera = r["camera"]
            check(st["h264_frames"] == camera["uvc_frames"] == st["input_frames"] == 1200, "live count")
            check(not (camera["sequence_gaps"] or camera["invalid"] or st["encode_errors"]), "capture")
            check(len(r["events"]) == 11 and all("ret=0 " in x and "retry=0" in x
                                                for x in r["events"]), "live errors")
            qp = "34" if arm == "observe" else "40"
            check(sum("periodic=1" in x and values(x)["qp"] == qp for x in r["events"]) == 9, "key QP")
            check([x["seq"] for x in entry["samples"]] == [0, 45, 165, 285], "sample positions")
            ms = st["sample_ms"]
            print(arm, "fps %.3f, Mbps %.4f, P95 %.3f ms, CPU %.2f%%, minimum CMA %d KiB" %
                  (1000 * st["h264_frames"] / ms, 0.008 * st["h264_bytes"] / ms,
                   r["p95_ms"], r["cpu"], r["cma_min"]))
            for group, subset in (("periodic", [0]), ("following", [1, 2, 3])):
                scores = [s["quality"][i] for s in entry["samples"][2:] for i in subset]
                print(group, "Y-PSNR %.3f, Y-SSIM %.6f, edge %.3f" % tuple(map(mean, zip(*scores))))
    print("Evidence checks passed")


if __name__ == "__main__":
    source()
    evidence()
