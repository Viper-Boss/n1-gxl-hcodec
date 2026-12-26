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


CAMERA = "/dev/video1"
ENCODER = ROOT / "amvenc_avc.ko"
CAP = Path("/sys/module/amvenc_avc/parameters/periodic_idr_cap")
STARTUP = CAP.with_name("protect_start")
CAPS = (34,34)
INTERVALS = (0,4)
SECONDS = 55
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
    verify(ENGINE, "5f33ee6bb251bc66d5e9e3192a5ea85e5903cde5bfe2be9cdc9180d84252bd5e")
    verify(ROOT/"uvc-pipe", "2a935650589883cdf039d53a8667b71f45f63fe8ce2fbc635a8e4b74533ade73")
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


def run(b, tickets):
    before = health()
    stock = b.preflight()
    original = camera_state()
    require("1920/1080" in original and "MJPG" in original and "30.000 (30/1)" in original,
            "unexpected UVC baseline")
    prior = warnings()
    def guard(state=None,age=None):
        temp()
        require(not (warnings()-prior),"new kernel warning")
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
            soak.soak(b,level,SECONDS,tickets[i],guard)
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
             accepted=0)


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
