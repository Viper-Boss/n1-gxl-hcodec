"""Install, upgrade, roll back, remove or inspect the N1 plugin without starting a stream.

Use only from an operator-owned, authenticated bundle. The digest file detects
damage. It does not establish the origin of an untrusted bundle. OneKVM, the
kernel, the boot modules and the firmware are read and never changed.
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
import sys
import tempfile
import time

sys.path.append(str(Path(__file__).resolve().parent))  # python3 -I leaves it out
import devices  # noqa: E402

ROOT = Path("/opt/n1-codec-service")
CURRENT = ROOT / "current"
OLD = ROOT / "releases/ea3fae1"
FIRST = ROOT / "releases/plugin-034fd40d155a"
FIRST_HASH = "b96fd7c009e10d30668602adc6cfd42d823938599cbf5f13d1ac6cabeeab4453"
PRE_STUDIO = ROOT / "releases/plugin-01e692e77660"
PRE_STUDIO_HASH = "8cf0de6bcb290efff72556322a598a181f1447571aaa4660eecef953029019b1"
STUDIO = ROOT / "releases/plugin-e5af184be033"
STUDIO_HASH = "005bfbc17446b4ecd4833da876f4b5530940e0767eb319f12c4afda283e4169a"
# Releases from before the generic installer, each with its only valid
# predecessor and pinned manifest.
LEGACY = {FIRST: (OLD, FIRST_HASH), PRE_STUDIO: (FIRST, PRE_STUDIO_HASH), STUDIO: (PRE_STUDIO, STUDIO_HASH)}
ARTIFACTS = ("n1-codec-engine-arm64", "profile/amvenc_avc.ko", "profile/meson-vdec.ko")
EXTRA = Path("/etc/systemd/system/n1-codec.service.d/zzz-verified-profiles.conf")
DIRECT = EXTRA.with_name("zz-direct-uvc.conf")
HERE = Path(__file__).resolve().parent
OLD_HASH = "f996e01da94c2e6d52db7bdd7464a8e6290812db41a42a39cc049bf3537bc528"
DIRECT_HASH = "b116afb909e393e01302ef99592bf4c5d52e05e08c9ac8749cff8002ce0df6c2"
COMMON = ("control.py", "monitor.py", "mjpeg_source.py", "hardware.py",
          "n1-codec-engine-arm64", "web/app.js", "web/style.css", "web/index.html")
LEGACY_FILES = (*COMMON, "profile/amvenc_avc.ko", "profile/meson-vdec.ko",
                "zzz-verified-profiles.conf", "upgrade.py", "commit")
UNITS = Path("/etc/systemd/system")
# Source in the bundle and destination. Only a new installation writes them.
UNIT_FILES = {"systemd/n1-codec.service": "n1-codec.service",
              "systemd/n1-codec-hardware.socket": "n1-codec-hardware.socket",
              "systemd/n1-codec-hardware@.service": "n1-codec-hardware@.service",
              "systemd/on-demand.conf": "n1-codec.service.d/on-demand.conf"}
# Option of the operator. Sorts after EXTRA and replaces its command line.
ASSIST_SOURCE = "systemd/zzzz-cpu-assist.conf"
ASSIST = EXTRA.with_name("zzzz-cpu-assist.conf")
LAN = EXTRA.with_name("lan-access.conf")
DEFAULTS = Path("/etc/default/n1-codec")
CATALOG = "profile/artifacts.json"
FILES = (*LEGACY_FILES, "devices.py", CATALOG, ASSIST_SOURCE, *UNIT_FILES)
OPTIONAL = ("profile/amvenc_avc-guard.ko", "reference/meson-vdec.ko", "reference/amvenc_avc.ko",
            "reference/encoder.parameters")
UNIT = "n1-codec.service"
LOCK = Path("/run/n1-codec-hardware.lock")
MAX_CHAIN = 16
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


def manifest(root):
    """Names and digests of a release. Every name is a plain relative path."""
    records = {}
    for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        key, sep, name = line.partition("  ")
        require(sep and name not in records and re.fullmatch("[0-9a-f]{64}", key)
                and re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9@_.-]*/)?[A-Za-z0-9][A-Za-z0-9@_.-]*", name),
                "invalid manifest")
        records[name] = key
    return records


def verify(root, files, *, optional=(), as_root=True):
    if as_root:
        trusted(root / "SHA256SUMS")
    records = manifest(root)
    require(set(files) <= set(records) <= {*files, *optional}, "incomplete or invalid manifest")
    for name, key in records.items():
        src = root / name
        require(src.resolve(strict=True) == root.resolve() / name, "unexpected symlink")
        if as_root:
            trusted(src)
        require(digest(src) == key, "file digest mismatch for " + name)
    return records


def catalog(root):
    """Digests and hardware test status of the engine and the optional module."""
    entries = json.loads((root / CATALOG).read_text(encoding="ascii"))
    require(isinstance(entries, dict), "invalid artifact catalog")
    engine, guard = "n1-codec-engine-arm64", "amvenc_avc-guard.ko"
    paths = {engine: root / engine}
    if (root / "profile" / guard).exists():
        paths[guard] = root / "profile" / guard
    require(set(entries) == set(paths), "artifact catalog does not match the bundle")
    for name, path in paths.items():
        entry = entries[name]
        require(isinstance(entry, dict) and entry.get("sha256") == digest(path)
                and type(entry.get("verified_on_hardware")) is bool, "artifact catalog mismatch for " + name)
    return entries


def version(root):
    found = re.search(r'^VERSION = "([0-9.]+)"$', (root / "control.py").read_text(encoding="utf-8"), re.M)
    require(found, "release has no version")
    return found[1]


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


def idle(host, release, *, fresh=False, maintenance=False):
    status = json.loads(request(host, 3390, "/api/status"))
    quiet = status["state"] == "idle" and not status["error"]
    ended = (maintenance and not fresh and status["state"] == "error"
             and status.get("maintenance_ready") is True and status.get("lease") in ("idle", "restored")
             and not status.get("recovery") and not status.get("assist30_active"))
    require(status["enabled"] and (quiet or ended)
            and not status["active_capture"] and not status["process"]
            and status["direct_enabled"] and not status["direct_active"], "busy or unavailable")
    if release != OLD:
        expected = version(release)
        require(status["version"] == expected and status["lease"] in ("idle", "restored")
                and status["kbps"] == 3000 and status["hybrid60_enabled"] and status["hardware30_enabled"]
                and not status["hybrid60_active"] and not status["hardware30_active"]
                and not status["summary"], "unexpected controller state")
        if fresh:
            require(status["lease"] == "idle" and not status["last_run"] and not status["generation"],
                    "unexpected startup state")
            if (release / ASSIST_SOURCE).is_file():
                require(status.get("assist30_enabled") is os.path.lexists(ASSIST)
                        and not status.get("assist30_active"), "CPU assist profile mismatch")
        for key in ("viewer_trial_seconds", "shared_trial_seconds", "fixed_import_seconds"):
            require(status[key] == 0, "test mode active")
    return status


def verify_layout(release):
    # Pre-discovery brokers hard-code the decoder, stream and metadata nodes.
    # A healthy HTTP service cannot tell us whether that broker can take a lease.
    if release == OLD or release in LEGACY:
        require(devices.camera().paths == ["/dev/video1", "/dev/video2"]
                and devices.codec("meson-video-decoder").path == "/dev/video0",
                "legacy release needs fixed video nodes: decoder 0, camera 1, metadata 2")


def stock():
    require(Path("/sys/module/meson_vdec").is_dir() and not Path("/sys/module/amvenc_avc").exists()
            and not Path("/sys/module/meson_vdec/parameters/mjpeg_test_422").exists(),
            "stock video modules not ready")
    card = devices.camera()
    proc = subprocess.run(["fuser", *card.paths], capture_output=True, timeout=3)
    require(proc.returncode == 1 and not proc.stdout and not proc.stderr, "camera busy or unknown")
    state = shell("v4l2-ctl", "-d", card.path, "--get-fmt-video", "--get-parm")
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
    for _ in range(40):
        try:
            idle(host, release, fresh=True)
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
    verify_layout(release)


def activate_link(path):
    with tempfile.TemporaryDirectory(prefix=".switch-", dir=ROOT) as temp:
        new = Path(temp) / "current"
        new.symlink_to(path)
        new.replace(CURRENT)


def create_file(path, data):
    # Commit only a complete file. A concurrent operator override takes precedence.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".plugin-") as output:
        output.write(data)
        output.flush()
        os.fchmod(output.fileno(), 0o644)
        os.fsync(output.fileno())
        os.link(output.name, path)


def install_config(release):
    create_file(EXTRA, (release / EXTRA.name).read_bytes())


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


def check_directories(release, names):
    require(not release.is_symlink() and release.is_dir(), "unexpected release path")
    for subdir in {release, *(release / Path(name).parent for name in names)}:
        st = subdir.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022, "unsafe directory")


def linked(release):
    """The release to roll back to, or None for a first installation."""
    link = release / "previous"
    if not os.path.lexists(link):
        return None
    require(link.is_symlink(), "incorrect rollback link")
    return link.resolve(strict=True)


def installed(release, previous, expected):
    """Verify a pinned release from before the generic installer."""
    check_directories(release, LEGACY_FILES)
    require(linked(release) == previous, "incorrect rollback link")
    verify(release, LEGACY_FILES)
    require(digest(release / "SHA256SUMS") == expected, "release differs")


def verify_release(release, depth=MAX_CHAIN):
    """Verify a release and everything it can be rolled back to."""
    require(depth > 0, "rollback chain too long")
    if release == OLD:
        baseline()
    elif release in LEGACY:
        previous, expected = LEGACY[release]
        installed(release, previous, expected)
        verify_release(previous, depth - 1)
    else:
        require(release.parent == ROOT / "releases" and re.fullmatch("plugin-[0-9a-f]{12}", release.name),
                "unsupported release")
        records = manifest(release)
        check_directories(release, records)
        # A later installer may add files. The names come from the release.
        require({*LEGACY_FILES, CATALOG} <= set(records), "incomplete or invalid manifest")
        verify(release, records)
        catalog(release)
        previous = linked(release)
        if previous is not None:
            verify_release(previous, depth - 1)


def staged(release, previous):
    if not os.path.lexists(release):
        return False
    check_directories(release, FILES)
    require(linked(release) == previous, "incorrect rollback link")
    verify(release, FILES, optional=OPTIONAL)
    require(digest(release / "SHA256SUMS") == digest(HERE / "SHA256SUMS"), "release differs")
    return True


def copy_artifact(source, previous, dest, mode):
    """Share an identical immutable binary with the previous release."""
    old = previous / source.name if previous else None
    if old is None or not old.is_file() or digest(source) != digest(old):
        shutil.copyfile(source, dest)
        dest.chmod(mode)
        return
    # Do not modify metadata or contents of the file after linking.
    trusted(old)
    require(stat.S_IMODE(old.stat().st_mode) == mode, "unexpected artifact mode")
    os.link(old, dest, follow_symlinks=False)


def stage(release, previous):
    if staged(release, previous):
        return
    names = (*manifest(HERE), "SHA256SUMS")
    required = sum((HERE / name).stat().st_size for name in names) + (8 << 20)
    require(shutil.disk_usage(ROOT).free > required, "space required for rollback-safe installation")
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=ROOT / "releases") as temp:
        target = Path(temp) / "new"
        target.mkdir(mode=0o755)
        for name in names:
            dest = target / name
            if not dest.parent.exists():
                dest.parent.mkdir(mode=0o700 if dest.parent.name in ("profile", "reference") else 0o755)
            mode = 0o600 if name.endswith(".ko") else 0o755 if name == "n1-codec-engine-arm64" else 0o644
            if name in ARTIFACTS:
                base = None if previous in (None, OLD) else (previous / name).parent
                copy_artifact(HERE / name, base, dest, mode)
            else:
                shutil.copyfile(HERE / name, dest)
                dest.chmod(mode)
        verify(target, FILES, optional=OPTIONAL)
        if previous is not None:
            (target / "previous").symlink_to(previous)
        shell("/usr/bin/python3", "-IB", str(target / "hardware.py"), "--check-profile")
        target.rename(release)


def unverified(entries):
    return sorted(name for name, entry in entries.items() if not entry["verified_on_hardware"])


def target_checks():
    require(os.geteuid() == 0, "run on the target as root")
    require(os.uname().release == "6.18.65-ophub" and os.uname().machine == "aarch64", "kernel mismatch")
    require(Path("/proc/device-tree/model").read_bytes().rstrip(b"\0") == b"Phicomm N1", "model mismatch")


def bundle():
    """Verify this bundle and return the release directory that it belongs in."""
    verify(HERE, FILES, optional=OPTIONAL)
    catalog(HERE)
    commit = (HERE / "commit").read_text(encoding="ascii").strip()
    require(re.fullmatch("[0-9a-f]{40}", commit), "missing revision")
    return ROOT / "releases" / ("plugin-" + commit[:12])


def accept(candidate, accepted):
    names = unverified(catalog(candidate))
    if names:
        print("Not verified on N1 hardware:", ", ".join(names), flush=True)
        require(accepted, "this bundle needs --accept-unverified")


def require_active_units():
    require(shell("systemctl", "is-enabled", UNIT) == "enabled", "expected auto-start")
    require(shell("systemctl", "is-active", UNIT) == "active", "expected active controller")
    require(shell("systemctl", "is-active", "n1-codec-hardware.socket") == "active", "missing broker")


def upgrade(action, accepted=False):
    target_checks()
    require((ROOT / "releases").resolve() == ROOT / "releases" and CURRENT.is_symlink(), "unexpected layout")
    candidate = bundle()
    rollback = action == "rollback"
    previous = linked(candidate) if rollback else CURRENT.resolve()
    require(previous is not None, "nothing to roll back to. Use uninstall")
    require(previous != candidate and candidate not in (OLD, *LEGACY), "this release is already active")
    old, new = (candidate, previous) if rollback else (previous, candidate)
    require(CURRENT.resolve() == old, "unexpected running release")
    verify_release(previous, MAX_CHAIN - 1)
    assist_present(HERE)
    if old == OLD:
        require(not os.path.lexists(EXTRA), "profile override exists")
    else:
        trusted(EXTRA)
        require(digest(EXTRA) == digest(HERE / EXTRA.name), "profile override differs")
    ready = staged(candidate, previous)
    if rollback:
        require(HERE == candidate and ready, "use the installed rollback script")
    else:
        if action == "install":
            accept(HERE, accepted)
        shell("/usr/bin/python3", "-IB", str(HERE / "hardware.py"), "--check-profile")
    require_active_units()
    host = address()
    camera = stock()
    before = identity()
    guards = protection()
    idle(host, old, maintenance=rollback)
    stopped_experiments()
    print("Verified release, baseline, camera, broker and OneKVM health", flush=True)
    if action == "check":
        for name in unverified(catalog(HERE)):
            print("Not verified on N1 hardware:", name, flush=True)
        return
    if not rollback:
        stage(candidate, previous)
        require(staged(candidate, previous), "incomplete release")
    switch(host, candidate, old, new, before, guards, camera)


def new_installation(bind, allow, accepted):
    """First installation next to a running OneKVM. Existing files are never replaced."""
    target_checks()
    candidate = bundle()
    host = ipaddress.ip_address(bind or "")
    subnet = ipaddress.ip_network(allow or "")
    require(host.version == 4 and host.is_private and not host.is_loopback and host in subnet
            and subnet.is_private and subnet.prefixlen >= 16, "expected a local IPv4 address and its LAN subnet")
    files = {UNITS / dest: (HERE / name).read_bytes() for name, dest in UNIT_FILES.items()}
    files[EXTRA] = (HERE / EXTRA.name).read_bytes()
    files[ASSIST] = (HERE / ASSIST_SOURCE).read_bytes()
    files[LAN] = f"[Service]\nIPAddressAllow={subnet}\n".encode("ascii")
    files[DEFAULTS] = f"N1_CODEC_BIND={host}\nN1_CODEC_PORT=3390\nN1_CODEC_ALLOW={subnet}\n".encode("ascii")
    for path in (ROOT, *files):
        require(not os.path.lexists(path), f"{path} exists. Upgrade or uninstall instead")
    accept(HERE, accepted)
    shell("/usr/bin/python3", "-IB", str(HERE / "hardware.py"), "--check-profile")
    camera, before = stock(), identity()
    written = []
    attempted = []
    # Claim ownership atomically, outside cleanup. A concurrent winner owns its
    # whole tree and both units even if it passed the same preflight checks.
    ROOT.mkdir(mode=0o755)
    try:
        (ROOT / "releases").mkdir(mode=0o755)
        stage(candidate, None)
        CURRENT.symlink_to(candidate)
        for path, data in files.items():
            path.parent.mkdir(exist_ok=True)
            create_file(path, data)
            written.append(path)
        shell("systemctl", "daemon-reload")
        for unit in ("n1-codec-hardware.socket", UNIT):
            attempted.append(unit)
            shell("systemctl", "enable", "--now", unit)
        healthy(str(host), candidate, before, protection(), camera)
    except BaseException:
        print("Installation failed, removing it", flush=True)
        for unit in reversed(attempted):
            subprocess.run(["systemctl", "disable", "--now", unit], stdin=subprocess.DEVNULL, timeout=60)
        for path in written:
            path.unlink(missing_ok=True)
        if EXTRA.parent.is_dir() and not any(EXTRA.parent.iterdir()):
            EXTRA.parent.rmdir()
        if written:
            subprocess.run(["systemctl", "daemon-reload"], stdin=subprocess.DEVNULL, timeout=25)
        shutil.rmtree(ROOT, ignore_errors=True)
        raise
    print("Installed", candidate.name, "idle, stock video drivers, unchanged OneKVM", flush=True)


def uninstall(purge):
    """Stop and remove the service. Files that differ from this release stay."""
    require(os.geteuid() == 0, "run on the target as root")
    release = CURRENT.resolve(strict=True)
    require(HERE == release, "use the installed script in " + str(CURRENT))
    before = identity()
    active = shell("systemctl", "show", UNIT, "-p", "ActiveState", "--value") == "active"
    if active:
        idle(address(), release, maintenance=True)
    stopped_experiments()
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Refuse while a test module is loaded. hardware.py --recover handles it.
        require(Path("/sys/module/meson_vdec").is_dir() and not Path("/sys/module/amvenc_avc").exists()
                and not Path("/sys/module/meson_vdec/parameters/mjpeg_test_422").exists(),
                "stock video modules not ready")
        for unit in (UNIT, "n1-codec-hardware.socket"):
            shell("systemctl", "disable", "--now", unit)
        ours = {UNITS / dest: name for name, dest in UNIT_FILES.items()}
        ours.update({EXTRA: EXTRA.name, ASSIST: ASSIST_SOURCE})
        kept = []
        for path, name in ours.items():
            if not os.path.lexists(path):
                continue
            if not path.is_symlink() and (release / name).is_file() and digest(path) == digest(release / name):
                path.unlink()
            else:
                kept.append(path)
        for path in (LAN, DEFAULTS, DIRECT):
            if os.path.lexists(path):
                if purge:
                    path.unlink()
                else:
                    kept.append(path)
        shell("systemctl", "daemon-reload")
        if purge:
            shutil.rmtree(ROOT)
        else:
            kept.append(ROOT)
    require(identity() == before, "OneKVM identity or status changed")
    print("Removed the N1 plugin service. OneKVM, stock drivers and firmware are unchanged", flush=True)
    for path in kept:
        print("Kept", path, flush=True)


def assist_present(release):
    if not os.path.lexists(ASSIST):
        return False
    trusted(ASSIST)
    require(not ASSIST.is_symlink() and digest(ASSIST) == digest(release / ASSIST_SOURCE),
            "assist override differs")
    return True


def assist(enable):
    """Offer or withdraw the preset. Only a manual start can acquire hardware."""
    require(os.geteuid() == 0, "run on the target as root")
    release = CURRENT.resolve(strict=True)
    require(HERE == release and (release / ASSIST_SOURCE).is_file(), "use the installed script in " + str(CURRENT))
    trusted(EXTRA)
    require(digest(EXTRA) == digest(release / EXTRA.name), "profile override differs")
    host = address()
    idle(host, release, maintenance=not enable)
    source = release / ASSIST_SOURCE
    present = assist_present(release)
    if present == enable:
        print("No change")
        return
    before, guards, camera = identity(), protection(), stock()

    def apply(on):
        if on:
            create_file(ASSIST, source.read_bytes())
        else:
            ASSIST.unlink()
        shell("systemctl", "daemon-reload")
        shell("systemctl", "restart", UNIT)
        healthy(host, release, before, guards, camera)

    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            apply(enable)
        except BaseException:
            if os.path.lexists(ASSIST) == enable:
                apply(not enable)
            raise
    print("CPU assist available for the 1080p30 preset, manual start only" if enable
          else "CPU assist withdrawn", flush=True)


def report():
    """Read-only state for support. Contains no address, session or media."""
    def attempt(call):
        try:
            return call()
        except Exception as exc:  # A broken part must not hide the others.
            return "error: " + (str(exc) or type(exc).__name__)

    release = attempt(lambda: CURRENT.resolve(strict=True))
    result = {"installed": isinstance(release, Path)}
    if isinstance(release, Path):
        def chain():
            names, item = [], release
            while item is not None and len(names) <= MAX_CHAIN:
                names.append(item.name)
                item = None if item == OLD else linked(item)
            return names

        result.update({
            "release": release.name, "version": attempt(lambda: version(release)), "chain": attempt(chain),
            "files": attempt(lambda: verify_release(release) or "verified"),
            "unverified_on_hardware": attempt(lambda: unverified(catalog(release)))})
    result["cpu_assist_offered"] = os.path.lexists(ASSIST)
    for unit in (UNIT, "n1-codec-hardware.socket"):
        result[unit] = attempt(lambda: shell("systemctl", "show", unit, "-p", "ActiveState", "--value"))
    for name, find in (("camera", devices.camera), ("decoder", lambda: devices.codec(devices.DECODER))):
        result[name] = attempt(lambda: find().path)
    result["encoder_module_loaded"] = Path("/sys/module/amvenc_avc").exists()
    print(json.dumps(result, indent=2, ensure_ascii=False))


def switch(host, candidate, old, new, before, guards, camera):
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        idle(host, old, maintenance=old == candidate)
        require(stock() == camera and identity() == before, "baseline changed during staging")
        require(CURRENT.resolve() == old, "concurrent switch")
        verify_layout(new)
        # Install the tested profile in the same transaction as the UI. On a
        # manual rollback keep the site setting only if the target supports it.
        had_assist = assist_present(candidate)
        want_assist = (new / ASSIST_SOURCE).is_file() and (new == candidate or had_assist)
        if want_assist:
            require(digest(new / ASSIST_SOURCE) == digest(candidate / ASSIST_SOURCE),
                    "incompatible assist profile")
        changed = False
        try:
            if want_assist != had_assist:
                if want_assist:
                    create_file(ASSIST, (candidate / ASSIST_SOURCE).read_bytes())
                else:
                    ASSIST.unlink()
                changed = True
                shell("systemctl", "daemon-reload")
            set_version(new, old)
            healthy(host, new, before, guards, camera)
        except BaseException:
            print("Activation failed, checking restoration", flush=True)
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, signal.SIG_IGN)
            # The error can occur on either side of the atomic symlink swap.
            require(CURRENT.resolve() in (new, old), "operator changed the release")
            if changed:
                if had_assist:
                    create_file(ASSIST, (candidate / ASSIST_SOURCE).read_bytes())
                elif assist_present(candidate):
                    ASSIST.unlink()
                shell("systemctl", "daemon-reload")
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


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("check", "install", "rollback", "uninstall", "assist-on", "assist-off", "status"))
    cli.add_argument("--accept-unverified", action="store_true",
                     help="install a bundle with binaries that were not tested on N1 hardware")
    cli.add_argument("--new", action="store_true", help="first installation. Needs --bind and --allow")
    cli.add_argument("--bind", help="LAN IPv4 address of this N1 for a first installation")
    cli.add_argument("--allow", help="LAN subnet that may open the console, for example 192.168.1.0/24")
    cli.add_argument("--purge", action="store_true", help="uninstall: also delete releases and local settings")
    args = cli.parse_args()
    if args.new != (args.bind is not None and args.allow is not None) or args.new and args.action != "install":
        cli.error("--new, --bind and --allow belong together, with install")
    if args.purge and args.action != "uninstall":
        cli.error("--purge belongs to uninstall")
    if args.action == "status":
        return report()
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, interrupted)
    os.umask(0o022)
    if args.new:
        new_installation(args.bind, args.allow, args.accept_unverified)
    elif args.action == "uninstall":
        uninstall(args.purge)
    elif args.action.startswith("assist-"):
        assist(args.action == "assist-on")
    else:
        upgrade(args.action, args.accept_unverified)


if __name__ == "__main__":
    main()
