"""Validate incomplete runs independently. Never pool them with a full comparison."""
import gzip, hashlib, json
from pathlib import Path
import metrics

here=Path(__file__).resolve().parent

def read(name,sha):
    data=gzip.decompress((here/name).read_bytes())
    metrics.check(hashlib.sha256(data).hexdigest()==sha,"record hash")
    rows=list(map(json.loads,data.splitlines()))
    metrics.check(rows[-1]["kind"]=="restored" and all(rows[-1][x] for x in
                  ("stock","uvc30","onekvm_unchanged")),"missing restore")
    return rows

def incomplete(rows):
    try:
        metrics.summarize(rows)
    except ValueError:
        pass
    else:
        raise ValueError("incomplete run accepted")
    last=[r for r in rows if r["kind"]=="codec"][-1]
    start=max(i for i,r in enumerate(rows) if r["kind"]=="phase")
    timing=[x["hc"] for x in rows[start:] if x["kind"]=="codec" and x.get("hc")]
    return dict(final_ms=last["sample_ms"],encoded=last["h264_frames"],errors=last["encode_errors"],
                peak_ms=max(a[4] for a in timing)/1e6,mean_ms=sum(a[1] for a in timing)/sum(a[0] for a in timing)/1e6,
                restore=rows[-1])

def audit():
    a=read("initial.jsonl.gz","2c23add5efb61b9632db2443847804844f3bfc4fb7c97a1f6e9b111e49b13c1c")
    b=read("second.jsonl.gz","e8545e9b965de4f141f480547d2ec8156edd7721fad4cae1468ce3e8663cd19b")
    c=read("interrupted.jsonl.gz","31b1ad7bff0052e94e700eb1987dbbe901a2d341a858ee3abcaad762d4586930")
    i=next(i for i,r in enumerate(c) if r["kind"]=="phase" and r["smooth"]==1)
    return metrics.rounded(dict(startup=[incomplete(a),incomplete(b)],interrupted_baseline=metrics.arm(c[:i]),
                               interrupted_candidate=incomplete(c)))

if __name__=="__main__":
    print(json.dumps(audit(),indent=2,allow_nan=False))
