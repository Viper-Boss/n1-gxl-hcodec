"""Bounded synthetic control. Never streams from the UVC device."""
from contextlib import ExitStack
import hashlib,os,signal,subprocess,sys,time,fcntl
from trial import (ROOT,MOD,ENCODER,PARAM,CAP,FORCED,STARTUP,flags,knobs,broker,
                   health,temp,stop,warnings,require,verify,emit,camera_state)
import hc_trace as hc
from soak import cma,check_cma

FIX=ROOT/'fixed-arm64'
PIC=ROOT/'desktop.jpg'

def encode(b,mask):
    with ExitStack() as stack:
        fds=[]
        for dev in (b.D,b.E,b.H):
            fd=os.open(dev,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW|(0 if dev==b.H else os.O_NONBLOCK))
            stack.callback(os.close,fd)
            fds.append(fd)
        with hc.capture() as trace:
            r=subprocess.run([FIX,'--source-switch',*[f'fd:{fd}' for fd in fds],PIC,'VC'],
                user=65534,group=65534,extra_groups=[],pass_fds=fds,env={'N1_MATCH_VDEC_Y':'0'},
                stdin=subprocess.DEVNULL,capture_output=True,timeout=10)
            require(r.returncode==0,"synthetic encoder failed")
            fs=hc.collect(trace,r.stderr,0)['frames']
        require(len(fs)==234 and sum(f['size'] for f in fs)==len(r.stdout),"stream size")
        require(all(f['key']==int(i%18==0) and f['source']=='VC'[i%2] for i,f in enumerate(fs)),"cadence")
        require(int(CAP.with_name('p1_writes').read_text())==13,"wrong setup count")
        out=[]
        for i in range(18,234,18):
            require(fs[i]['qp']==32,"forced QP")
            out.append([[f[k] for k in ('qp','size','total','cmd_irq')] for f in fs[i:i+3]])
        emit(kind='fixed',mask=mask,windows=out,stream_bytes=len(r.stdout),
             stream_sha256=hashlib.sha256(r.stdout).hexdigest(),temp=temp())

def run(b,live):
    verify(FIX,"bbfcfff8de78354f2ffe327fd024b34ef817165ec2fc59d325ef568c703f6212")
    verify(PIC,"6ef1c89781afaa02855777347e35a2ab4c7127bd1e4b971a9ca83fb60b88b588")
    before=health()
    stock=b.preflight()
    original=camera_state()
    require("30.000 (30/1)" in original and "1920/1080" in original,"not baseline")
    prior=warnings()
    initial=cma()
    def guard():
        temp()
        check_cma(initial)
        require(not (warnings()-prior),"new warning")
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
        for mask in (0,1,2,4,7,0):
            guard()
            b.command("insmod",MOD,"mjpeg_test_422=1","mjpeg_pscale_filter=3")
            b.command("udevadm","settle","--timeout=2")
            require(PARAM.read_text().strip()=="3" and b.name(0)=="meson-video-decoder","VDEC")
            b.command("insmod",ENCODER,*b.PARAMS.read_text().split(),"protect_start=1",
                      "periodic_idr_cap=34","forced_idr_cap=32",*flags(mask))
            b.command("udevadm","settle","--timeout=2")
            knobs(mask)
            require(b.name(3)=="meson-venc-h264" and CAP.read_text().strip()=="34" and
                    STARTUP.read_text().strip()=="Y" and FORCED.read_text().strip()=="32","HCODEC")
            guard()
            encode(b,mask)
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
        emit(kind="restored",stock=True,uvc30=True,onekvm_unchanged=True,
             elapsed=round(time.monotonic()-start,3),warnings=len(warnings()-prior),
             failed=cma()["failed"]-initial["failed"])
    guard()

if __name__=="__main__":
    require(sys.argv[1:] in (["--check"],["--live"]),"action")
    with open("/run/n1-codec-hardware.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(broker(),sys.argv[1]=="--live")
