"""Bounded synthetic control. No camera stream."""
from contextlib import ExitStack
import re,hashlib,os,signal,subprocess,sys,time,fcntl
from trial import (ROOT,MOD,ENCODER,PARAM,CAP,FORCED,STARTUP,flags,knobs,broker,
                   health,temp,stop,warnings,require,verify,emit,camera_state)
from trial import guard_log,logs,settings
import hc_trace as hc
from soak import cma,check_cma

FIX=ROOT/'n1-codec-engine-arm64'
PIC=ROOT/'q55.jpg'

def encode(b,pic,policy):
    with ExitStack() as stack:
        fds=[]
        for dev in (b.D,b.E,b.H):
            fd=os.open(dev,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW|(0 if dev==b.H else os.O_NONBLOCK))
            stack.callback(os.close,fd)
            fds.append(fd)
        with hc.capture() as trace:
            r=subprocess.run([FIX,'--source-switch',*[f'fd:{fd}' for fd in fds],pic,'VC'],
                user=65534,group=65534,extra_groups=[],pass_fds=fds,env={'N1_MATCH_VDEC_Y':'0','N1_LAB_ADAPTIVE':str(policy&1)},
                stdin=subprocess.DEVNULL,capture_output=True,timeout=30)
            lines=[x.split() for x in r.stderr.decode(errors="replace").splitlines() if x.startswith("ENC ")]
            require(not r.stdout and len(lines)<=270,"unexpected output")
            require(all(a[2]=='VC'[i%2] and int(a[3])==int(i%9==0) for i,a in enumerate(lines)),"cadence")
            emit(kind='progress',frames=len(lines),code=r.returncode)
            require(r.returncode==0,"synthetic encoder failed")
            (trace/"tracing_on").write_text("0\n")
            with (trace/"trace").open() as f: stamps,qps=hc.parse(f)
            emit(kind="counts",hits=[len(stamps[k]) for k in ("core","done","cmd","irq","mb")],raw=stamps["nraw"])
            samples=[]
            hw=[]
            for i,line in enumerate(lines):
                _,tid,origin,*nums=line
                key,size,start,queued,submit,wait,total=map(int,nums)
                attempts=[qps[t] for t in hc.interval(stamps['core'],start,min(start+total,int(lines[i+1][5])) if i+1<len(lines) else start+total)]
                hc.progress(emit,stamps,i,start,min(start+total,int(lines[i+1][5])) if i+1<len(lines) else start+total)
                if i%9==1:
                    end=min(start+total,int(lines[i+1][5]))
                    events=[hc.interval(stamps[k],start,end) for k in ("core","cmd","irq","done")]
                    require(all(len(x)==1 for x in events),"P1 probes")
                    core,cmd,irq,done=[x[0] for x in events]
                    require(core<=cmd<irq<=done,"P1 order")
                    hw.append(irq-cmd)
                samples.append([i,origin,key,size,total,attempts])
            require(len(lines)==270 and int(CAP.with_name("p1_writes").read_text())==30,"setup count")
            emit(kind='keys',temp=temp(),samples=samples,p1_hw_ns=hw)

def run(b,live):
    for line in (ROOT/'stress.manifest').read_text().splitlines():
        digest,name=line.split()
        verify(ROOT/name,digest)
    floor,transition=40,0
    mask=settings(int((ROOT/'choice').read_text()))
    policy=2
    slices=0
    before=health()
    stock=b.preflight()
    original=camera_state()
    require("30.000 (30/1)" in original and "1920/1080" in original,"not baseline")
    prior=warnings()
    initial=cma()
    def guard():
        temp()
        check_cma(initial)
        guard_log(prior,policy&2)
        require(health()==before,"busy or service changed")
    guard()
    if not live:
        print("CHECK_OK")
        return
    start=time.monotonic()
    removed=False
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGALRM):
        signal.signal(sig,stop)
    signal.alarm(90)
    try:
        b.command("rmmod","meson_vdec")
        removed=True
        for scene in (55,):
            emit(kind='scene',scene=scene,mask=mask,policy=policy,floor=floor,transition=transition,cma=cma())
            guard()
            b.command("insmod",MOD,"mjpeg_test_422=1","mjpeg_pscale_filter=3")
            b.command("udevadm","settle","--timeout=2")
            require(PARAM.read_text().strip()=="3" and b.name(0)=="meson-video-decoder","VDEC")
            b.command("insmod",ENCODER,*b.PARAMS.read_text().split(),"protect_start=1",
                      "periodic_idr_cap=34","forced_idr_cap=32",f"forced_idr_floor={floor}",f"retry_stalled_idr={policy>>1}",f"adaptive_forced_p1={transition}",*flags(mask),f"fixed_slice_cfg={slices}")
            b.command("udevadm","settle","--timeout=2")
            knobs(mask)
            require(CAP.with_name("adaptive_forced_p1").read_text().strip()==("Y" if transition else "N"),"P1 mismatch")
            require(CAP.with_name("retry_stalled_idr").read_text().strip()==("Y" if policy&2 else "N"),"retry mismatch")
            require(int(CAP.with_name("fixed_slice_cfg").read_text())==slices,"slice mismatch")
            require(int(CAP.with_name("forced_idr_floor").read_text())==floor,"guard mismatch")
            require(b.name(3)=="meson-venc-h264" and CAP.read_text().strip()=="34" and
                    STARTUP.read_text().strip()=="Y" and FORCED.read_text().strip()=="32","HCODEC")
            guard()
            encode(b,ROOT/(f'q{scene}.jpg' if scene else 'desktop.jpg'),policy)
            guard()
            b.unload("amvenc_avc")
            b.unload("meson_vdec")
    finally:
        signal.alarm(0)
        for sig in (signal.SIGTERM,signal.SIGINT):
            signal.signal(sig,signal.SIG_IGN)
        if removed:
            b.unload("amvenc_avc")
            b.unload("meson_vdec")
            b.command("insmod",b.STOCK)
            b.command("udevadm","settle","--timeout=2")
        require(camera_state()==original and b.preflight()==stock and not PARAM.exists(),"restore")
        require(health()==before,"service change")
        for line in sorted(warnings()-prior):
            match=re.search(r'\b(gxl_fault|gxl_request|gxl_retry)((?: [a-z_]+=-?[0-9]+)+)$',line)
            if match:
                emit(kind=match[1],**{k:int(v) for k,v in (p.split('=') for p in match[2].split())})
        emit(kind="restored",stock=True,uvc30=True,onekvm_unchanged=True,
             elapsed=round(time.monotonic()-start,3),warnings=len(warnings()-prior),
             failed=cma()["failed"]-initial["failed"])
    guard()

if __name__=="__main__":
    require(sys.argv[1:] in (["--check"],["--live"]),"action")
    with open("/run/n1-codec-hardware.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(broker(),sys.argv[1]=="--live")
