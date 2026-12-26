"""Bounded 1080p60 A/B for an idle N1, using a temporary hardware lease."""
import fcntl
import importlib.util
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

from run_aba import (ROOT, CURRENT, MOD, PARAM, ENGINE, health, warnings, verify,
                     require, emit, stop, temp)
import soak
import hc_trace as hc

CAMERA = "/dev/video1"
ENCODER = ROOT / "amvenc_avc.ko"
CAP = Path("/sys/module/amvenc_avc/parameters/periodic_idr_cap")
STARTUP = CAP.with_name("protect_start")
FORCED = CAP.with_name("forced_idr_cap")
CAPS = (32,32)
KNOBS = ("p1_me","p1_mb","p1_skip","p1_step2_sad","p1_step1_16","mb_profile")
LEVELS = (160,)
# code -> (CPU-only CAPTURE, sender depth, deterministic sender stall)
ARMS = {560:(0,4,0),561:(1,4,0),562:(0,8,0),563:(1,8,0),
        564:(0,4,1),565:(1,4,1),566:(0,8,1),567:(1,8,1)}

def flags(mask):
    require(mask in LEVELS,"invalid threshold")
    return [f"{name}={mask if name=='p1_step2_sad' else 0}" for name in KNOBS]

def knobs(mask):
    for name in KNOBS:
        expected=str(mask) if name=="p1_step2_sad" else "N"
        require(CAP.with_name(name).read_text().strip()==expected,"knob mismatch")

def setup_count(frames):
    expected=sum(a[1] and not b[1] for a,b in zip(frames,frames[1:]))
    count=int(CAP.with_name("p1_writes").read_text())
    require(count==expected and count>=33,"unexpected P1 setup count")
    emit(kind="setup",count=count)

INTERVALS = (4,4)
SECONDS = 55
# Only core entry, return, command and IRQ. Leave global tracing untouched.
assert [p[1] for p in hc.PROBES] == ["core","done","cmd","irq","edge"]


def idle_camera():
    f = subprocess.run(["fuser", CAMERA, "/dev/video2"], capture_output=True, timeout=3)
    require(f.returncode == 1 and not f.stderr and not f.stdout, "camera busy")


def system_cpu():
    v = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    return sum(v), v[3]+v[4]


def camera_state():
    return subprocess.check_output(["v4l2-ctl", "-d", CAMERA, "--get-fmt-video", "--get-parm"],
                                   text=True, timeout=3)


def broker():
    require(CURRENT.resolve(strict=True).name == "ea3fae1" and os.geteuid() == 0, "wrong deployment")
    source = CURRENT / "hardware.py"
    verify(source, "121364a02da4887fa1508a5b217017af903417c04f79af5925def7cc3ef89437")
    verify(MOD, "8ebfdfb2999dac78663e61924a8df92177615c897a6d86107910e8c5c7e1009c")
    verify(ENGINE, "6d3de9c816019082ffb678c38908f847e41364db06829ffc44579d3dcab95973")
    verify(ROOT/"uvc-pipe", "e4ae167731e690698d439de69f16f054a82728d147268bd397f463d341febdcb")
    spec = importlib.util.spec_from_file_location("hardware", source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for field in ("name", "vermagic", "depends", "firmware"):
        require(mod.command("modinfo","-F",field,MOD) ==
                mod.command("modinfo","-F",field,mod.DEC), "module mismatch")
    require("mjpeg_pscale_filter:" in mod.command("modinfo","-F","parm",MOD), "parameter absent")
    verify(ENCODER, "885d4de954580fb94d72f22ba65cd1ec5f69269fa56dbaa78e4fb00b1cf90035")
    for field in ("name","vermagic","depends","firmware","import_ns","license"):
        require(mod.command("modinfo","-F",field,ENCODER)==
                mod.command("modinfo","-F",field,mod.ENC), "HCODEC mismatch")
    require("forced_idr_cap:" in mod.command("modinfo","-F","parm",ENCODER), "no transition flag")
    for knob in (*KNOBS,"p1_writes"):
        require(knob+":" in mod.command("modinfo","-F","parm",ENCODER),"missing P1 option")
    return mod


def report(frames, trace):
    # Each frame is paired by its own monotonic QBUF interval. Never infer
    # a missing event from a neighboring frame or expose absolute timestamps.
    (trace/"tracing_on").write_text("0\n")
    with (trace/"trace").open() as f:
        stamps, qps = hc.parse(f)
    require(len(frames) > 0 and all(len(f)==10 for f in frames), "missing input metadata")
    zero = frames[0][8]
    marks={v[0]:v[1:] for v in stamps["edge"]}
    require(len(marks)==len(stamps["edge"]),"duplicate seq")
    require(len(soak.MARKS)==len(frames),"timing count")
    net=[]
    for i,f in enumerate(frames):
        meta=soak.NET.get(f[8],{})
        if b'ENQ' not in meta:continue
        at,depth,status=meta[b'ENQ']
        send=meta.get(b'TX',[])
        tx=[]
        if send:
            pop,pack,write,last,slow,count,success,hold=send
            tx=[pop-at,pack-pop,write-pack,last-write,slow,count,success,hold]
        net.append([i,at-zero//1000,depth,status,*tx])
    for n in range(0,len(net),100):
        emit(kind="sender",batch=net[n:n+100])
    for i in range(721,3602,90):
        if i>=len(frames) or i not in marks:continue
        q=frames[i][3]
        k=marks[i]
        m=soak.MARKS[i]
        wakes=hc.interval(stamps["sched_wakeup"],k[2]-1000,m[1]+1000)
        switches=hc.interval(stamps["sched_switch"],k[2]-1000,m[1]+1000)
        emit(kind="edge",index=i,kernel=[v-q for v in k],user=[v-q for v in m[:9]],
             polls=m[9],wake=[v-q for v in wakes],switch=[v-q for v in switches])
    emit(kind="coverage",markers=len(marks),wake=len(stamps["sched_wakeup"]),
         switch=len(stamps["sched_switch"]),push=len(net),count=len(frames))
    batch = []
    for i, (origin,key,size,q0,q1,submit,wait,total,pts,jpeg) in enumerate(frames):
        end = min(q0+total, frames[i+1][3] if i+1 < len(frames) else q0+total)

        events = [hc.interval(stamps[k], q0, end) for k in ("core","cmd","irq","done")]
        times = [None]*5
        if len(events[0])>1:
            emit(kind="attempt",index=i,qps=[qps[t] for t in events[0]])
            times[-1]=qps[events[0][-1]]
        if all(len(x)==1 for x in events):
            core,cmd,irq,done = [x[0] for x in events]
            if core <= cmd <= irq <= done:
                times = [core-q0, cmd-core, irq-cmd, done-irq, qps[core]]
        batch.append([origin,key,size,jpeg,(pts-zero)//1000,total,submit,q1-q0,wait,*times])
        if len(batch) == 100 or i+1 == len(frames):
            emit(kind="frames", batch=batch)
            batch=[]


def logs(prior):
    out=[]
    for line in sorted(warnings()-prior,key=lambda s:float(re.search(r'\d+\.\d+',s)[0]) if re.search(r'\d+\.\d+',s) else -1):
        match=re.search(r'\b(gxl_fault|gxl_retry|gxl_request)((?: [a-z_]+=-?[0-9]+)+)$',line)
        if not match:
            out.append(None)
        else:
            out.append(dict(kind=match[1],**{k:int(v) for k,v in (p.split('=') for p in match[2].split())}))
    return out

def verified(rows):
    if len(rows)%3 or any(not r for r in rows):return False
    for i in range(0,len(rows),3):
        a,b,c=rows[i:i+3]
        if [a['kind'],b['kind'],c['kind']]!=['gxl_fault','gxl_fault','gxl_retry']:return False
        if a['sample']!=0 or b['sample']!=1 or not 0<a['bytes']==b['bytes']<1048576:return False
        if a['mb']!=b['mb'] or a['qp']!=b['qp'] or c['first']!=a['qp']:return False
        if c['qp']!=44 or not 0<c['size']<=1048576 or c['us']>1500000:return False
        for f in (a,b):
            if (f['cmd'],f['sw'],f['hw'],f['wait'],f['limit_ms'],f['output'],f['capacity'])!=(3,3,5,0,120,0,1048576):return False
            if f['qp'] not in (36,38,40,42) or f['gate']!=32767 or f['mask']!=1:return False
    return True

def guard_log(prior,retry):
    changes=logs(prior)
    if retry and changes and all(r and r['kind'] in ('gxl_retry','gxl_fault') for r in changes):
        if not verified(changes):
            time.sleep(.35)
            changes=logs(prior)
        require(verified(changes),"unconfirmed recovery")
    else:
        require(not changes,"new kernel warning")

def settings(code):
    mask=code-400
    require(mask in LEVELS,"invalid experiment")
    return mask

def usb_device_id():
    return (Path('/sys/bus/usb/devices/1-1/devnum').read_text(),Path(CAMERA).stat().st_rdev)

def streamoff_line(lines, state):
    allowed=[]
    for line in lines:
        m=re.fullmatch(r"\[\s*(\d+\.\d+)\]\s+uvcvideo 1-1:1\.1: Failed to resubmit video URB \(-1\)\.",line)
        if m and state['signal_at']<=float(m[1])<=min(state['camera_exit'],state['signal_at']+.25):
            allowed.append((line,float(m[1])))
    return allowed

def run(b, tickets, choice):
    codes=divmod(choice,1000)
    modes=[160,160]
    if tickets:
        require(all(code in ARMS for code in codes),"unknown experiment")
        require(sum(x!=y for x,y in zip(*(ARMS[n] for n in codes)))==1,"not single factor")
    retry=True
    before = health()
    stock = b.preflight()
    original = camera_state()
    require("1920/1080" in original and "MJPG" in original and "30.000 (30/1)" in original,
            "unexpected UVC baseline")
    prior = warnings()
    initial = soak.cma()

    closed=set()
    def guard(state=None,age=None):
        temp()
        soak.check_cma(initial)
        if state and state.get("final_uvc"):
            found=streamoff_line(warnings()-prior-closed,state)
            if found:
                end=state["final_uvc"]
                require(len(found)==1 and end["invalid"]==0 and end["sequence_gaps"]==0 and
                        end["uvc_frames"]>3600 and usb_device_id()==device and health()==before,"unclean UVC stop")
                line,t=found[0]
                closed.add(line)
                emit(kind="streamoff",after_us=round((t-state["signal_at"])*1e6),
                     exit_us=round((state["camera_exit"]-state["signal_at"])*1e6))
        guard_log(prior|closed,retry)
        if state is not None:
            require(not state.get("errors",0),"encode failure")
    guard()
    if tickets is None:
        print("CHECK_OK")
        return
    start=time.monotonic()
    removed=False
    for sig in (signal.SIGTERM, signal.SIGALRM, signal.SIGINT):
        signal.signal(sig, stop)
    signal.alarm(152)
    try:
        idle_camera()
        b.command("v4l2-ctl","-d",CAMERA,"--set-parm=60")
        require("60.000 (60/1)" in camera_state(), "could not set capture rate")
        b.command("rmmod","meson_vdec")
        removed=True
        mode,level=3,"0"
        for i,cap in enumerate(CAPS):
            require(health()==before, "service changed")
            guard()
            mask=modes[i]
            vm,depth,pause=ARMS[codes[i]]
            floor,transition=40,0
            policy=2
            soak.ADAPTIVE=policy&1
            pre=soak.check_cma(initial)
            b.command("insmod",MOD,"mjpeg_test_422=1",f"mjpeg_pscale_filter={mode}")
            b.command("udevadm","settle","--timeout=2")
            require(PARAM.read_text().strip()==str(mode) and b.name(0)=="meson-video-decoder"
                    and "MJPG" in b.command("v4l2-ctl","-d",b.D,"--list-formats-out"), "VDEC")
            b.command("insmod",ENCODER,*b.PARAMS.read_text().split(),"protect_start=1","periodic_idr_cap=34",f"forced_idr_cap={cap}",f"forced_idr_floor={floor}",f"retry_stalled_idr={policy>>1}",f"adaptive_forced_p1={transition}",*flags(mask),"measure_return=1",f"capture_vmalloc={vm}")
            b.command("udevadm","settle","--timeout=2")
            require(b.name(3)=="meson-venc-h264" and "YM12" in b.command(
                "v4l2-ctl","-d",b.E,"--list-formats-out"), "HCODEC")
            require(CAP.read_text().strip()=="34" and FORCED.read_text().strip()==str(cap) and STARTUP.read_text().strip()=="Y", "wrong QP mode")
            knobs(mask)
            require(CAP.with_name("capture_vmalloc").read_text().strip()==("Y" if vm else "N") and
                    CAP.with_name("measure_return").read_text().strip()=="Y","timing settings")
            require(CAP.with_name("adaptive_forced_p1").read_text().strip()==("Y" if transition else "N"),"P1 mismatch")
            require(int(CAP.with_name("forced_idr_floor").read_text())==floor,"wrong guard")
            require(CAP.with_name("retry_stalled_idr").read_text().strip()==("Y" if policy&2 else "N"),"retry mismatch")
            soak.INTERVAL=INTERVALS[i]
            emit(kind="phase",mode=mode,level=level,protect=1,cap=34,mask=mask,vm=vm,depth=depth,pause=pause,forced_cap=cap,policy=policy,floor=floor,transition=transition,cma=pre,interval=soak.INTERVAL,temp=temp())
            earlier=warnings()
            device=usb_device_id()
            frames=[]
            with hc.capture() as trace:
                soak.reset_trace(trace,depth,pause)
                soak.soak(b,level,SECONDS,tickets[i],frames,guard)
                require(usb_device_id()==device,"USB changed")
                report(frames, trace)
                setup_count(frames)
                for entry in logs(earlier):
                    if entry:emit(**entry)
            del frames
            b.unload("amvenc_avc")
            b.unload("meson_vdec")
            guard()
            emit(kind="complete", mode=mode, protect=1,cap=34,mask=mask,vm=vm,depth=depth,pause=pause,forced_cap=cap,policy=policy,floor=floor,transition=transition,cma=soak.check_cma(initial), elapsed=round(time.monotonic()-start,3))
    finally:
        signal.alarm(0)
        for sig in (signal.SIGTERM,signal.SIGINT):
            signal.signal(sig,signal.SIG_IGN)
        try:
            if removed:
                b.unload("amvenc_avc")
                b.unload("meson_vdec")
                b.command("insmod",b.STOCK)
                b.command("udevadm","settle","--timeout=2")
        finally:
            if camera_state()!=original:
                idle_camera()
                b.command("v4l2-ctl","-d",CAMERA,"--set-parm=30")
            require(camera_state()==original, "capture not restored")
        require(b.preflight()==stock and not PARAM.exists(), "decoder not restored")
        require(health()==before, "service state changed")
        for line in sorted(warnings()-locals().get("earlier",prior)) if sys.exc_info()[0] else ():
            match=re.search(r'\b(gxl_fault|gxl_request|gxl_retry)((?: [a-z_]+=-?[0-9]+)+)$',line)
            if match:
                emit(kind=match[1],**{k:int(v) for k,v in (p.split('=') for p in match[2].split())})
        emit(kind="restored",stock=True,uvc30=True,onekvm_unchanged=True,
             elapsed=round(time.monotonic()-start,3), warnings=len(warnings()-prior),
             streamoff=len(closed),accepted=sum(bool(r and r["kind"]=="gxl_retry") for r in logs(prior)),cma=soak.cma())


if __name__=="__main__":
    require(sys.argv[1:] in (["--check"],["--live"]), "select action")
    tickets=None
    if sys.argv[1]=="--live":
        tickets=[sys.stdin.readline().strip() for i in range(2)]
        require(tickets[0]!=tickets[1] and all(re.fullmatch("[a-f0-9]{40}",x) for x in tickets),
                "invalid pair")
    with open("/run/n1-codec-hardware.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(broker(), tickets, int((ROOT/"choice").read_text()))
