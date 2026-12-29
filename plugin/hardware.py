"""Local socket-activated GXL driver lease. No HTTP, media or session secrets."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
from time import monotonic, sleep

# Python runs this file isolated (-I), without the script folder on the path.
# Append only this verified, root-owned release.
sys.path.append(str(Path(__file__).resolve().parent))
import devices  # noqa: E402

# Modules of the standard modes. A bundle may carry its own copy. Both places
# hold the same pinned files.
RELEASE = Path(__file__).resolve().parent / "reference"
if not RELEASE.is_dir():
    RELEASE = Path("/opt/one-kvm/releases/gxl-dma-preview-6.18.65-20261203")
STOCK = Path("/lib/modules/6.18.65-ophub/kernel/drivers/staging/media/meson/vdec/meson-vdec.ko")
DEC, ENC = RELEASE / "meson-vdec.ko", RELEASE / "amvenc_avc.ko"
PARAMS = RELEASE / "encoder.parameters"
# Descriptors handed over per request, in this order. A direct mode sends the
# camera first. Device numbers are looked up by identity on every lease.
D, E, H = "decoder", "encoder", "heap"
HEAP = "/dev/dma_heap/linux,cma"
NODES = {b"P": (D, E), b"T": (D, E, H), b"D": (D, E), b"U": (D, E), b"H": (D, E), b"S": (E, H), b"M": (D, E, H),
         b"A": (D, E, H), b"V": (D, E), b"W": (D, E, H)}
HASHES = {
    DEC: "736a83bf918f053efdfafe58e86b4798093f7314a4e9013486bf3af2bb54b4c2",
    ENC: "f7bfb85aec40bb744b5c74101a4dc541f1605fa2baa4dec1f048edef522b442c",
    STOCK: "32de51c4dbec527ce39ddb15142f768a986da1c7d88023ea62a92110f4e5c9c2",
    PARAMS: "31f3c9520d30de81938993cfa388eac0be0248bae33fdbcc4811e71e188a987f",
    Path("/lib/firmware/meson/gx/vmjpeg_mc"): "fa99f5a7b12f95577c2ba9ff1697d8aa50524ec682df418f80de9f813dd87d34",
    Path("/lib/firmware/meson/venc/gxl_h264_enc.bin"): "edc596f81d0ff334595ed84172c5cce92769d0572999f1f735c0ef6269a909f6",
}

# This optional pair lives alongside this release, outside /lib/modules and
# outside OneKVM. No client-supplied paths, options or module names.
PROFILE = Path(__file__).resolve().parent / "profile"
FAST_DEC = PROFILE / "meson-vdec.ko"
FAST_ENC = PROFILE / "amvenc_avc.ko"
PROFILE_HASHES = {
    FAST_DEC: "8ebfdfb2999dac78663e61924a8df92177615c897a6d86107910e8c5c7e1009c",
    FAST_ENC: "3d0f1a59013c77e8cc91a97624aee5db47cca8d25e8bbca5cb4635e191885997",
    Path("/usr/src/linux-headers-6.18.65-ophub/.config"):
        "be8885f475468b9a0ae9c9ab936adada98374b4ded67a3caa9e4a40082fc8820",
    Path("/usr/src/linux-headers-6.18.65-ophub/Module.symvers"):
        "37241da18b946c93a872b0c1735095621d5fffef6f744f2f8e20e88726440b84",
}


# Optional encoder build with the adaptive IDR guard. package.py records its
# digest in this root-owned release. Without it, assist uses FAST_ENC.
GUARD_ENC = PROFILE / "amvenc_avc-guard.ko"
ARTIFACTS = PROFILE / "artifacts.json"
GUARD_FLAGS = "15"


def guard_digest():
    if not os.path.lexists(GUARD_ENC):
        return None
    value = json.loads(ARTIFACTS.read_text(encoding="ascii"))[GUARD_ENC.name]["sha256"]
    require(isinstance(value, str) and len(value) == 64, "guard digest missing")
    return value


def check_guard():
    """True when the guarded encoder is installed and intact."""
    expected = guard_digest()
    if expected is None:
        return False
    require(GUARD_ENC.is_file() and not GUARD_ENC.is_symlink() and digest(GUARD_ENC) == expected,
            "guard module mismatch")
    for field in ("name", "vermagic", "depends", "firmware"):
        require(command("modinfo", "-F", field, GUARD_ENC) == command("modinfo", "-F", field, ENC),
                "guard ABI mismatch")
    params = command("modinfo", "-F", "parm", GUARD_ENC)
    require("n1_stream_fps:" in params and "n1_risk_flags:" in params, "guard parameters missing")
    return True


def digest(path):
    with path.open("rb") as artifact:
        return hashlib.file_digest(artifact, "sha256").hexdigest()


def check_profile():
    for path, expected in PROFILE_HASHES.items():
        require(path.is_file() and not path.is_symlink(), "profile artifact absent")
        require(digest(path) == expected, "profile mismatch")
    for module, reference in ((FAST_DEC, DEC), (FAST_ENC, ENC)):
        for field in ("name", "vermagic", "depends", "firmware"):
            require(command("modinfo", "-F", field, module) == command("modinfo", "-F", field, reference),
                    "profile ABI mismatch")
    require("mjpeg_pscale_filter:" in command("modinfo", "-F", "parm", FAST_DEC)
            and "n1_stream_fps:" in command("modinfo", "-F", "parm", FAST_ENC), "missing profile")
    require(not any(Path("/sys/module/amvenc_avc", name).exists() for name in ("refcnt", "parameters")),
            "encoder already loaded")


def memory_ready():
    # Free CMA alone understates reclaimable pages. Reject low total memory
    # or an undersized CMA reservation, never force compaction or drop caches.
    mem = {k: int(v.split()[0]) for k, v in
           (line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())}
    return mem.get("MemAvailable", 0) >= 128 * 1024 and mem.get("CmaTotal", 0) >= 64 * 1024


def command(*args):
    return subprocess.check_output(args, timeout=4, stdin=subprocess.DEVNULL, text=True).strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def loaded(module):
    return Path("/sys/module", module).exists()


def baseline():
    require(not loaded("amvenc_avc"), "encoder already present")
    require(not Path("/sys/module/meson_vdec/parameters/mjpeg_test_422").exists(), "unexpected decoder")
    # The settled stock driver can have any free number.
    return command("v4l2-ctl", "-d", devices.codec(devices.DECODER).path, "--list-formats-out")


def built_from(module, path):
    """Compare the running module's GNU build ID with a verified file."""
    try:
        note = Path("/sys/module", module, "notes/.note.gnu.build-id").read_bytes()
    except OSError:
        return False
    return len(note) >= 32 and note in path.read_bytes()


def recover():
    """Return a stock decoder after a broker died in the middle of a lease.

    Call only with the lease lock held. Touches nothing except modules that
    provably came from this release, are unused, and the pinned stock driver.
    """
    if loaded("meson_vdec") and not loaded("amvenc_avc") and \
            not Path("/sys/module/meson_vdec/parameters/mjpeg_test_422").exists():
        return False
    for path, expected in HASHES.items():
        require(digest(path) == expected, "checksum mismatch")
    encoders, decoders = [ENC, FAST_ENC], [DEC, FAST_DEC]
    if guard_digest() is not None:
        encoders.append(GUARD_ENC)
    for module, files in (("amvenc_avc", encoders), ("meson_vdec", decoders)):
        if loaded(module):
            require(any(built_from(module, f) for f in files if f.is_file()),
                    "unknown " + module + " build is loaded")
            unload(module)
    command("insmod", STOCK)
    command("udevadm", "settle", "--timeout=2")
    require("MJPG" not in baseline(), "stock formats missing")
    print("Stock decoder recovered after an interrupted lease", flush=True)
    return True


def preflight():
    require(os.uname().release == "6.18.65-ophub" and os.uname().machine == "aarch64"
            and Path("/proc/device-tree/model").read_bytes().rstrip(b"\0") == b"Phicomm N1", "wrong target")
    devices.camera()
    require(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) < 70000, "hot")
    for path, expected in HASHES.items():
        require(digest(path) == expected, "checksum mismatch")
    require(len({command("modinfo", "-F", "vermagic", p) for p in (STOCK, DEC, ENC)}) == 1, "ABI mismatch")
    formats = baseline()
    require("MJPG" not in formats and int(Path("/sys/module/meson_vdec/refcnt").read_text()) == 0,
            "decoder busy")
    return formats


def unload(module):
    # Never force removal. A dying engine can hold the last FD for a moment.
    for _ in range(30):
        if not Path("/sys/module", module).exists():
            return
        if Path("/sys/module", module, "refcnt").read_text().strip() == "0":
            command("rmmod", module)
            return
        sleep(.1)
    raise RuntimeError("codec still busy")


def open_node(node):
    """Open a sysfs-identified node and prove that the descriptor is that device."""
    fd = os.open(node.path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        device = os.fstat(fd).st_rdev
        require((node.sysfs / "dev").read_text().strip() == node.dev
                == f"{os.major(device)}:{os.minor(device)}", "device node was renumbered")
        return fd
    except BaseException:
        os.close(fd)
        raise


def reserve_camera(shared=False):
    # Fixed aarch64 Linux UAPI. No VIDIOC_S_FMT, S_PARM or STREAMON here.
    card = devices.camera()
    check = subprocess.run(["fuser", *card.paths], capture_output=True, timeout=3,
                           env=dict(os.environ, LC_ALL="C"))
    # On this N1 psmisc checks network sockets even for file targets. The
    # broker deliberately forbids INET. Match only the exact diagnostic seen
    # in its sandbox. A PID, any other error or failed REQBUFS still vetoes use.
    socket_notice = b"Cannot open a network socket.\n" * 3
    require(check.returncode == 1 and not check.stdout and check.stderr in (b"", socket_notice),
            "camera busy or unknown")
    fd = open_node(card)
    try:
        # Pin the verified node and get exclusive buffer ownership on this open
        # file description. Engine REQBUFS on the same fd replaces unmapped slots.
        cap = bytearray(104)
        fcntl.ioctl(fd, 0x80685600, cap)  # VIDIOC_QUERYCAP
        caps = struct.unpack_from("I", cap, 88)[0]
        # Capture plus streaming. The metadata node lacks VIDEO_CAPTURE.
        require(cap[:16].rstrip(b"\0") == b"uvcvideo" and caps & 0x04000001 == 0x04000001,
                "unexpected camera")
        fmt = bytearray(208)
        struct.pack_into("I", fmt, 0, 1)
        fcntl.ioctl(fd, 0xc0d05604, fmt)  # VIDIOC_G_FMT
        require(struct.unpack_from("II4s", fmt, 8) == (1920, 1080, b"MJPG"), "requires 1080p MJPEG")
        parm = bytearray(204)
        struct.pack_into("I", parm, 0, 1)
        fcntl.ioctl(fd, 0xc0cc5615, parm)  # VIDIOC_G_PARM
        num, den = struct.unpack_from("II", parm, 12)
        require(num > 0 and den == 30 * num, "requires 30 fps")
        if shared:
            size = struct.unpack_from("I", fmt, 28)[0]
            require(0 < size <= 4 << 20, "unsupported MJPEG size")
        # Reserve in the same memory mode the engine will use. Do not switch
        # ownership or release the queue between this check and FD transfer.
        request = bytearray(struct.pack("5I", 2, 1, 4 if shared else 1, 0, 0))
        fcntl.ioctl(fd, 0xc0145608, request)  # VIDIOC_REQBUFS, VIDEO_CAPTURE, MMAP
        count, kind, memory = struct.unpack_from("III", request)
        require(kind == 1 and memory == (4 if shared else 1), "wrong camera queue")
        require(count == 2 if shared else 2 <= count <= 4, "unexpected camera buffers")
        return fd
    except BaseException:
        os.close(fd)
        raise


def restore(original, decoder, encoder):
    """Undo every step even if an earlier one fails. Report the first failure."""
    first = None
    steps = [(unload, "amvenc_avc")] if encoder else []
    steps += [(unload, "meson_vdec")] if decoder else []
    for step, module in steps:
        try:
            step(module)
        except Exception as exc:
            first = first or exc
    try:
        command("insmod", STOCK)
    except Exception as exc:
        first = first or exc
    if first:
        raise first
    command("udevadm", "settle", "--timeout=2")
    require(baseline() == original, "baseline restore check failed")
    print("GXL baseline restored", flush=True)


def lease(peer, mode):
    original = preflight()
    tuned = mode in (b"P", b"T", b"A", b"V", b"W")
    rate = "60" if mode == b"T" else "30"
    guarded = False
    if tuned:
        check_profile()
        guarded = mode in (b"A", b"W") and check_guard()
        if not memory_ready():
            peer.sendall(b"C")
            return
    params = PARAMS.read_text().split()
    decoder = encoder = removed = False
    handles = []
    try:
        if mode in (b"U", b"D", b"V", b"W"):
            try:
                handles.append(reserve_camera(shared=mode == b"D"))
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                peer.sendall(b"B")
                return
        command("rmmod", "meson_vdec")
        removed = True
        if tuned:
            command("insmod", FAST_DEC, "mjpeg_test_422=1", "mjpeg_pscale_filter=3")
        else:
            command("insmod", DEC, "mjpeg_test_422=1")
        decoder = True
        extra = [f"n1_stream_fps={rate}"] if tuned else []
        if guarded:
            extra.append("n1_risk_flags=" + GUARD_FLAGS)
        command("insmod", GUARD_ENC if guarded else FAST_ENC if tuned else ENC, *params, *extra)
        encoder = True
        if tuned:
            values = Path("/sys/module/amvenc_avc/parameters")
            require(Path("/sys/module/meson_vdec/parameters/mjpeg_pscale_filter").read_text().strip() == "3"
                    and (values / "n1_stream_fps").read_text().strip() == rate
                    and (not guarded or (values / "n1_risk_flags").read_text().strip() == GUARD_FLAGS),
                    "profile readback mismatch")
        command("udevadm", "settle", "--timeout=2")
        nodes = {D: devices.codec(devices.DECODER), E: devices.codec(devices.ENCODER)}
        require("MJPG" in command("v4l2-ctl", "-d", nodes[D].path, "--list-formats-out")
                and "YM12" in command("v4l2-ctl", "-d", nodes[E].path, "--list-formats-out")
                and "H264" in command("v4l2-ctl", "-d", nodes[E].path, "--list-formats"), "wrong codec formats")
        for role in NODES[mode]:
            handles.append(os.open(HEAP, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW) if role == H
                           else open_node(nodes[role]))
        socket.send_fds(peer, [b"K"], handles)
        for fd in handles:
            os.close(fd)
        handles.clear()
        peer.settimeout(1)
        while not stopping:
            try:
                if peer.recv(1) != b".":
                    break
            except socket.timeout:
                continue
    finally:
        for fd in handles:
            os.close(fd)
        if removed:
            restore(original, decoder, encoder)


def authorized(peer):
    pid, uid, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return uid != 0 and Path(f"/proc/{pid}/cgroup").read_text().strip() == "0::/system.slice/n1-codec.service" and (
        command("systemctl", "show", "-p", "MainPID", "--value", "n1-codec.service") == str(pid))


stopping = False


def stop(*_):
    global stopping
    stopping = True


def locked(lock, seconds=3):
    """A finished lease may still be in its last recovery check for a moment."""
    deadline = monotonic() + seconds
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if monotonic() >= deadline:
                return False
            sleep(.1)


def serve(peer, mode):
    if mode == b"X":
        recover()
        require("MJPG" not in baseline(), "stock formats missing")
        peer.sendall(b"R")
        return
    recover()
    try:
        lease(peer, mode)
    except Exception as exc:
        # An allocation failure and a failed handback need different
        # actions. Only acknowledge a failed start if stock is verified.
        try:
            require("MJPG" not in baseline(), "stock formats missing")
            missing = isinstance(exc, devices.DeviceError) and exc.code.startswith("camera_")
            peer.sendall(b"N" if missing else b"F")
        except Exception:
            pass
        raise
    try:
        peer.sendall(b"R")
    except OSError:
        pass


LOCK = "/run/n1-codec-hardware.lock"


def main():
    if sys.argv[1:] in (["--check"], ["--check-profile"]):
        preflight()
        if sys.argv[1:] == ["--check-profile"]:
            check_profile()
            check_guard()
            require(memory_ready(), "not enough available memory")
        print("Baseline and hashes verified")
        return
    if sys.argv[1:] == ["--recover"]:
        # Runs after every broker exit. The common case must stay cheap and
        # must not take the lock from a lease that is active or starting.
        with open(LOCK, "a") as lock:
            if locked(lock, 0):
                recover()
        return
    require(not sys.argv[1:], "unknown argument")
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with socket.socket(fileno=0) as peer:
        peer.settimeout(2)
        require(authorized(peer), "unexpected peer")
        mode = peer.recv(1)
        if mode == b"?":
            peer.sendall(b"Y")
            return
        require(mode in NODES or mode == b"X", "bad mode")
        with open(LOCK, "a") as lock:
            if not locked(lock):
                peer.sendall(b"L")
                return
            serve(peer, mode)


if __name__ == "__main__":
    main()
