"""Verify, activate, or roll back a paired N1 plugin bundle without starting a stream.

Use only from an operator-owned, authenticated bundle. The digest file detects
damage. It does not establish the origin of an untrusted bundle.
"""
from contextlib import closing
import argparse
import fcntl
import hashlib
from http.client import HTTPConnection
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import time

ROOT = Path("/opt/n1-codec-service")
CURRENT = ROOT / "current"
OLD = ROOT / "releases/ea3fae1"
FIRST = ROOT / "releases/plugin-034fd40d155a"
FIRST_HASH = "b96fd7c009e10d30668602adc6cfd42d823938599cbf5f13d1ac6cabeeab4453"
PRE_STUDIO = ROOT / "releases/plugin-01e692e77660"
PRE_STUDIO_HASH = "8cf0de6bcb290efff72556322a598a181f1447571aaa4660eecef953029019b1"
ARTIFACTS = ("n1-codec-engine-arm64", "profile/amvenc_avc.ko", "profile/meson-vdec.ko")
EXTRA = Path("/etc/systemd/system/n1-codec.service.d/zzz-verified-profiles.conf")
DIRECT = EXTRA.with_name("zz-direct-uvc.conf")
HERE = Path(__file__).resolve().parent
OLD_HASH = "f996e01da94c2e6d52db7bdd7464a8e6290812db41a42a39cc049bf3537bc528"
DIRECT_HASH = "b116afb909e393e01302ef99592bf4c5d52e05e08c9ac8749cff8002ce0df6c2"
COMMON = ("control.py", "monitor.py", "mjpeg_source.py", "hardware.py",
          "n1-codec-engine-arm64", "web/app.js", "web/style.css", "web/index.html")
FILES = (*COMMON, "profile/amvenc_avc.ko", "profile/meson-vdec.ko",
         "zzz-verified-profiles.conf", "upgrade.py", "commit")
UNIT = "n1-codec.service"
LOCK = Path("/run/n1-codec-hardware.lock")
SANDBOX = ("IPAddressAllow", "IPAddressDeny", "PrivateDevices", "ProtectKernelModules",
           "NoNewPrivileges", "RestrictAddressFamilies", "DynamicUser", "ProtectSystem",
           "ProtectHome", "PrivateTmp")


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def trusted(file):
    meta = file.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_uid == 0 and not meta.st_mode & 0o022,
            "invalid ownership or permissions for " + file.name)


def shell(*command):
    return subprocess.check_output(command, text=True, timeout=25, stdin=subprocess.DEVNULL).strip()


def verify(root, files, *, as_root=True):
    if as_root:
        trusted(root / "SHA256SUMS")
    records = set()
    for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        key, sep, name = line.partition("  ")
        require(sep and name in files and name not in records and re.fullmatch("[0-9a-f]{64}", key),
                "invalid manifest")
        src = root / name
        require(src.resolve(strict=True) == root.resolve() / name, "unexpected symlink")
        if as_root:
            trusted(src)
        require(digest(src) == key, "file digest mismatch for " + name)
        records.add(name)
    require(records == set(files), "incomplete manifest")


def baseline():
    require(not OLD.is_symlink() and digest(OLD / "SHA256SUMS") == OLD_HASH, "unsupported previous release")
    trusted(DIRECT)
    require(digest(DIRECT) == DIRECT_HASH, "existing direct profile differs")
    verify(OLD, COMMON)


def property_value(key):
    return shell("systemctl", "show", UNIT, "-p", key, "--value")


def protection():
    return shell("systemctl", "show", UNIT, *["--property=" + key for key in SANDBOX])


def address():
    lines = Path("/etc/default/n1-codec").read_text(encoding="ascii").splitlines()
    hosts = [v.split("=",1)[1].strip() for v in lines if v.startswith("N1_CODEC_BIND=")]
    require(len(hosts) == 1, "missing codec bind address")
    host = ipaddress.ip_address(hosts[0])
    require(host.version == 4 and host.is_private and not host.is_unspecified, "expected local IPv4 bind")
    return str(host)


def request(host, port, route, expected=200, post=False, origin=None):
    with closing(HTTPConnection(host, port, timeout=3)) as conn:
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        conn.request("POST" if post else "GET", route, body=b"{}" if post else None, headers=headers)
        response = conn.getresponse()
        require(response.status == expected, f"{route} returned {response.status}")
        return response.read(1024 * 1024)


def identity():
    data = json.loads(request("127.0.0.1", 3389, "/api/health"))
    require(data.get("version") == "0.2.9" and data.get("status") == "ok", "OneKVM version or health")
    return shell("docker", "inspect", "-f",
                 "{{.Id}} {{.State.Status}} {{.State.StartedAt}} {{.RestartCount}}", "one-kvm")


def idle(host, enhanced, *, fresh=False):
    status = json.loads(request(host, 3390, "/api/status"))
    require(status["enabled"] and status["state"] == "idle" and not status["error"]
            and not status["active_capture"] and not status["process"]
            and status["direct_enabled"] and not status["direct_active"], "busy or unavailable")
    if enhanced:
        require(status["version"] == "2026.12.27" and status["lease"] in ("idle", "restored")
                and status["kbps"] == 3000 and status["hybrid60_enabled"] and status["hardware30_enabled"]
                and not status["hybrid60_active"] and not status["hardware30_active"]
                and not status["summary"], "unexpected controller state")
        if fresh:
            require(status["lease"] == "idle" and not status["last_run"] and not status["generation"],
                    "unexpected startup state")
        for key in ("viewer_trial_seconds", "shared_trial_seconds", "fixed_import_seconds"):
            require(status[key] == 0, "test mode active")
    return status


def stock():
    require(Path("/sys/module/meson_vdec").is_dir() and not Path("/sys/module/amvenc_avc").exists()
            and not Path("/sys/module/meson_vdec/parameters/mjpeg_test_422").exists(),
            "stock video modules not ready")
    proc = subprocess.run(["fuser", "/dev/video1", "/dev/video2"], capture_output=True, timeout=3)
    require(proc.returncode == 1 and not proc.stdout and not proc.stderr, "camera busy or unknown")
    state = shell("v4l2-ctl", "-d", "/dev/video1", "--get-fmt-video", "--get-parm")
    require(all(s in state for s in ("1920/1080", "MJPG", "30.000 (30/1)")), "expected idle MJPEG 1080p30")
    return state


def stopped_experiments():
    active = shell("systemctl", "list-units", "n1-validation-*.service", "n1-codec-hardware@*.service",
                   "--state=active", "--no-legend")
    require(not active, "active video test or broker")


def healthy(host, release, expected, protection_before, camera_before):
    enhanced = release != OLD
    require(CURRENT.resolve() == release, "activation link mismatch")
    require(protection() == protection_before, "sandbox changed")
    for unit in (UNIT, "n1-codec-hardware.socket"):
        require(shell("systemctl", "is-active", unit) == "active", "unit unavailable")
    require(shell("systemctl", "is-enabled", UNIT) == "enabled", "autostart unavailable")
    if enhanced:
        require(property_value("LimitNICE") == "25" and property_value("LimitNICESoft") == "0",
                "scheduling allowance mismatch")
    for _ in range(20):
        try:
            idle(host, enhanced, fresh=True)
            break
        except (OSError, RuntimeError):
            time.sleep(.4)
    else:
        raise RuntimeError("controller did not return to idle")
    for url, name in (("/", "index.html"), ("/app.js", "app.js"), ("/style.css", "style.css")):
        require(request(host, 3390, url) == (release / "web" / name).read_bytes(), "stale asset")
    request(host, 3390, "/api/source", 401)
    # Empty body, no session and no mode. These checks cannot request a stream.
    request(host, 3390, "/api/start", 403, True)
    request(host, 3390, "/api/start", 401, True, f"http://{host}:3390")
    require(identity() == expected, "OneKVM identity or status changed")
    require(stock() == camera_before, "unexpected camera change")


def activate_link(path):
    with tempfile.TemporaryDirectory(prefix=".switch-", dir=ROOT) as temp:
        new = Path(temp) / "current"
        new.symlink_to(path)
        new.replace(CURRENT)


def install_config(release):
    # Commit only a complete file. A concurrent operator override takes precedence.
    with tempfile.NamedTemporaryFile(dir=EXTRA.parent, prefix=".plugin-") as output:
        output.write((release / EXTRA.name).read_bytes())
        output.flush()
        os.fchmod(output.fileno(), 0o644)
        os.fsync(output.fileno())
        os.link(output.name, EXTRA)


def set_version(release, fallback):
    require(CURRENT.is_symlink() and CURRENT.resolve() == fallback, "current link changed")
    if release == OLD:
        require(not EXTRA.is_symlink(), "unexpected drop-in link")
        if EXTRA.exists():
            require(EXTRA.read_bytes() == (fallback / EXTRA.name).read_bytes(), "drop-in changed")
            EXTRA.unlink()
    elif fallback == OLD:
        install_config(release)
    else:
        require(digest(release / EXTRA.name) == digest(fallback / EXTRA.name) == digest(EXTRA),
                "configuration changed between plugin versions")
    if OLD in (release, fallback):
        shell("systemctl", "daemon-reload")
    activate_link(release)
    shell("systemctl", "restart", UNIT)


def installed(release, previous, manifest):
    require(not release.is_symlink() and release.is_dir(), "unexpected release path")
    for subdir in (release, release / "profile", release / "web"):
        st = subdir.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022, "unsafe directory")
    require((release / "previous").is_symlink() and (release / "previous").resolve() == previous,
            "incorrect rollback link")
    verify(release, FILES)
    require(digest(release / "SHA256SUMS") == manifest, "release differs")


def staged(release, previous):
    if not os.path.lexists(release):
        return False
    installed(release, previous, digest(HERE / "SHA256SUMS"))
    return True


def copy_artifact(source, previous, dest, mode):
    # Only immutable previously verified binaries can be reused. Do not modify
    # metadata or contents of the file after linking. Fail closed on any drift.
    old = previous / source.name
    trusted(old)
    require(stat.S_IMODE(old.stat().st_mode) == mode and digest(source) == digest(old),
            "unexpected artifact change")
    os.link(old, dest, follow_symlinks=False)


def stage(release, previous):
    if staged(release, previous):
        return
    required = sum((HERE / name).stat().st_size for name in FILES
                   if previous == OLD or name not in ARTIFACTS) + (8 << 20)
    require(shutil.disk_usage(ROOT).free > required, "space required for rollback-safe installation")
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=ROOT / "releases") as temp:
        target = Path(temp) / "new"
        target.mkdir(mode=0o755)
        (target / "web").mkdir(mode=0o755)
        (target / "profile").mkdir(mode=0o700)
        for name in (*FILES, "SHA256SUMS"):
            dest = target / name
            mode = 0o600 if name.endswith(".ko") else 0o755 if name == "n1-codec-engine-arm64" else 0o644
            if previous != OLD and name in ARTIFACTS:
                copy_artifact(HERE / name, (previous / name).parent, dest, mode)
            else:
                shutil.copyfile(HERE / name, dest)
                dest.chmod(mode)
        verify(target, FILES)
        (target / "previous").symlink_to(previous)
        shell("/usr/bin/python3", "-IB", str(target / "hardware.py"), "--check-profile")
        target.rename(release)


def verify_previous(previous, candidate):
    supported = (OLD, FIRST, PRE_STUDIO)
    require(previous in supported and candidate not in supported, "unsupported predecessor")
    baseline()
    if previous == OLD:
        return
    installed(FIRST, OLD, FIRST_HASH)
    if previous == PRE_STUDIO:
        installed(PRE_STUDIO, FIRST, PRE_STUDIO_HASH)
    # Only the three UI assets and release metadata may change from 01e692e.
    # Upgrading from 034fd40 also updates an MJPEG error message.
    allowed = {"web/index.html", "web/app.js", "web/style.css", "upgrade.py", "commit"}
    if previous == FIRST:
        allowed.add("mjpeg_source.py")
    for name in FILES:
        if name not in allowed:
            require(digest(HERE / name) == digest(previous / name), "unexpected runtime change: " + name)


def upgrade(action):
    require(os.geteuid() == 0, "run on the target as root")
    require(os.uname().release == "6.18.65-ophub" and os.uname().machine == "aarch64", "kernel mismatch")
    require(Path("/proc/device-tree/model").read_bytes().rstrip(b"\0") == b"Phicomm N1", "model mismatch")
    require((ROOT / "releases").resolve() == ROOT / "releases" and CURRENT.is_symlink(), "unexpected layout")
    verify(HERE, FILES)
    commit = (HERE / "commit").read_text(encoding="ascii").strip()
    require(re.fullmatch("[0-9a-f]{40}", commit), "missing revision")
    candidate = ROOT / "releases" / ("plugin-" + commit[:12])
    rollback = action == "rollback"
    previous = (candidate / "previous").resolve() if rollback else CURRENT.resolve()
    old, new = (candidate, previous) if rollback else (previous, candidate)
    require(CURRENT.resolve() == old, "unexpected running release")
    verify_previous(previous, candidate)
    if old == OLD:
        require(not os.path.lexists(EXTRA), "profile override exists")
    else:
        trusted(EXTRA)
        require(digest(EXTRA) == digest(HERE / EXTRA.name), "profile override differs")
    ready = staged(candidate, previous)
    if rollback:
        require(HERE == candidate and ready, "use the installed rollback script")
    else:
        shell("/usr/bin/python3", "-IB", str(HERE / "hardware.py"), "--check-profile")
    require(shell("systemctl", "is-enabled", UNIT) == "enabled", "expected auto-start")
    require(shell("systemctl", "is-active", UNIT) == "active", "expected active controller")
    require(shell("systemctl", "is-active", "n1-codec-hardware.socket") == "active", "missing broker")
    host = address()
    camera = stock()
    before = identity()
    guards = protection()
    idle(host, old != OLD)
    stopped_experiments()
    print("Verified release, baseline, camera, broker and OneKVM health", flush=True)
    if action == "check":
        return
    if not rollback:
        stage(candidate, previous)
        require(staged(candidate, previous), "incomplete release")
    switch(host, candidate, old, new, before, guards, camera)


def switch(host, candidate, old, new, before, guards, camera):
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        idle(host, old != OLD)
        require(stock() == camera and identity() == before, "baseline changed during staging")
        require(CURRENT.resolve() == old, "concurrent switch")
        try:
            set_version(new, old)
            healthy(host, new, before, guards, camera)
        except BaseException:
            print("Activation failed, checking restoration", flush=True)
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, signal.SIG_IGN)
            # The error can occur on either side of the atomic symlink swap.
            require(CURRENT.resolve() in (new, old), "operator changed the release")
            if CURRENT.resolve() == new:
                set_version(old, new)
            else:
                if old == OLD:
                    if EXTRA.exists() and not EXTRA.is_symlink() and digest(EXTRA) == digest(HERE / EXTRA.name):
                        EXTRA.unlink()
                elif new == OLD and not os.path.lexists(EXTRA):
                    install_config(candidate)
                if OLD in (old, new):
                    shell("systemctl", "daemon-reload")
                shell("systemctl", "restart", UNIT)
            healthy(host, old, before, guards, camera)
            print("Verified automatic rollback", flush=True)
            raise
    print("Verified", new.name, "idle, stock video drivers, unchanged OneKVM", flush=True)


def interrupted(*_):
    raise InterruptedError("interrupted")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("check", "install", "rollback"))
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, interrupted)
    os.umask(0o022)
    upgrade(cli.parse_args().action)
