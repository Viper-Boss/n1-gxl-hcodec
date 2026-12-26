"""Validate an entire synthetic ABA run and emit per-phase and pooled metrics."""
import collections
import json
import math
import statistics
import sys
from pathlib import Path

N = 1920 * 1080
SCENES = ("desktop", "scene-q55")
CASES = (("V", False), ("VC", False), ("VC", True))


def check(ok, context):
    if not ok:
        raise ValueError(context)


def summarize(rows):
    check(len(rows) == 46 and rows[-1]["kind"] == "restored" and rows[-1]["stock"]
          and rows[-1]["onekvm_unchanged"] and not rows[-1]["warnings"], "incomplete run")
    checks = {}
    groups = collections.defaultdict(list)
    controls = {}
    check(0 < rows[-1]["seconds"] < 180, "trial duration")
    check(all(0 < r["temp_mc"] < 70000 for r in rows if "temp_mc" in r), "temperature")
    index = 0
    for phase, mode in enumerate((0, 3, 0)):
        def take(kind, scene=None):
            nonlocal index
            r = rows[index]
            index += 1
            check((r["phase"], r["mode"], r["kind"], r.get("scene")) ==
                  (phase, mode, kind, scene), "incorrect sequence")
            return r

        for scene in SCENES:
            r = take("quality", scene)
            q = r["quality"]
            check(len(r["planes"]) == 3 and [v[0] for v in r["planes"]] == [135324, 33108, 33108], "samples")
            if not phase:
                controls[scene] = r
            base = controls[scene]
            check(q["raw_ref"] == base["quality"]["raw_ref"], "CPU reference drift")
            if phase == 2:
                check(q == base["quality"] and r["planes"] == base["planes"], "controls differ")
            report = {"sample_mae": [round(s/n, 5) for n, s in r["planes"]]}
            for name, (absolute, bias, sq, ssim) in q.items():
                check(0 <= abs(bias) <= absolute <= N*255 and 0 < sq <= N*255**2 and -1 <= ssim <= 1, "quality")
                report[name] = dict(mae=round(absolute/N, 5), bias=round(bias/N, 5),
                                    psnr=round(10*math.log10(255**2*N/sq), 5), ssim=round(ssim, 7))
            checks[f"{scene}/{phase}"] = report
        for scene in SCENES:
            for rep, order in enumerate((CASES, CASES[::-1])):
                for pattern, match in order:
                    r = take("encode", scene)
                    check((r["pattern"], r["match"], r["repeat"]) == (pattern, match, rep), "bad order")
                    for k in ("total", "wait", "submit", "size", "cmd_irq", "qp"):
                        check(len(r[k]) == 48, "bad count")
                    check(all(0 < s+w <= t and size > 0 for t, s, w, size in
                              zip(r["total"], r["submit"], r["wait"], r["size"])), "times")
                    check(sum(x is not None for x in r["cmd_irq"]) >= 46, "probe pairs")
                    key = f"{scene}/{pattern}{'+fixed' if match else ''}"
                    groups[f"{key}/{phase}"].append(r)
                    if mode == 0:
                        groups[f"{key}/pooled"].append(r)
        end = take("end_phase")
        check(0 < end["seconds"] < rows[-1]["seconds"], "phase time")
    out = {}
    for key, runs in sorted(groups.items()):
        def flat(k):
            return [x for r in runs for x in r[k] if x is not None]
        times = sorted(flat("total"))
        n = len(times)
        def ms(k):
            return round(statistics.mean(flat(k))/1e6, 5)
        out[key] = dict(frames=n, mean_ms=ms("total"),
                        p95_ms=round(times[math.ceil(n*.95)-1]/1e6, 5),
                        within_60fps=sum(t*60 <= 10**9 for t in times),
                        submit_ms=ms("submit"), wait_ms=ms("wait"),
                        irq_ms=ms("cmd_irq"), paired=len(flat("cmd_irq")),
                        qp=round(statistics.mean(flat("qp")), 3),
                        bytes=round(statistics.mean(flat("size")), 3))
        if "/VC" in key:
            # Each sequence starts with V. Eight warm-up frames preserve parity.
            for i, label in enumerate(("vdec_ms", "cpu_source_ms")):
                out[key][label] = round(statistics.mean(flat("total")[i::2])/1e6, 5)
    deltas = {}
    for scene in SCENES:
        ref, trial = (checks[f"{scene}/{i}"] for i in (0, 1))
        deltas[scene] = dict(
            y_psnr_db=round(trial["v_ref"]["psnr"] - ref["v_ref"]["psnr"], 4),
            y_ssim=round(trial["v_ref"]["ssim"] - ref["v_ref"]["ssim"], 6),
            decoder_mae_pct=round(100*(trial["raw_v"]["mae"]/ref["raw_v"]["mae"]-1), 2),
        )
        for before, after in (("V", "V"), ("VC", "VC"), ("VC+fixed", "VC+fixed"), ("VC+fixed", "VC")):
            x = out[f"{scene}/{before}/pooled"]
            y = out[f"{scene}/{after}/1"]
            deltas[scene][f"{before} to {after}"] = dict(
                mean_ms=round(y["mean_ms"] - x["mean_ms"], 4),
                time_pct=round(100*(y["mean_ms"]/x["mean_ms"]-1), 2),
                bytes_pct=round(100*(y["bytes"]/x["bytes"]-1), 2))
    return dict(phase_to_mode=[0, 3, 0], pooled_phases=[0, 2], deltas=deltas,
                quality=checks, encodes=out, restored=rows[-1])


if __name__ == "__main__":
    print(json.dumps(summarize([json.loads(s) for s in Path(sys.argv[1]).read_text().splitlines()]),
                     ensure_ascii=False, indent=2))
