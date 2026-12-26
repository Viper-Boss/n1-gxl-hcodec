"""One bounded 0/3/0 run. Synthetic JPEGs only. No capture or service changes."""
from contextlib import closing, ExitStack
import fcntl
import hashlib
from http.client import HTTPConnection
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
CURRENT = Path("/opt/n1-codec-service/current")
PARAM = Path("/sys/module/meson_vdec/parameters/mjpeg_pscale_filter")
MOD = ROOT / "meson-vdec.ko"
ENGINE = ROOT / "n1-codec-engine-arm64"
SCENES = ("desktop", "scene-q55")
N = 1920 * 1080


def require(ok, what):
    if not ok:
        raise RuntimeError(what)


def emit(**fields):
    print(json.dumps(fields, separators=(",", ":")), flush=True)


def verify(path, sha):
    require(not path.is_symlink() and path.is_file(), "file missing")
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == sha, "checksum " + path.name)


def status(host, port, path):
    with closing(HTTPConnection(host, port, timeout=2)) as conn:
        conn.request("GET", path)
        res = conn.getresponse()
        require(res.status == 200, "health check failed")
        return json.loads(res.read(65536))


def health():
    host = next(x.split("=", 1)[1] for x in Path("/etc/default/n1-codec").read_text().splitlines()
                if x.startswith("N1_CODEC_BIND="))
    console = status(host, 3390, "/api/status")
    require(console["state"] == "idle" and console["active_capture"] is None, "console busy")
    kvm = status("127.0.0.1", 3389, "/api/health")
    require(kvm["status"] == "ok" and kvm["version"] == "0.2.9", "OneKVM health")
    idle = subprocess.run(["fuser", "/dev/video1", "/dev/video2"], capture_output=True, timeout=3)
    require(idle.returncode == 1 and not idle.stderr and not idle.stdout, "camera busy")
    return subprocess.check_output(["docker", "inspect", "-f",
        "{{.Id}} {{.State.StartedAt}} {{.RestartCount}}", "one-kvm"], timeout=4)


def temp():
    t = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text())
    require(0 < t < 70000, "temperature limit")
    return t


def warnings():
    log = subprocess.check_output(["dmesg", "--level=emerg,alert,crit,err,warn"],
                                  timeout=3, text=True, errors="replace")
    # The stock driver already logged these at boot. Compare just those
    # messages without timestamps. A first occurrence still trips the guard.
    repeats = {
        "meson-vdec c8820000.video-codec: HEVC mailbox IRQ is unavailable",
        "meson_vdec: module is from the staging directory, the quality is unknown, you have been warned.",
    }
    keys = set()
    for line in log.splitlines():
        body = re.sub(r"^\[\s*\d+\.\d+\]\s+", "", line)
        keys.add(body if body in repeats else line)
    return keys


def invoke(b, scene, pattern, match=False, trace=None):
    require(scene in SCENES and pattern in ("quality", "fit", "V", "VC"), "bad test")
    with ExitStack() as stack:
        args, fds = [], []
        for dev in (b.D, b.E, b.H):
            flags = os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW
            fd = os.open(dev, flags if dev == b.H else flags | os.O_NONBLOCK)
            stack.callback(os.close, fd)
            fds.append(fd)
            args.append(f"fd:{fd}")
        if trace:
            hc.start(trace)
        res = subprocess.run([ENGINE, "--source-switch", *args, ROOT / (scene+".jpg"), pattern],
                             user=65534, group=65534, extra_groups=[], pass_fds=fds,
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=7,
                             env={"N1_MATCH_VDEC_Y": str(int(match))})
        require(res.returncode == 0, f"{scene} {pattern} failed {res.stderr[-190:]!r}")
    lines = res.stderr.decode().splitlines()
    if pattern == "quality":
        q = {}
        for line in lines:
            if line.startswith("QUALITY "):
                _, label, a, bias, sq, ss = line.split()
                q[label] = [int(a), int(bias), int(sq), float(ss)]
        require(set(q) == {"raw_v", "raw_ref", "v_ref", "matched_v", "matched_ref"}, "quality")
        return q
    if pattern == "fit":
        diffs = []
        for line in lines:
            if line.startswith("DIFF "):
                _, plane, count, sums = line.split(" ", 3)
                require(int(plane) == len(diffs), "plane order")
                diffs.append([int(count), json.loads(sums)[0]])
        require(len(diffs) == 3, "plane count")
        return diffs
    data = hc.collect(trace, res.stderr, 8)
    frames = data["frames"]
    require(len(frames) == 48 and all(row["source"] == pattern[i % len(pattern)]
            and row["size"] > 0 and not row["key"] for i, row in enumerate(frames)), "P frames")
    require(bool(data["luma_ns_us"]) == match, "correction state")
    return {k: [row.get(k) for row in frames] for k in
            ("total", "submit", "wait", "cmd_irq", "size", "qp")}


def evaluate(b, idx, mode, refs, prior):
    common = dict(phase=idx, mode=mode)
    for scene in SCENES:
        t = temp()
        q = invoke(b, scene, "quality")
        planes = invoke(b, scene, "fit")
        mae = [s/n for n, s in planes]
        emit(**common, scene=scene, kind="quality", quality=q, planes=planes, temp_mc=t)
        require(abs(q["raw_v"][1]) < 4*N and q["v_ref"][3] > 0.75, "gross luma shift")
        if idx == 0:
            refs[scene] = q, mae
        else:
            base, orig = refs[scene]
            require(q["raw_ref"] == base["raw_ref"], "input changed")
            require(all(m <= a + 3 for m, a in zip(mae, orig)), "plane regression")
            if idx == 2:
                require(base == q and mae == orig, "control failed to reproduce")
        require(not (warnings() - prior), "new kernel warning")
    with hc.capture() as trace:
        for scene in SCENES:
            runs = [("V", False), ("VC", False), ("VC", True)]
            for repeat, order in enumerate((runs, runs[::-1])):
                for pattern, match in order:
                    t = temp()
                    result = invoke(b, scene, pattern, match, trace)
                    emit(**common, scene=scene, kind="encode", pattern=pattern, match=match,
                         repeat=repeat, temp_mc=t, **result)
                    require(not (warnings() - prior), "new kernel warning")

def stop(*args):
    raise TimeoutError("bounded run stopped")


def verify_files():
    global hc
    require(os.geteuid() == 0 and CURRENT.resolve(strict=True) ==
            Path("/opt/n1-codec-service/releases/ea3fae1"), "wrong installation")
    src = CURRENT / "hardware.py"
    verify(src, "121364a02da4887fa1508a5b217017af903417c04f79af5925def7cc3ef89437")
    verify(MOD, "8ebfdfb2999dac78663e61924a8df92177615c897a6d86107910e8c5c7e1009c")
    verify(ENGINE, "688e46f7c72a3248059f4dc8981c5d1ad9e8de9127ac4f0c89eb4407ca50db99")
    for name, sha in {
        "hc_trace.py": "6f08b677ba4d87e0aec7281aff339aff0c23690d62e34d16c0d4bd1b9d292c90",
        "desktop.jpg": "6ef1c89781afaa02855777347e35a2ab4c7127bd1e4b971a9ca83fb60b88b588",
        "desktop.y": "2d79cae330d6d1634b8f690f6b1957d1490efaf2346cd22428516d64a9199102",
        "scene-q55.jpg": "702f3de6a7d64761bfe7e1500687d1f72d1cc21eeeae3511c3840f21eb1067a8",
        "scene-q55.y": "72ad20dd8d656443f63c65d8616411f9200f27b0a913e41b7a6c2a49fb721863",
    }.items():
        verify(ROOT / name, sha)

    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    hc = load("hc_trace", ROOT / "hc_trace.py")
    b = load("hardware", src)
    for field in ("name", "vermagic", "depends", "firmware"):
        require(b.command("modinfo", "-F", field, MOD) ==
                b.command("modinfo", "-F", field, b.DEC), "module mismatch")
    require("mjpeg_pscale_filter:" in b.command("modinfo", "-F", "parm", MOD), "no parameter")
    return b


def run(b, check):
    before = health()
    original = b.preflight()
    prior = warnings()
    temp()
    require(not PARAM.exists(), "unexpected filter")
    require(Path("/sys/kernel/tracing/kprobe_events").exists(), "tracefs absent")
    if check:
        print("PREFLIGHT_ONLY_OK", flush=True)
        return
    refs = {}
    start = time.monotonic()
    removed = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGALRM, stop)
    signal.alarm(145)
    try:
        b.command("rmmod", "meson_vdec")
        removed = True
        for idx, mode in enumerate((0, 3, 0)):
            temp()
            require(health() == before, "OneKVM changed")
            b.command("insmod", MOD, "mjpeg_test_422=1", f"mjpeg_pscale_filter={mode}")
            b.command("udevadm", "settle", "--timeout=2")
            require(PARAM.read_text().strip() == str(mode), "mode mismatch")
            require(b.name(0) == "meson-video-decoder" and
                    "MJPG" in b.command("v4l2-ctl", "-d", b.D, "--list-formats-out"), "decoder node")
            b.command("insmod", b.ENC, *b.PARAMS.read_text().split())
            b.command("udevadm", "settle", "--timeout=2")
            require(b.name(3) == "meson-venc-h264" and
                    "YM12" in b.command("v4l2-ctl", "-d", b.E, "--list-formats-out"), "encoder node")
            evaluate(b, idx, mode, refs, prior)
            b.unload("amvenc_avc")
            b.unload("meson_vdec")
            require(not (warnings() - prior), "warning at unload")
            emit(kind="end_phase", phase=idx, mode=mode, seconds=round(time.monotonic()-start, 3))
    finally:
        signal.alarm(0)
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, signal.SIG_IGN)
        if removed:
            b.unload("amvenc_avc")
            b.unload("meson_vdec")
            b.command("insmod", b.STOCK)
            b.command("udevadm", "settle", "--timeout=2")
        require(b.preflight() == original and not PARAM.exists(), "stock restore failed")
        require(health() == before, "service check failed")
        emit(kind="restored", stock=True, onekvm_unchanged=True, temp_mc=temp(),
             seconds=round(time.monotonic()-start, 3), warnings=len(warnings() - prior))


if __name__ == "__main__":
    require(sys.argv[1:] in (["--check"], ["--run-030"]), "use --check or --run-030")
    with open("/run/n1-codec-hardware.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(verify_files(), sys.argv[1] == "--check")
