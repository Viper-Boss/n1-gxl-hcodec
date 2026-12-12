"""Analyze observed HCODEC waits by frame type and bound the planar P-QP.

The driver source is original/venc_v4l2.c in n1-compact-cma-1212.
This is *not* a measurement of the firmware's effective quantizer. It
models the host driver's requested quantizer under the benchmark settings.
The missing four warmup frames in every phase are bounded from zero to
the driver's maximum CAPTURE payload size (1 MiB), not imputed.
"""
from math import ceil
from pathlib import Path
from statistics import mean, median
import argparse
import json


MAX_PACKET = 1024 * 1024
WARMUP = 4
MEASURED = 64
WINDOW = 8
GOP = 30
FPS = (30, 60)
PHASES = ("idle-before", "vdec-active", "idle-after")


def p_step(pct):
    """Integer half-QP adjustment after the clamp to [-8, 12]."""
    if pct >= 250:
        return 12
    if pct >= 170:
        return 10
    if pct > 115:
        return 4
    if pct < 50:
        return -8
    if pct < 87:
        return -4
    return 0


def clamp_qp2(qp):
    return max(20, min(102, qp))


def latency(frames):
    if not frames:
        raise ValueError("no frames for latency report")
    waits = sorted(f["wait_us"] / 1000 for f in frames)
    totals = sorted(f["total_us"] / 1000 for f in frames)
    return {
        "frames": len(frames),
        "wait_median_ms": round(median(waits), 3),
        "wait_p95_ms": round(waits[ceil(len(waits) * .95) - 1], 3),
        "wait_mean_ms": round(mean(waits), 3),
        "total_median_ms": round(median(totals), 3),
        "total_p95_ms": round(totals[ceil(len(totals) * .95) - 1], 3),
        "total_mean_ms": round(mean(totals), 3),
        "packet_bytes_mean": round(mean(f["bytes"] for f in frames), 1),
    }


def analyze(report):
    if report["fps"] not in FPS or report["kbps"] != 3000 or report["gop"] != GOP:
        raise ValueError("not the verified planar benchmark configuration")
    if report["warmup_frames"] != WARMUP or report["phase_frames"] != MEASURED:
        raise ValueError("unexpected frame counts")
    target = (report["kbps"] * 1000 // (8 * report["fps"])) * GOP // (GOP + 3)
    lower_qp2 = upper_qp2 = 56  # P_FRAME_QP control default 28
    windows, observed = [], []
    count = min_bytes = max_bytes = 0
    for phase in PHASES:
        frames = report["phases"].get(phase)
        if not frames or len(frames) != MEASURED:
            raise ValueError("missing phase")
        for slot in range(WARMUP + MEASURED):
            key = slot % GOP == 0
            frame = frames[slot - WARMUP] if slot >= WARMUP else None
            if frame is not None:
                if frame["key"] != int(key) or not (4 <= frame["bytes"] <= MAX_PACKET):
                    raise ValueError("unexpected frame type or packet size")
                frame = dict(frame, phase=phase, slot=slot)
                observed.append(frame)
            if key:
                # Planar IDR has its own state and cannot update the P-QP.
                continue
            if frame is not None:
                frame["requested_p_qp_min"] = (lower_qp2 + 1) // 2
                frame["requested_p_qp_max"] = (upper_qp2 + 1) // 2
            count += 1
            if frame is None:
                max_bytes += MAX_PACKET
            else:
                min_bytes += frame["bytes"]
                max_bytes += frame["bytes"]
            if count == WINDOW:
                pct_min, pct_max = (x * 100 // (target * WINDOW) for x in (min_bytes, max_bytes))
                lower_qp2 = clamp_qp2(lower_qp2 + p_step(pct_min))
                upper_qp2 = clamp_qp2(upper_qp2 + p_step(pct_max))
                windows.append({"phase": phase, "last_slot": slot,
                                "rate_target_bytes": target * WINDOW,
                                "overshoot_pct_bounds": [pct_min, pct_max],
                                "next_requested_p_qp_bounds": [(lower_qp2 + 1) // 2,
                                                               (upper_qp2 + 1) // 2]})
                count = min_bytes = max_bytes = 0

    saturated = [f for f in observed if f.get("requested_p_qp_min") == 51]
    keyframes = [f for f in observed if f["key"]]
    predicted_saturation = {
        "measured_p_frames_at_driver_qp_ceiling": len(saturated),
        "initial_p_qp": 28,
        "ceiling": 51,
        "first_certain_saturation": ({"phase": saturated[0]["phase"], "slot": saturated[0]["slot"]}
                                     if saturated else None),
        "windows": windows,
    }
    by_phase = {
        phase: {"idr": latency([f for f in observed if f["phase"] == phase and f["key"]]),
                "p": latency([f for f in observed if f["phase"] == phase and not f["key"]])}
        for phase in PHASES
    }
    return {"fps_setting": report["fps"], "p_target_bytes_per_frame": target,
            "measured_idr": latency(keyframes),
            "measured_p": latency([f for f in observed if not f["key"]]),
            "measured_p_at_predicted_ceiling": latency(saturated) if saturated else None,
            "by_phase": by_phase, "model": predicted_saturation}


def from_lines(lines):
    records = {}
    current = None
    restored = False
    for line in lines:
        if line == "BENCH_BASELINE_RESTORED":
            restored = True
        if not line.startswith("{"):
            continue
        row = json.loads(line)
        if "fps" in row:
            if row["fps"] in records:
                raise ValueError("duplicate settings")
            current = dict(row, phases={})
            records[row["fps"]] = current
        elif "phase" in row:
            if current is None or row["phase"] in current["phases"]:
                raise ValueError("duplicate or misplaced phase")
            current["phases"][row["phase"]] = row["frames"]
    if not restored or set(records) != set(FPS):
        raise ValueError("incomplete diagnostic")
    return {fps: analyze(records[fps]) for fps in FPS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    args = parser.parse_args()
    print(json.dumps(from_lines(args.records.read_text(encoding="utf-8").splitlines()), indent=2))
