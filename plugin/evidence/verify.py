"""Check counter identities and reproduce the report with the Python standard library."""
import json
import math
from pathlib import Path
import statistics

HERE = Path(__file__).resolve().parent
NAMES = ("cpu30", "vdec30", "plus30", "mixed60", "plus60", "early", "wait", "reserve")
MODES = {"S": ("software", 30), "H": ("hardware", 30), "P": ("hardware", 30),
         "M": ("hybrid", 60), "T": ("hybrid", 60)}


def check(value, label):
    if not value:
        raise ValueError(label)


def measure(label, row):
    s, b, q = row["run"], row["viewer"], row["quality"]
    fps = s["capture"]["fps"]
    point = s["mode_code"]
    check(MODES[point] == (s["mode"], fps) and s["tuned"] == (point in "PT"), label)
    check((s["capture"]["width"], s["capture"]["height"]) == (1920, 1080), "geometry")
    check(not s["direct"] and s["target_kbps"] == 3000, "profile")
    check(s["frames"] == s["p_frames"] + s["idr_frames"], "frame count")
    check(s["p_frames"] == s["p_hw"] + s["p_cpu"], "origins")
    check(0 <= s["p1_late"] <= s["p1_frames"] <= s["p_frames"], "P1")
    check(0 <= s["p1_late"] <= s["p_late"] <= s["p_frames"], "deadlines")
    check(0 <= s["p1_frames"] - s["p1_late"] <= s["p_frames"] - s["p_late"], "P1 on time")
    check((s["p_late"] > 0) == (s["p_max_us"] * fps > 1_000_000), "threshold")
    check(s["p95_upper_us"] <= s["p99_upper_us"] <= s["p_max_us"] + 10, "P distribution")
    check(sum(s["drop_stages"].values()) == s["drops"], "drop sum")
    check(s["held"] >= s["resumed"], "admission pairs")
    worst = s["p_worst_window"]
    check(worst["p_max_us"] == s["p_max_us"] and worst["fps"] == fps, "slow window")
    check(sum(worst[k] for k in ("submit_us", "capture_us", "output_us", "finish_us"))
          <= s["p_max_us"] + 4, "overlapping clock")
    if "ingest_frames" in s:
        check(s["ingest_frames"] == s["frames"], "ingress")
        check(s["out_of_order"] + s["replaced"] == s["drop_stages"]["ready_drops"], "ready")
        check(worst["qbuf_us"] <= worst["submit_us"] and
              worst["poll_us"] + worst["capture_dq_us"] <= worst["capture_us"] + 2, "nested times")
    check(s["lease"] == "restored" and s["errors"] == s["rtp_drops"] == s["rtp_timeouts"] == 0,
          "runtime checks")
    check(row["checks"] == dict(stock=True, uvc30=True, onekvm_unchanged=True,
                                 cma_fail=0, warnings=0), "handback")
    rate = 1000 * s["frames"] / s["elapsed_ms"]
    # The controller exports average rate and elapsed ms. Reconstruct whole
    # payload bytes and round-trip the result as a consistency check only.
    mbps = .008 * s["h264_bytes"] / s["elapsed_ms"]
    check(math.isclose(rate, s["mean_fps"]) and math.isclose(mbps, s["mean_mbps"]), "rate")
    check(b["elapsed_ms"] > 0 and b["decoded"] and b["emitted"], "missing browser samples")
    check(b["dropped"] == b["lost"] == b["freezes"] == 0, "browser events")
    result = dict(fps=rate, mbps=mbps, peak=s["peak_mbps"], p_late=s["p_late"], p_total=s["p_frames"],
                  p95_ms=s["p95_upper_us"] / 1000, p99_ms=s["p99_upper_us"] / 1000,
                  max_ms=s["p_max_us"] / 1000, cma_mib=s["cma_min_bytes"] / 1048576,
                  on_time_pct=100 * (1-s["p_late"]/s["p_frames"]),
                  video_mbps=.008*b["bytes"]/b["elapsed_ms"],
                  decode_ms=1000*b["decode"]/b["decoded"], jitter_ms=1000*b["jitter"]/b["emitted"])
    result.update({key: 1000*b[key]/b["elapsed_ms"] for key in ("received", "decoded", "rendered")})
    for name, expected in (("y", 16), ("canvas", 6)):
        samples = q[name]
        check(len(samples) == expected, "quality sample count")
        check(all(0 <= x["ref"] < 12 and 0 < x["sse"] <= 65025*130560 and
                  -1 <= x["ssim"] <= 1 for x in samples), "quality observations")
        result[name + "_psnr"] = statistics.mean(10*math.log10(65025*130560/x["sse"]) for x in samples)
        result[name + "_edge"] = 100 * statistics.mean(x["contrast"] for x in samples) / 531619
        result[name + "_ssim"] = statistics.mean(x["ssim"] for x in samples)
    result["top_hits"] = sum(x["top_bright_pixels"] for x in q["canvas"])
    return result


def main():
    data = json.loads((HERE / "measurements.json").read_text(encoding="utf-8"))
    check(set(data) == set(NAMES), "series")
    print("Profile    TX fps   RX fps  Display   Mbps   Peak    Late / P    P95    Max   Y dB   SSIM   Edge%  CMA MiB")
    for name in NAMES:
        d = measure(name, data[name])
        print(("{:<9} {fps:7.3f} {received:8.3f} {rendered:8.3f} {mbps:6.3f} {peak:6.3f} "
               "{p_late:6}/{p_total:4} {p95_ms:6.2f} {max_ms:6.3f} {y_psnr:6.2f} {y_ssim:6.3f} "
               "{y_edge:7.2f} {cma_mib:8.2f}").format(name, **d))


if __name__ == "__main__":
    main()
