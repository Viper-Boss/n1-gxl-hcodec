"""Recompute the P1 motion/partition/skip comparison from numeric metadata only."""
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
    out=dict(count=len(t),min_ms=min(t)/1e6,mean_ms=ms(t),median_ms=median(t)/1e6,p95_ms=p95(t)/1e6,p99_ms=sorted(t)[math.ceil(len(t)*.99)-1]/1e6,
             max_ms=max(t)/1e6, above=sum(v*60>1e9 for v in t),
             submit_ms=ms(r[6] for r in frames),wait_ms=ms(r[8] for r in frames),
             jpeg=mean(r[3] for r in frames),h264=mean(r[2] for r in frames),paired=len(pairs))
    if pairs:
        out.update(core_entry_ms=ms(r[9] for r in pairs),prep_ms=ms(r[10] for r in pairs),
                   command_irq_ms=ms(r[11] for r in pairs),min_hw_ms=min(r[11] for r in pairs)/1e6,irq_return_ms=ms(r[12] for r in pairs),
                   remaining_ms=ms(r[5]-sum(r[9:13]) for r in pairs),
                   qp=mean(r[13] for r in pairs),hw_over=sum(r[11]*60>1e9 for r in pairs))
    return out

def replay(frames,period):
    # Planar P controller. The eight-P window crosses IDR boundaries.
    qp2=56
    count=amount=0

    for i,f in enumerate(frames):
        if f[1]: continue
        base=(qp2+1)//2
        expected=base
        check(expected==f[13],f"QP mismatch at {i}: {expected} vs {f[13]}")
        amount+=f[2]
        count+=1
        if count==8:
            pct=amount*100//(8*(6250*period//(period+3)))
            step=12 if pct>=250 else 10 if pct>=170 else 4 if pct>115 else -8 if pct<50 else -4 if pct<87 else 0
            qp2=min(102,max(20,qp2+step))
            count=amount=0
    return count

def quality(samples):
    if not samples:return None
    mae,mse,ssim,edges,err,src,dst=map(sum,zip(*(r["q"] for r in samples)))
    n=130560*len(samples)
    return dict(count=len(samples),psnr=10*math.log10(65025*n/mse),ssim=ssim/len(samples),
                mae=mae/n,edge_mae=err/edges if edges else None,edge_ratio=dst/src if src else None,
                latency_ms=median(r["path"] for r in samples))

def arm(rows):
    def group(k): return [r for r in rows if r["kind"]==k]
    head=group("start")[0]
    end=group("end")[0]
    last=group("codec")[-1]
    frames=[f for r in group("frames") for f in r["batch"]]
    check([r["count"] for r in group("setup")]==[sum(a[1] and not b[1] for a,b in zip(frames,frames[1:]))],"P1 write count")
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
    path=[r for r in group("browser") if "path" in r and not r["scheduled"]]
    selected=[r for r in group("browser") if r.get("q") and r["skew"]<=1]
    phase=group("phase")[0]
    period=phase["interval"]*60
    keys=[i for i,f in enumerate(frames) if f[1]]
    refresh=group("refresh")[0]
    check(keys[0]==0 and refresh["period"]==period,"period")
    gaps=[b-a for a,b in zip(keys,keys[1:])]
    check(all(0<gap<=period for gap in gaps) and len(frames)-keys[-1]<=period,"key gap")
    signals=group("force")
    forced=[x["index"] for x in signals if x["applied"]]
    scheduled=list(range(720,3601,90))
    check([x["index"] for x in signals if x["scheduled"]]==scheduled,"schedule mismatch")
    check(len(set(forced))==len(forced)==refresh["forced"]<=refresh["requested"],"refresh accounting")
    check(set(scheduled)<=set(forced)<=set(keys[1:]),"request missing or delayed")
    check(all(b-a==period or b in forced for a,b in zip(keys,keys[1:])),"unexplained IDR")
    periodic=[i for i in keys[1:] if i not in forced]
    extra=[i for i in forced if i not in scheduled]
    check(all(i+5<len(frames) and not any(f[1] for f in frames[i+1:i+6]) for i in scheduled),"broken GOP")
    check(not last["encode_errors"] and not end["invalid"] and dt>50,"invalid run")
    pos={}
    for g,(a,b1) in enumerate(zip(keys,keys[1:]+[len(frames)])):
        for i in range(a,b1):
            pos[i]=(g,i-a)
    for r in selected:
        g,j=pos[r["index"]]
        key=keys[g]
        check(key in scheduled and j in (scheduled.index(key)%3,30),"sample alignment")
    q=[r["q"] for r in selected]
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
    check(all(all(x is not None for x in f[9:]) and sum(f[9:13])<=f[5]
              for f in frames[1:]),"incomplete trace")
    replay(frames,period)
    groups["periodicIDR"]=[frames[i] for i in periodic]
    groups["forcedIDR"]=[frames[i] for i in forced]
    groups["extraIDR"]=[frames[i] for i in extra]
    groups["extraP1"]=[frames[i+1] for i in extra if i+1<len(frames) and not frames[i+1][1]]
    groups["steady"]=frames[720:3606]
    groups["scheduledIDR"]=[frames[i] for i in scheduled]
    for j in range(1,6):
        groups[f"P{j}"]=[frames[i+j] for i in scheduled]
    for origin in ("C","V"):
        groups["P1_"+origin]=[f for f in groups["P1"] if f[0]==origin]
    check(all(frames[i][13]<=phase["cap"] for i in periodic),"periodic cap mismatch")
    cap=phase["forced_cap"]
    check(not cap or all(frames[i][13]<=cap for i in forced),"forced cap mismatch")
    check(all(frames[i][13]==cap for i in scheduled),"forced QP did not bind")
    peak=max(range(len(frames)),key=lambda i:frames[i][5])
    capture.update(mask=phase["mask"],setups=group("setup")[0]["count"],period=period,requested=refresh["requested"],forced=refresh["forced"],
                   extra=extra,periodic=len(periodic),first_ms=frames[0][5]/1e6,
                   idr_cap=phase["cap"],forced_cap=cap,peak=peak,peak_offset=pos[peak][1],
                   idr_mbps=sum(f[2] for f in frames if f[1])*8/seconds/1e6)
    for n in (2,6):
        windows=[frames[i:i+n] for i in scheduled]
        capture[f"sum_{n}_ms"]=mean(sum(x[5] for x in w) for w in windows)/1e6
        capture[f"sum_{n}_bytes"]=mean(sum(x[2] for x in w) for w in windows)
    segment=groups["steady"]
    capture["segment_mbps"]=sum(x[2] for x in segment)*8/(segment[-1][4]-segment[0][4])
    samples={"IDR":[],"P1":[],"P2":[],"ordinary":[]}
    for r in selected:
        j=pos[r["index"]][1]
        samples[("IDR","P1","P2")[min(2,j)] if j<3 else "ordinary"].append(r)
    browser["freeze_ms"]=1000*b[-1]["totalFreezesDuration"]
    first_mark=next((r for r in selected if r["index"]==720),None)
    browser["mark720_ms"]=first_mark["t"] if first_mark else None
    browser["first_freeze_report_ms"]=next((r["t"] for r in b if r["freezeCount"]),None)
    browser["freezes_at_first_mark"]=max((r["freezeCount"] for r in b if r["t"]<first_mark["t"]),default=None) if first_mark else None
    before=phase["cma"]
    after=group("complete")[0]["cma"]
    samples_cma=group("cma")
    check(len(samples_cma)>=200 and all(a["t"]<b["t"] for a,b in zip(samples_cma,samples_cma[1:])),"CMA coverage")
    series=[before]+samples_cma+[after]
    check(all(r["failed"]==before["failed"] and 0<=r["free_kib"]<=r["total_kib"]==before["total_kib"] for r in series),"CMA failure or range")
    check(all(a["ok"]<=b["ok"] for a,b in zip(series,series[1:])),"CMA success counter")
    free=[r["free_kib"]/1024 for r in samples_cma]
    active=[r["free_kib"]/1024 for r in samples_cma if r["t"]>=5]
    cma=dict(count=len(free),total_mib=before["total_kib"]/1024,
             before_mib=before["free_kib"]/1024,after_mib=after["free_kib"]/1024,
             min_mib=min(free),after5_median_mib=median(active),under1=sum(v<1 for v in free),
             nonfree_peak_mib=before["total_kib"]/1024-min(free),
             success=after["ok"]-before["ok"],fail=after["failed"]-before["failed"])
    return dict(capture=capture,browser=browser,host=host,cma=cma,encoding={k:frame_stats(v) for k,v in groups.items()},
                quality={k:quality(v) for k,v in samples.items()})

def rounded(obj):
    if isinstance(obj,float):return round(obj,5)
    if isinstance(obj,dict):return {k:rounded(v) for k,v in obj.items()}
    return obj

def summarize(rows):
    check(rows[-1]["kind"]=="restored" and all(rows[-1][k] for k in ("stock","uvc30","onekvm_unchanged")),"restore")
    starts=[i for i,r in enumerate(rows) if r["kind"]=="phase"]
    phases=[(rows[i]["mode"],rows[i]["level"],rows[i]["protect"],rows[i]["cap"],rows[i]["interval"],rows[i]["forced_cap"]) for i in starts]
    check(phases==[(3,"0",1,34,4,32)]*2,"invalid comparison")
    check([r["forced_cap"] for r in rows if r["kind"]=="complete"]==[32,32],"incomplete")
    masks=[rows[i]["mask"] for i in starts]
    check(masks[0]==0 and masks[1] in (1,2,4,7),"wrong experiment")
    check([r["mask"] for r in rows if r["kind"]=="complete"]==masks,"arm mismatch")
    check([r["level"] for r in rows if r["kind"]=="start"]==["0","0"],"levels")
    check(rows[-1]["warnings"]==rows[-1]["accepted"]==0,"warning mismatch")
    check(rows[-1]["cma"]["failed"]==rows[starts[0]]["cma"]["failed"],"failure increment")
    arms=[rows[starts[0]:starts[1]],rows[starts[1]:]]
    result=dict(baseline=arm(arms[0]),candidate=arm(arms[1]),restore=rows[-1])
    # Matching ordinal and offset controls sampling imbalance only.
    # Sequential live inputs do not have identical pixels.
    samples=[{r["index"]:r for r in a if r["kind"]=="browser" and r.get("q") and r["skew"]<=1} for a in arms]
    common=sorted(samples[0].keys() & samples[1].keys())
    frames=[[f for r in a if r["kind"]=="frames" for f in r["batch"]] for a in arms]
    for name,group in zip(("baseline","candidate"),samples):
        result[name]["matched"]={k:quality([group[i] for i in common if i%90==j])
                                  for j,k in [(0,"IDR"),(1,"P1"),(2,"P2"),(30,"P30")]}
    delta=[(frames[0][i+1][5]-frames[1][i+1][5])/1e6 for i in range(720,3601,90)]
    result["scheduled_savings"]=dict(faster=sum(d>0 for d in delta),mean_ms=mean(delta),
                                      min_ms=min(delta),max_ms=max(delta))
    for name,seq in zip(("baseline","candidate"),frames):
        data=result[name]["encoding"]["P1"]
        data["median_hw_ms"]=median(seq[i+1][11] for i in range(720,3601,90))/1e6
        data["above_27ms"]=sum(seq[i+1][5]>27000000 for i in range(720,3601,90))
    check(all(result[a]["matched"]["IDR"] for a in ("baseline","candidate")),"missing matched IDR")
    result["scheduled_savings"]["median_ms"]=median(delta)
    for a in ("baseline","candidate"):
        check(result[a]["matched"]["P1"] and result[a]["capture"]["setups"]>=33,"insufficient P1 samples")
    # Post hoc sensitivity check. JPEG length is a weak proxy for scene complexity.
    for key,match_source in [('jpeg_within_5pct',False),('jpeg_and_source',True)]:
        pairs=[(a,b) for a,b in zip(frames[0][721:3602:90],frames[1][721:3602:90])
               if 20*abs(a[3]-b[3])<=a[3] and (not match_source or a[0]==b[0])]
        result[key]=dict(count=len(pairs),faster=sum(a[5]>b[5] for a,b in pairs),
                         mean_saved_ms=mean(a[5]-b[5] for a,b in pairs)/1e6 if pairs else None)
    return rounded(result)

if __name__=="__main__":
    p=Path(sys.argv[1])
    with (gzip.open if p.suffix==".gz" else open)(p,"rt") as f:
        print(json.dumps(summarize([json.loads(line) for line in f]),indent=2,allow_nan=False))
