"""Recompute the service engine comparison from numeric metadata only."""
from pathlib import Path
import gzip
import json
import math
import sys
from statistics import mean, median

def check(ok,msg):
    if not ok: raise ValueError(msg)

def arm(rows):
    def group(k): return [r for r in rows if r["kind"]==k]
    head=group("start")[0]
    end=group("end")[0]
    last=group("codec")[-1]
    rtp=group("rtp")[-1]
    frames=last["h264_frames"]
    check(last["input_frames"]==end["uvc_frames"],"camera counter")
    drops={k:last[k] for k in ("mailbox_drops","scheduler_drops","decode_drops","ready_drops","encode_errors")}
    check(sum(drops.values())+frames==end["uvc_frames"],"drops do not reconcile")
    check(last["cpu_decoded"]>0 and last["hardware_decoded"]>0, "hybrid path inactive")
    check(not last["encode_errors"] and not end["invalid"],"capture or encode fault")
    seconds=end["uvc_span_ns"]/1e9
    capture=dict(frames=end["uvc_frames"],seconds=seconds,fps=(end["uvc_frames"]-1)/seconds,
        bad=end["invalid"],gaps=end["sequence_gaps"],jpeg_bytes=last["input_bytes"]/end["uvc_frames"],
        input_mbps=last["input_bytes"]*8/seconds/1e6,encoded=frames,
        mean_encode_ms=last["h264_encode_us"]/frames/1000,
        cpu_thread_ms=last["cpu_time_us"]/last["cpu_decoded"]/1000,
        encoded_fps=frames/seconds,encoded_mbps=last["h264_bytes"]*8/seconds/1e6,
        rtp_queue_drops=rtp["rtp_queue_drops"],drop_pct=100*sum(drops.values())/end["uvc_frames"],
        vdec=last["hardware_decoded"],cpu=last["cpu_decoded"],workers=last["cpu_worker_frames"],
        vdec_ms=last["hardware_decode_us"]/last["hardware_decoded"]/1000,
        cpu_ms=last["cpu_decode_us"]/last["cpu_decoded"]/1000,**drops)
    b=[r for r in group("browser") if r.get("pictures") and "framesDecoded" in r]
    check(len(b)>2 and all(r["connected"] and r["h264"] and (r["frameWidth"],r["frameHeight"])==(1920,1080) for r in b),"browser")
    def diff(k):return b[-1][k]-b[0][k]
    dt=diff("t")/1000
    check(dt>=50,"short play")
    browser=dict(chrome=b[-1]["chrome"],dt=dt,received=diff("framesReceived")/dt,decoded=diff("framesDecoded")/dt,
        presented=diff("rendered")/dt,presented_count=diff("rendered"),mbps=8*diff("bytesReceived")/dt/1e6,
        jitter_ms=1000*diff("jitterBufferDelay")/diff("jitterBufferEmittedCount"),
        decode_ms=1000*diff("totalDecodeTime")/diff("framesDecoded"),
        **{k:b[-1].get(k) for k in ("framesDropped","packetsLost","freezeCount","nackCount","keyFramesDecoded")})
    hosts=group("host")
    def delta(k):return hosts[-1][k]-hosts[0][k]
    host=dict(cpu_pct=100*(delta("camTicks")+delta("engineTicks"))/head["hz"]/delta("t"),
        system_pct=100*(1-delta("idle")/delta("total")),
        rss_mib=mean(r["rss"] for r in hosts[1:])/1024,rss_peak=max(r["rss"] for r in hosts)/1024,
        cma_min=min(r["CmaFree"] for r in hosts)/1024, ram_min=min(r["MemAvailable"] for r in hosts)/1024,
        start_c=hosts[0]["temp"]/1000,max_c=max(r["temp"] for r in hosts)/1000)
    return dict(capture=capture,browser=browser,host=host)

def rounded(obj):
    if isinstance(obj,float):return round(obj,5)
    if isinstance(obj,dict):return {k:rounded(v) for k,v in obj.items()}
    return obj

def summarize(rows):
    check(rows[-1]["kind"]=="restored" and all(rows[-1][k] for k in ("stock","uvc30","onekvm_unchanged")),"restore")
    starts=[i for i,r in enumerate(rows) if r["kind"]=="phase"]
    phases=[(rows[i]["mode"],rows[i]["level"],rows[i]["protect"],rows[i]["cap"],rows[i]["interval"]) for i in starts]
    check(phases==[(3,"0",1,34,0),(3,"0",1,34,4)],"invalid comparison")
    check([r["cap"] for r in rows if r["kind"]=="complete"]==[34,34],"incomplete")
    check([r["level"] for r in rows if r["kind"]=="start"]==["0","0"],"levels")
    check(rows[-1]["warnings"]==rows[-1]["accepted"]==0,"warning mismatch")
    return rounded({"baseline":arm(rows[starts[0]:starts[1]]),"candidate":arm(rows[starts[1]:]),"restore":rows[-1]})

if __name__=="__main__":
    p=Path(sys.argv[1])
    with (gzip.open if p.suffix==".gz" else open)(p,"rt") as f:
        print(json.dumps(summarize([json.loads(line) for line in f]),indent=2,allow_nan=False))
