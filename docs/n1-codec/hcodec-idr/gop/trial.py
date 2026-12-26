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
CAPS = (34,34)
INTERVALS = (1,4)
SECONDS = 55
# Only core entry, return, command and IRQ. Leave global tracing untouched.
hc.PROBES = hc.PROBES[:4]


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
    verify(ENGINE, "692a4e26d23336b123629ba3c098eedcf59d11e231ce0127feaed78b72961100")
    verify(ROOT/"uvc-pipe", "e4ae167731e690698d439de69f16f054a82728d147268bd397f463d341febdcb")
    spec = importlib.util.spec_from_file_location("hardware", source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for field in ("name", "vermagic", "depends", "firmware"):
        require(mod.command("modinfo","-F",field,MOD) ==
                mod.command("modinfo","-F",field,mod.DEC), "module mismatch")
    require("mjpeg_pscale_filter:" in mod.command("modinfo","-F","parm",MOD), "parameter absent")
    verify(ENCODER, "f2f633e58bef066c3ad31c3d0595d599890bff2f211daa71e670b7fa2866fbb2")
    for field in ("name","vermagic","depends","firmware","import_ns","license"):
        require(mod.command("modinfo","-F",field,ENCODER)==
                mod.command("modinfo","-F",field,mod.ENC), "HCODEC mismatch")
    require("periodic_idr_cap:" in mod.command("modinfo","-F","parm",ENCODER), "no transition flag")
    return mod


def report(frames, trace):
    # Each frame is paired by its own monotonic QBUF interval. Never infer
    # a missing event from a neighboring frame or expose absolute timestamps.
    (trace/"tracing_on").write_text("0\n")
    with (trace/"trace").open() as f:
        stamps, qps = hc.parse(f)
    require(len(frames) > 0 and all(len(f)==10 for f in frames), "missing input metadata")
    zero = frames[0][8]
    batch = []
    for i, (origin,key,size,q0,q1,submit,wait,total,pts,jpeg) in enumerate(frames):
        end = min(q0+total, frames[i+1][3] if i+1 < len(frames) else q0+total)
        events = [hc.interval(stamps[k], q0, end) for k in ("core","cmd","irq","done")]
        times = [None]*5
        if all(len(x)==1 for x in events):
            core,cmd,irq,done = [x[0] for x in events]
            if core <= cmd <= irq <= done:
                times = [core-q0, cmd-core, irq-cmd, done-irq, qps[core]]
        batch.append([origin,key,size,jpeg,(pts-zero)//1000,total,submit,q1-q0,wait,*times])
        if len(batch) == 100 or i+1 == len(frames):
            emit(kind="frames", batch=batch)
            batch=[]


def recovered(lines, state, age):
    ordered=sorted(lines, key=lambda s:float(s.split("]")[0].lstrip("[ ")))
    exact=[s.split("] ",1)[-1] for s in ordered]
    require(age<4 and exact==[
        "amvenc_avc amvenc_avc: frame 0: -5",
        "amvenc_avc amvenc_avc: recreating encoder instance after 1 consecutive errors"
    ],"unexpected kernel warning")
    require(state.get("errors")==1 and len(state["frames"])>=30 and
            state["frames"][0][1]==1,"startup recovery unconfirmed")


def run(b, tickets):
    before = health()
    stock = b.preflight()
    original = camera_state()
    require("1920/1080" in original and "MJPG" in original and "30.000 (30/1)" in original,
            "unexpected UVC baseline")
    prior = warnings()
    accepted=set()
    used=False
    def guard(state=None,age=None):
        nonlocal used
        temp()
        fresh=warnings()-prior-accepted
        if fresh:
            require(state is not None and not used,"new kernel warning")
            recovered(fresh,state,age)
            used=True
            accepted.update(fresh)
            emit(kind="recovery",confirmed=len(state["frames"]),age=age)
        if state is not None:
            require(state.get("errors",0)==int(used),"additional encode failure")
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
            used=False
            require(health()==before, "service changed")
            guard()
            b.command("insmod",MOD,"mjpeg_test_422=1",f"mjpeg_pscale_filter={mode}")
            b.command("udevadm","settle","--timeout=2")
            require(PARAM.read_text().strip()==str(mode) and b.name(0)=="meson-video-decoder"
                    and "MJPG" in b.command("v4l2-ctl","-d",b.D,"--list-formats-out"), "VDEC")
            b.command("insmod",ENCODER,*b.PARAMS.read_text().split(),"protect_start=1",f"periodic_idr_cap={cap}")
            b.command("udevadm","settle","--timeout=2")
            require(b.name(3)=="meson-venc-h264" and "YM12" in b.command(
                "v4l2-ctl","-d",b.E,"--list-formats-out"), "HCODEC")
            require(CAP.read_text().strip()==str(cap) and STARTUP.read_text().strip()=="Y", "wrong QP mode")
            soak.INTERVAL=INTERVALS[i]
            emit(kind="phase",mode=mode,level=level,protect=1,cap=cap,interval=soak.INTERVAL,temp=temp())
            frames=[]
            with hc.capture() as trace:
                soak.soak(b,level,SECONDS,tickets[i],frames,guard)
                report(frames, trace)
            del frames
            b.unload("amvenc_avc")
            b.unload("meson_vdec")
            guard()
            emit(kind="complete", mode=mode, protect=1,cap=cap, elapsed=round(time.monotonic()-start,3))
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
        emit(kind="restored",stock=True,uvc30=True,onekvm_unchanged=True,
             elapsed=round(time.monotonic()-start,3), warnings=len(warnings()-prior),
             accepted=len(accepted))


if __name__=="__main__":
    require(sys.argv[1:] in (["--check"],["--live"]), "select action")
    tickets=None
    if sys.argv[1]=="--live":
        tickets=[sys.stdin.readline().strip() for i in range(2)]
        require(tickets[0]!=tickets[1] and all(re.fullmatch("[a-f0-9]{40}",x) for x in tickets),
                "invalid pair")
    with open("/run/n1-codec-hardware.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(broker(), tickets)
