"""Recompute the live PSCALE comparison from numeric metadata only."""
from pathlib import Path
import gzip
import json
import math
import sys
from statistics import mean, median

def check(ok,msg):
    if not ok: raise ValueError(msg)

def p95(xs):
    return sorted(xs)[math.ceil(len(xs)*.95)-1]

def ms(seq):
    return mean(seq)/1e6

def frame_stats(frames):
    if not frames:return None
    pairs=[x for x in frames if x[11] is not None]
    t=[r[5] for r in frames]
    out=dict(count=len(t),mean_ms=ms(t),p95_ms=p95(t)/1e6,p99_ms=sorted(t)[math.ceil(len(t)*.99)-1]/1e6,
             above=sum(v*60>1e9 for v in t),
             submit_ms=ms(r[6] for r in frames),wait_ms=ms(r[8] for r in frames),
             jpeg=mean(r[3] for r in frames),h264=mean(r[2] for r in frames),paired=len(pairs))
    if pairs:
        out.update(core_entry_ms=ms(r[9] for r in pairs),prep_ms=ms(r[10] for r in pairs),
                   command_irq_ms=ms(r[11] for r in pairs),irq_return_ms=ms(r[12] for r in pairs),
                   remaining_ms=ms(r[5]-sum(r[9:13]) for r in pairs),
                   qp=mean(r[13] for r in pairs),hw_over=sum(r[11]*60>1e9 for r in pairs))
    return out

def arm(rows):
    def group(k): return [r for r in rows if r["kind"]==k]
    head=group("start")[0]
    end=group("end")[0]
    last=group("codec")[-1]
    frames=[f for r in group("frames") for f in r["batch"]]
    check(len(frames)==last["h264_frames"] and sum(f[2] for f in frames)==last["h264_bytes"], "packet count")
    check(all(len(f)==14 and f[0] in ("C","V") and f[1] in (0,1) and 0<f[6]+f[8]<=f[5] for f in frames),"frame data")
    check(all(a[4]<b[4] for a,b in zip(frames,frames[1:])),"timestamp order")
    check(last["input_frames"]==end["uvc_frames"],"camera counter")
    drops={k:last[k] for k in ("mailbox_drops","scheduler_drops","decode_drops","ready_drops","encode_errors")}
    check(sum(drops.values())+len(frames)==end["uvc_frames"],"drops do not reconcile")
    check(last["cpu_decoded"]>0 and last["hardware_decoded"]>0, "hybrid path inactive")
    corrections=[x["cpu"] for x in group("codec") if x["cpu"]]
    check(bool(corrections)==(head["level"]=="edge4"),"correction setting")
    cpu_fix=sum(a[1] for a in corrections)/max(1,sum(a[0] for a in corrections))/1e6
    local=[x["local"] for x in group("codec") if x["local"]]
    check(sum(a[0] for a in local)==len(frames),"local latency samples")
    seconds=end["uvc_span_ns"]/1e9
    capture=dict(frames=end["uvc_frames"],seconds=seconds,fps=(end["uvc_frames"]-1)/seconds,
        bad=end["invalid"],gaps=end["sequence_gaps"],jpeg_bytes=last["input_bytes"]/end["uvc_frames"],
        input_mbps=last["input_bytes"]*8/seconds/1e6,encoded=len(frames),
        local_ms=sum(a[1] for a in local)/len(frames)/1e6,
        cpu_thread_ms=last["cpu_time_us"]/last["cpu_decoded"]/1000,
        encoded_fps=len(frames)/seconds,encoded_mbps=last["h264_bytes"]*8/seconds/1e6,
        rtp_queue_drops=last["rtp_queue_drops"],drop_pct=100*sum(drops.values())/end["uvc_frames"],
        vdec=last["hardware_decoded"],cpu=last["cpu_decoded"],workers=last["cpu_worker_frames"],
        vdec_ms=last["hardware_decode_us"]/last["hardware_decoded"]/1000,
        cpu_ms=last["cpu_decode_us"]/last["cpu_decoded"]/1000,correction_thread_ms=cpu_fix,**drops)
    b=[r for r in group("browser") if r.get("pictures") and "framesDecoded" in r]
    check(len(b)>2 and all(r["connected"] and r["h264"] and (r["frameWidth"],r["frameHeight"])==(1920,1080) for r in b),"browser")
    def diff(k):return b[-1][k]-b[0][k]
    dt=diff("t")/1000
    path=[r for r in group("browser") if "path" in r]
    q=[r["q"] for r in path if r.get("q") and r["skew"]<=1]
    check(len(q)>0,"no quality pairs")
    mae,mse,ssim,edges,err,src,dst=map(sum,zip(*q))
    n=130560*len(q)
    latency=[r["path"] for r in path]
    psnrs=[10*math.log10(65025*130560/a[1]) for a in q]
    browser=dict(chrome=b[-1]["chrome"],dt=dt,received=diff("framesReceived")/dt,decoded=diff("framesDecoded")/dt,
        presented=diff("rendered")/dt,presented_count=diff("rendered"),mbps=8*diff("bytesReceived")/dt/1e6,
        jitter_ms=1000*diff("jitterBufferDelay")/diff("jitterBufferEmittedCount"),
        decode_ms=1000*diff("totalDecodeTime")/diff("framesDecoded"),
        latency_samples=len(path),p50_ms=median(latency),p95_ms=p95(latency),sync_half_ms=median(r["half"] for r in path),
        quality_samples=len(q),psnr=10*math.log10(65025*n/mse),median_psnr=median(psnrs),
        lag_ms=median(r["lag"] for r in path if r.get("lag") is not None),ssim=ssim/len(q),mae=mae/n,
        edge_mae=err/edges if edges else None,edge_ratio=dst/src if src else None,
        **{k:b[-1].get(k) for k in ("framesDropped","packetsLost","freezeCount","nackCount","keyFramesDecoded")})
    hosts=group("host")
    def delta(k):return hosts[-1][k]-hosts[0][k]
    host=dict(cpu_pct=100*(delta("camTicks")+delta("engineTicks"))/head["hz"]/delta("t"),
        system_pct=100*(1-delta("idle")/delta("total")),
        rss_mib=mean(r["rss"] for r in hosts[1:])/1024,rss_peak=max(r["rss"] for r in hosts)/1024,
        cma_min=min(r["CmaFree"] for r in hosts)/1024, ram_min=min(r["MemAvailable"] for r in hosts)/1024,
        start_c=hosts[0]["temp"]/1000,max_c=max(r["temp"] for r in hosts)/1000)
    p=[f for f in frames if not f[1]]
    groups={"all":frames,"I":[f for f in frames if f[1]],"P":p,
            "lateP":[r for r in p if r[5]*60>1e9],"onTimeP":[r for r in p if r[5]*60<=1e9],
            "hardwareP":[r for r in p if r[0]=="V"],"cpuP":[r for r in p if r[0]=="C"],
            "switchP":[r for a,r in zip(frames,frames[1:]) if a[0]!=r[0] and not r[1]],
            "sameP":[r for a,r in zip(frames,frames[1:]) if a[0]==r[0] and not r[1]]}
    for low,high in [(0,200000),(200000,240000),(240000,270000),(270000,10**7)]:
        groups[f"jpeg_{low}"]=[r for r in p if low<=r[3]<high]
    for low,high in [(0,8000),(8000,16000),(16000,10**7)]:
        groups[f"bytes_{low}"]=[r for r in p if low<=r[2]<high]
    keys=[i for i,f in enumerate(frames) if f[1]]
    check(keys==list(range(0,len(frames),60)), "unexpected GOP")
    check(all(all(x is not None for x in f[9:]) and sum(f[9:13])<=f[5]
              for f in frames[1:]),"incomplete trace")
    # Exclude the different initialization pair. Keep the last partial GOP.
    first=[frames[i+1] for i in keys[1:] if i+1<len(frames)]
    ordinary=[f for i,f in enumerate(frames) if i%60>=2]
    groups.update(periodicIDR=frames[60::60],postIDR=first,ordinary=ordinary,
                  heavyPost=[f for f in first if f[3]>=270000],
                  heavyOrdinary=[f for f in ordinary if f[3]>=270000],
                  postV=[f for f in first if f[0]=="V"],postC=[f for f in first if f[0]=="C"],
                  otherLate=[f for f in ordinary if f[5]*60>1e9 and f[11]*60<=1e9])
    capture["post_mbps"]=sum(f[2] for f in first)*8/seconds/1e6
    capture["post_pct"]=100*sum(f[2] for f in first)/last["h264_bytes"]
    return dict(capture=capture,browser=browser,host=host,encoding={k:frame_stats(v) for k,v in groups.items()})

def rounded(obj):
    if isinstance(obj,float):return round(obj,5)
    if isinstance(obj,dict):return {k:rounded(v) for k,v in obj.items()}
    return obj

def summarize(rows):
    check(rows[-1]["kind"]=="restored" and all(rows[-1][k] for k in ("stock","uvc30","onekvm_unchanged")),"restore")
    starts=[i for i,r in enumerate(rows) if r["kind"]=="phase"]
    check([(rows[i]["mode"],rows[i]["level"]) for i in starts]==[(0,"edge4"),(3,"0")],"arms")
    check([r["mode"] for r in rows if r["kind"]=="complete"]==[0,3],"incomplete")
    check([r["level"] for r in rows if r["kind"]=="start"]==["edge4","0"],"levels")
    return rounded({"baseline":arm(rows[starts[0]:starts[1]]),"candidate":arm(rows[starts[1]:]),"restore":rows[-1]})

if __name__=="__main__":
    p=Path(sys.argv[1])
    with (gzip.open if p.suffix==".gz" else open)(p,"rt") as f:
        print(json.dumps(summarize([json.loads(line) for line in f]),indent=2,allow_nan=False))
