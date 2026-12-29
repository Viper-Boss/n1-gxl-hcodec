"""Local transaction tests. No systemd, hardware, login or root access."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import upgrade as u


def expected_nodes(deps):
    camera = SimpleNamespace(path="/dev/video1", paths=["/dev/video1", "/dev/video2"])
    decoder = SimpleNamespace(path="/dev/video0")
    deps.enter_context(patch.object(u.devices, "camera", return_value=camera))
    deps.enter_context(patch.object(u.devices, "codec", return_value=decoder))


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.deps = ExitStack()
        self.addCleanup(self.deps.close)
        expected_nodes(self.deps)
        root = Path(self.deps.enter_context(TemporaryDirectory()))
        here = root / "candidate"
        old = root / "old"
        for name in (old, here):
            name.mkdir()
        current = root / "current"
        current.symlink_to(old)
        extra = root / "extra.conf"
        (here / extra.name).write_bytes(b"plugin")
        self.deps.enter_context(patch.multiple(u, HERE=here, CURRENT=current, OLD=old,
                                                ROOT=root, EXTRA=extra, ASSIST=root / "assist.conf", LOCK=root / "lock"))
        self.deps.enter_context(patch.object(u.signal, "signal"))
        self.deps.enter_context(redirect_stdout(StringIO()))
        self.shell = self.deps.enter_context(patch.object(u, "shell"))
        self.healthy = self.deps.enter_context(patch.object(u, "healthy"))
        self.idle = self.deps.enter_context(patch.object(u, "idle"))
        self.deps.enter_context(patch.object(u, "stock", return_value="stock"))
        self.deps.enter_context(patch.object(u, "identity", return_value="initial"))

    def run_switch(self, rollback=False):
        a, b = (u.HERE, u.OLD) if rollback else (u.OLD, u.HERE)
        u.switch("localhost", u.HERE, a, b, "initial", "sandbox", "stock")

    def assert_installed(self, enabled):
        self.assertTrue(u.CURRENT.is_symlink())
        self.assertEqual(u.CURRENT.resolve(), u.HERE if enabled else u.OLD)
        self.assertEqual(u.EXTRA.exists(), enabled)
        if enabled:
            self.assertEqual(u.EXTRA.read_bytes(), b"plugin")
        self.assertFalse(list(u.ROOT.glob(".switch-*")))
        self.assertFalse(list(u.ROOT.glob(".plugin-*")))

    def test_install_rollback_reinstall(self):
        for rollback in (False, True, False):
            self.run_switch(rollback)
            self.assert_installed(not rollback)
        self.assertEqual(self.healthy.call_count, 3)

    def test_incremental_failure_restores_without_touching_the_unit_settings(self):
        self.run_switch()
        patch_version = u.ROOT / "next"
        patch_version.mkdir()
        (patch_version / u.EXTRA.name).write_bytes(b"plugin")
        self.shell.reset_mock()
        inode = u.EXTRA.stat().st_ino
        self.healthy.side_effect = [RuntimeError("post-update"), None]
        with self.assertRaisesRegex(RuntimeError, "post-update"):
            u.switch("localhost", patch_version, u.HERE, patch_version, "initial", "sandbox", "stock")
        self.assert_installed(True)
        self.assertEqual(u.EXTRA.stat().st_ino, inode)
        self.assertEqual([c.args for c in self.shell.call_args_list],
                         [("systemctl", "restart", u.UNIT)] * 2)
        self.healthy.side_effect = None
        u.switch("localhost", patch_version, u.HERE, patch_version, "initial", "sandbox", "stock")
        self.assertEqual(u.CURRENT.resolve(), patch_version)
        u.switch("localhost", patch_version, patch_version, u.HERE, "initial", "sandbox", "stock")
        self.assert_installed(True)
        self.assertEqual(u.EXTRA.stat().st_ino, inode)

    def test_incremental_reload_error_before_link_preserves_drop_in(self):
        self.run_switch()
        patch_version = u.ROOT / "other"
        patch_version.mkdir()
        (patch_version / u.EXTRA.name).write_bytes(b"different")
        with self.assertRaisesRegex(RuntimeError, "configuration changed"):
            u.switch("localhost", patch_version, u.HERE, patch_version, "initial", "sandbox", "stock")
        self.assert_installed(True)

    def test_only_identical_binaries_share_an_inode(self):
        old = u.OLD / "unit.ko"
        candidate = u.HERE / old.name
        dest = u.ROOT / old.name
        old.write_bytes(b"known")
        old.chmod(0o600)
        candidate.write_bytes(b"new")
        with patch.object(u, "trusted"):
            u.copy_artifact(candidate, u.OLD, dest, 0o600)
            self.assertFalse(dest.samefile(old))
            self.assertEqual((dest.read_bytes(), old.read_bytes()), (b"new", b"known"))
            dest.unlink()
            candidate.write_bytes(b"known")
            with self.assertRaisesRegex(RuntimeError, "artifact"):
                u.copy_artifact(candidate, u.OLD, dest, 0o755)
            u.copy_artifact(candidate, u.OLD, dest, 0o600)
        self.assertTrue(dest.samefile(old))
        self.assertEqual(u.stat.S_IMODE(old.stat().st_mode), 0o600)
        dest.unlink()
        self.assertEqual(old.read_bytes(), b"known")

    def test_busy_lock_prevents_switch(self):
        with u.LOCK.open("a") as file:
            u.fcntl.flock(file, u.fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.run_switch()
        self.shell.assert_not_called()
        self.assert_installed(False)

    def test_recheck_idle_before_switch(self):
        self.idle.side_effect = RuntimeError("busy")
        with self.assertRaisesRegex(RuntimeError, "busy"):
            self.run_switch()
        self.shell.assert_not_called()
        self.assert_installed(False)

    def test_daemon_reload_failure_before_link(self):
        self.shell.side_effect = [RuntimeError("reload"), "", ""]
        with self.assertRaisesRegex(RuntimeError, "reload"):
            self.run_switch()
        self.healthy.assert_called_once_with("localhost", u.OLD, "initial", "sandbox", "stock")
        self.assert_installed(False)

    def test_restart_failure_after_link(self):
        self.shell.side_effect = ["", RuntimeError("restart"), "", ""]
        with self.assertRaisesRegex(RuntimeError, "restart"):
            self.run_switch()
        self.healthy.assert_called_once_with("localhost", u.OLD, "initial", "sandbox", "stock")
        self.assert_installed(False)

    def test_verification_failure_in_both_directions(self):
        for rollback in (False, True):
            self.healthy.side_effect = [RuntimeError("verification"), None]
            with self.assertRaisesRegex(RuntimeError, "verification"):
                self.run_switch(rollback)
            self.assert_installed(rollback)
            self.healthy.side_effect = None
            self.run_switch(rollback)
            self.assert_installed(not rollback)

    def test_preexisting_override_is_not_replaced(self):
        u.EXTRA.write_bytes(b"site specific")
        with self.assertRaises(FileExistsError):
            u.install_config(u.HERE)
        self.assertEqual(u.EXTRA.read_bytes(), b"site specific")

    def test_changed_override_is_preserved(self):
        self.run_switch()
        u.EXTRA.write_bytes(b"site specific")
        with self.assertRaisesRegex(RuntimeError, "drop-in changed"):
            self.run_switch(True)
        self.assertEqual(u.EXTRA.read_bytes(), b"site specific")
        self.assertEqual(u.CURRENT.resolve(), u.HERE)

    def test_manifest_checks_content_entries_and_symlinks(self):
        manifest = u.HERE / "SHA256SUMS"
        files = (u.EXTRA.name,)
        src = u.HERE / u.EXTRA.name
        body = u.digest(src) + "  " + src.name + "\n"
        manifest.write_text(body)
        u.verify(u.HERE, files, as_root=False)
        for data in ("", body + body, body.replace("extra", "../extra"), "bad\n"):
            with self.subTest(data=data):
                manifest.write_text(data)
                with self.assertRaises(RuntimeError):
                    u.verify(u.HERE, files, as_root=False)
        manifest.write_text(body)
        src.write_bytes(b"modified")
        with self.assertRaisesRegex(RuntimeError, "digest"):
            u.verify(u.HERE, files, as_root=False)
        src.unlink()
        u.EXTRA.write_bytes(b"plugin")
        src.symlink_to(u.EXTRA)
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            u.verify(u.HERE, files, as_root=False)


def write(root, files):
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    (root / "SHA256SUMS").write_text("".join(f"{u.digest(root / name)}  {name}\n" for name in files))


def bundle_files(revision, engine=b"engine", verified=False, guard=None):
    files = {name: name.encode() for name in u.FILES if name != u.CATALOG}
    files.update({"commit": revision * 40 + b"\n", "n1-codec-engine-arm64": engine,
                  "control.py": b'VERSION = "2026.12.%d"\n' % (ord(revision) % 30),
                  u.EXTRA.name: b"profile"})
    entries = {"n1-codec-engine-arm64": {"sha256": u.hashlib.sha256(engine).hexdigest(),
                                         "verified_on_hardware": verified}}
    if guard:
        files["profile/amvenc_avc-guard.ko"] = guard
        entries["amvenc_avc-guard.ko"] = {"sha256": u.hashlib.sha256(guard).hexdigest(),
                                          "verified_on_hardware": False}
    files[u.CATALOG] = json.dumps(entries).encode()
    return files


class ReleaseTests(unittest.TestCase):
    """The real transaction on temporary directories. Only the host is simulated."""

    def setUp(self):
        deps = ExitStack()
        self.addCleanup(deps.close)
        expected_nodes(deps)
        self.temp = Path(deps.enter_context(TemporaryDirectory()))
        root, etc = self.temp / "opt", self.temp / "etc/systemd/system"
        releases = root / "releases"
        names = {"OLD": "ea3fae1", "FIRST": "plugin-034fd40d155a", "PRE_STUDIO": "plugin-01e692e77660",
                 "STUDIO": "plugin-e5af184be033"}
        paths = {key: releases / name for key, name in names.items()}
        self.units = etc
        extra = etc / "n1-codec.service.d" / u.EXTRA.name
        deps.enter_context(patch.multiple(
            u, ROOT=root, CURRENT=root / "current", UNITS=etc, EXTRA=extra,
            ASSIST=extra.with_name(u.ASSIST.name), LAN=extra.with_name(u.LAN.name),
            DIRECT=extra.with_name(u.DIRECT.name), DEFAULTS=self.temp / "defaults", LOCK=self.temp / "lock", **paths))
        self.legacy = {}
        for key, before, body in (("FIRST", "OLD", b"1"), ("PRE_STUDIO", "FIRST", b"2"), ("STUDIO", "PRE_STUDIO", b"3")):
            files = {name: name.encode() + body for name in u.LEGACY_FILES}
            files.update({"control.py": b'VERSION = "2026.12.27"\n', u.EXTRA.name: b"profile"})
            write(paths[key], files)
            (paths[key] / "previous").symlink_to(paths[before])
            self.legacy[paths[key]] = (paths[before], u.digest(paths[key] / "SHA256SUMS"))
        paths["OLD"].mkdir()
        self.legacy_root = root
        extra.parent.mkdir(parents=True)
        self.calls = []

        def shell(*command):
            self.calls.append(command)
            return {"is-enabled": "enabled", "is-active": "active", "show": "active"}.get(command[1], "")

        for name, options in {
                "LEGACY": {"new": self.legacy}, "baseline": {}, "trusted": {}, "check_directories": {},
                "target_checks": {}, "address": {"return_value": "192.168.9.2"}, "shell": {"side_effect": shell},
                "identity": {"return_value": "one-kvm"}, "protection": {"return_value": "sandbox"},
                "idle": {}, "stopped_experiments": {}, "healthy": {}, "stock": {"return_value": "stock"}}.items():
            setattr(self, name, deps.enter_context(patch.object(u, name, **options)))
        deps.enter_context(patch.object(u.os, "geteuid", return_value=0))
        deps.enter_context(patch.object(u.signal, "signal"))
        deps.enter_context(patch.object(u.shutil, "disk_usage", return_value=type("Disk", (), {"free": 1 << 40})))
        deps.enter_context(patch.object(u.subprocess, "run"))
        self.out = deps.enter_context(redirect_stdout(StringIO()))

    def existing(self):
        u.CURRENT.symlink_to(u.STUDIO)
        u.EXTRA.write_bytes(b"profile")

    def bundle(self, revision, **options):
        path = self.temp / ("bundle-" + revision.decode())
        write(path, bundle_files(revision, **options))
        return path

    def run_from(self, here, call, *args):
        with patch.object(u, "HERE", here):
            return call(*args)

    def release(self, revision):
        return u.ROOT / "releases" / ("plugin-" + revision.decode() * 12)

    def test_upgrade_from_deployed_studio_and_back(self):
        self.existing()
        a, b = self.bundle(b"a", guard=b"guard"), self.bundle(b"b", guard=b"guard")
        with self.assertRaisesRegex(RuntimeError, "accept-unverified"):
            self.run_from(a, u.upgrade, "install")
        self.assertEqual(u.CURRENT.resolve(), u.STUDIO)
        self.assertFalse(self.release(b"a").exists())
        self.run_from(a, u.upgrade, "check")
        self.assertFalse(u.ASSIST.exists())
        self.assertIn("amvenc_avc-guard.ko", self.out.getvalue())
        self.run_from(a, u.upgrade, "install", True)
        self.assertEqual(u.CURRENT.resolve(), self.release(b"a"))
        self.assertEqual(u.ASSIST.read_bytes(), (a / u.ASSIST_SOURCE).read_bytes())
        self.assertEqual(u.linked(self.release(b"a")), u.STUDIO)
        self.assertEqual((self.release(b"a") / "profile/amvenc_avc-guard.ko").stat().st_mode & 0o777, 0o600)
        # The next release shares identical binaries and copies changed ones.
        self.run_from(b, u.upgrade, "install", True)
        shared = [(self.release(b"a") / name).samefile(self.release(b"b") / name) for name in u.ARTIFACTS]
        self.assertEqual(shared, [True] * 3)
        with self.assertRaisesRegex(RuntimeError, "already active"):
            self.run_from(b, u.upgrade, "install", True)
        # A bundle directory is not the installed script.
        with self.assertRaises((RuntimeError, OSError)):
            self.run_from(b, u.upgrade, "rollback")
        for revision, target in ((b"b", self.release(b"a")), (b"a", u.STUDIO)):
            self.run_from(self.release(revision), u.upgrade, "rollback")
            self.assertEqual(u.CURRENT.resolve(), target)
            self.assertEqual(u.ASSIST.exists(), target != u.STUDIO)
        self.assertEqual(u.EXTRA.read_bytes(), b"profile")
        # Back and forth again reuses the verified directory.
        self.run_from(a, u.upgrade, "install", True)
        self.assertEqual(u.CURRENT.resolve(), self.release(b"a"))

    def test_verified_bundle_needs_no_flag(self):
        self.existing()
        self.run_from(self.bundle(b"c", verified=True), u.upgrade, "install")
        self.assertEqual(u.CURRENT.resolve(), self.release(b"c"))

    def test_failed_activation_returns_to_the_previous_release(self):
        self.existing()
        self.healthy.side_effect = [RuntimeError("unhealthy"), None]
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            self.run_from(self.bundle(b"a"), u.upgrade, "install", True)
        self.assertEqual(u.CURRENT.resolve(), u.STUDIO)
        self.assertEqual(self.healthy.call_args.args[1], u.STUDIO)
        self.assertFalse(u.ASSIST.exists())

    def test_reinstall_preset_on_upgrade_and_keep_existing_override_safe(self):
        self.existing()
        self.run_from(self.bundle(b"a"), u.upgrade, "install", True)
        self.run_from(self.release(b"a"), u.assist, False)
        b = self.bundle(b"b")
        u.ASSIST.write_bytes(b"custom")
        for action in ("check", "install"):
            with self.assertRaisesRegex(RuntimeError, "assist override differs"):
                self.run_from(b, u.upgrade, action, True)
            self.assertEqual(u.ASSIST.read_bytes(), b"custom")
        u.ASSIST.unlink()
        self.run_from(b, u.upgrade, "install", True)
        self.assertEqual(u.ASSIST.read_bytes(), (b / u.ASSIST_SOURCE).read_bytes())

    def test_failed_legacy_rollback_restores_preset(self):
        self.existing()
        self.run_from(self.bundle(b"a"), u.upgrade, "install", True)
        self.healthy.side_effect = [RuntimeError("unhealthy"), None]
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            self.run_from(self.release(b"a"), u.upgrade, "rollback")
        self.assertEqual(u.CURRENT.resolve(), self.release(b"a"))
        self.assertEqual(u.ASSIST.read_bytes(), (self.release(b"a") / u.ASSIST_SOURCE).read_bytes())

    def test_upgrade_past_eight_releases_still_verifies_ancestors(self):
        self.existing()
        for rev in (b"a", b"b", b"c", b"d", b"e"):
            self.run_from(self.bundle(rev), u.upgrade, "install", True)
        u.verify_release(u.CURRENT.resolve())
        (u.FIRST / "hardware.py").write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "file digest mismatch"):
            u.verify_release(u.CURRENT.resolve())

    def test_changed_files_anywhere_in_the_chain_block_an_upgrade(self):
        self.existing()
        here = self.bundle(b"a")
        for path in (u.STUDIO / "hardware.py", u.FIRST / "web/app.js", here / "devices.py", here / u.CATALOG,
                     here / "profile/meson-vdec.ko"):
            with self.subTest(path=path.name):
                data = path.read_bytes()
                path.write_bytes(data + b"!")
                with self.assertRaises(RuntimeError):
                    self.run_from(here, u.upgrade, "install", True)
                self.assertEqual(u.CURRENT.resolve(), u.STUDIO)
                path.write_bytes(data)
        # A consistent manifest cannot replace a pinned release.
        files = {name: b"other" for name in u.LEGACY_FILES}
        write(u.PRE_STUDIO, files)
        with self.assertRaisesRegex(RuntimeError, "release differs"):
            self.run_from(here, u.upgrade, "install", True)

    def test_mislabelled_or_undeclared_binaries(self):
        self.existing()
        files = bundle_files(b"a", guard=b"guard")
        entries = json.loads(files[u.CATALOG])
        for change in (lambda e: e.pop("amvenc_avc-guard.ko"),
                       lambda e: e["n1-codec-engine-arm64"].update(sha256="0" * 64),
                       lambda e: e["n1-codec-engine-arm64"].update(verified_on_hardware="yes")):
            changed = json.loads(json.dumps(entries))
            change(changed)
            here = self.temp / "bad"
            write(here, {**files, u.CATALOG: json.dumps(changed).encode()})
            with self.assertRaisesRegex(RuntimeError, "catalog"):
                self.run_from(here, u.upgrade, "install", True)

    def install_new(self, revision=b"a"):
        # A machine without any earlier plugin.
        u.shutil.rmtree(u.ROOT, ignore_errors=True)
        u.shutil.rmtree(u.EXTRA.parent, ignore_errors=True)
        self.run_from(self.bundle(revision), u.new_installation, "192.168.9.2", "192.168.9.0/24", True)

    def test_competing_installation_keeps_winner(self):
        # Inject a second install between the existence checks and mkdir.
        marker = u.ROOT / "releases" / "existing"
        def competitor():
            marker.parent.mkdir(parents=True)
            marker.write_bytes(b"keep")
            return "stock"

        self.stock.side_effect = competitor
        with self.assertRaises(FileExistsError):
            self.install_new()
        self.assertTrue(marker.exists(), "the competing release was deleted")
        u.subprocess.run.assert_not_called()

    def test_studio_rollback_refuses_renumbered_capture(self):
        self.existing()
        self.run_from(self.bundle(b"a"), u.upgrade, "install", True)
        with patch.object(u.devices, "camera") as camera, patch.object(u.devices, "codec") as codec:
            camera.return_value.paths = ["/dev/video0", "/dev/video1"]
            codec.return_value.path = "/dev/video2"
            with self.assertRaisesRegex(RuntimeError, "fixed video nodes"):
                self.run_from(self.release(b"a"), u.upgrade, "rollback")
        self.assertEqual(u.CURRENT.resolve(), self.release(b"a"))
        with patch.object(u.devices, "codec", return_value=SimpleNamespace(path="/dev/video3")):
            with self.assertRaisesRegex(RuntimeError, "fixed video nodes"):
                self.run_from(self.release(b"a"), u.upgrade, "rollback")
        self.assertEqual(u.CURRENT.resolve(), self.release(b"a"))
        self.run_from(self.release(b"a"), u.upgrade, "rollback")
        self.assertEqual(u.CURRENT.resolve(), u.STUDIO)
        self.assertTrue(self.idle.call_args.kwargs["maintenance"])

    def test_first_installation_and_uninstall(self):
        self.install_new()
        release = self.release(b"a")
        self.assertEqual(u.CURRENT.resolve(), release)
        self.assertIsNone(u.linked(release))
        self.assertIn(b"IPAddressAllow=192.168.9.0/24", u.LAN.read_bytes())
        self.assertIn(b"N1_CODEC_BIND=192.168.9.2", u.DEFAULTS.read_bytes())
        self.assertEqual(len(list(self.units.rglob("*.*"))), 8)
        self.assertEqual(u.ASSIST.read_bytes(), (release / u.ASSIST_SOURCE).read_bytes())
        with self.assertRaisesRegex(RuntimeError, "Use uninstall"):
            self.run_from(release, u.upgrade, "rollback")
        with patch.object(u.Path, "is_dir", autospec=True, return_value=True):
            unit = self.units / "n1-codec.service"
            unit.write_bytes(b"edited by the operator")
            self.run_from(release, u.uninstall, False)
        self.assertEqual(sorted(p.name for p in self.units.rglob("*.*") if p.is_file()),
                         ["lan-access.conf", "n1-codec.service"])
        self.assertTrue(release.exists() and u.DEFAULTS.exists())
        self.assertIn("Kept " + str(unit), self.out.getvalue())
        self.assertFalse(any("docker" in c or "one-kvm" in c for c in self.calls))

    def test_purge(self):
        self.install_new()
        with patch.object(u.Path, "is_dir", autospec=True, return_value=True):
            self.run_from(self.release(b"a"), u.uninstall, True)
        self.assertFalse(u.ROOT.exists() or u.DEFAULTS.exists() or u.LAN.exists() or u.EXTRA.exists())

    def test_first_installation_refuses_existing_files_and_bad_addresses(self):
        here = self.bundle(b"a")
        for bind, allow in ((None, "192.168.9.0/24"), ("8.8.8.8", "8.8.8.0/24"), ("192.168.9.2", "192.168.8.0/24"),
                            ("127.0.0.1", "127.0.0.0/8"), ("192.168.9.2", "0.0.0.0/0")):
            with self.subTest(bind=bind, allow=allow), self.assertRaises((RuntimeError, ValueError)):
                self.run_from(here, u.new_installation, bind, allow, True)
        with self.assertRaisesRegex(RuntimeError, "exists"):
            self.run_from(here, u.new_installation, "192.168.9.2", "192.168.9.0/24", True)
        self.assertTrue(u.STUDIO.is_dir())

    def test_failed_first_installation_leaves_nothing(self):
        self.healthy.side_effect = RuntimeError("unhealthy")
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            self.install_new()
        self.assertFalse(u.ROOT.exists() or u.DEFAULTS.exists())
        self.assertEqual(list(self.units.iterdir()), [])

    def test_assist_switch(self):
        self.existing()
        self.run_from(self.bundle(b"a"), u.upgrade, "install", True)
        release = self.release(b"a")
        self.run_from(release, u.assist, True)
        self.assertEqual(u.ASSIST.read_bytes(), (release / u.ASSIST_SOURCE).read_bytes())
        self.run_from(release, u.assist, False)
        self.assertFalse(u.ASSIST.exists())
        self.healthy.side_effect = [RuntimeError("unhealthy"), None]
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            self.run_from(release, u.assist, True)
        self.assertFalse(u.ASSIST.exists())
        self.healthy.side_effect = None
        self.run_from(release, u.upgrade, "rollback")
        self.assertEqual(u.CURRENT.resolve(), u.STUDIO)

    def test_status_is_read_only_and_survives_damage(self):
        self.existing()
        self.run_from(self.bundle(b"a"), u.upgrade, "install", True)
        self.out.truncate(0)
        self.out.seek(0)
        u.report()
        data = json.loads(self.out.getvalue())
        self.assertEqual(data["chain"], ["plugin-aaaaaaaaaaaa", "plugin-e5af184be033", "plugin-01e692e77660",
                                         "plugin-034fd40d155a", "ea3fae1"])
        self.assertEqual((data["files"], data["unverified_on_hardware"]), ("verified", ["n1-codec-engine-arm64"]))
        self.assertNotIn("192.168", self.out.getvalue())
        (self.release(b"a") / "monitor.py").write_bytes(b"damaged")
        self.out.truncate(0)
        self.out.seek(0)
        u.report()
        self.assertIn("error: file digest mismatch", json.loads(self.out.getvalue())["files"])


class PackageTests(unittest.TestCase):
    ELF = b"\x7fELF\x02\x01" + bytes(12) + b"\xb7\x00"

    def test_archive_declares_every_unverified_binary(self):
        import package
        with TemporaryDirectory() as folder:
            root = Path(folder)
            modules = {name: self.ELF + name.encode() for name in ("enc", "dec", "guard", "engine")}
            for name, data in modules.items():
                (root / name).write_bytes(data)
            pins = {package.FAST_ENC: package.sha(modules["enc"]), package.FAST_DEC: package.sha(modules["dec"])}
            here = root / "plugin"
            for name in u.FILES:
                source = u.HERE / ("systemd/" + name if name == u.EXTRA.name else name)
                target = here / ("systemd/" + name if name == u.EXTRA.name else name)
                target.parent.mkdir(parents=True, exist_ok=True)
                # A previous build can leave a verified ARM64 binary in the source tree.
                target.write_bytes(modules["engine"] if name == package.ENGINE or not source.is_file()
                                   else source.read_bytes())
            with patch.multiple(package, PROFILE_HASHES=pins, HERE=here):
                files = package.contents("a" * 40, root / "enc", root / "dec", root / "guard")
                engine, guard = (package.sha(modules[key]) for key in ("engine", "guard"))
                for enc, mod, expected in [(engine, guard, []), (guard, engine, ["amvenc_avc-guard.ko", package.ENGINE])]:
                    with patch.multiple(package, VERIFIED_ENGINES={enc}, VERIFIED_GUARDS={mod}):
                        known = package.contents("b" * 40, root / "enc", root / "dec", root / "guard")
                        self.assertEqual(u.unverified(json.loads(known[u.CATALOG])), expected)
                with self.assertRaisesRegex(ValueError, "separate build review"):
                    package.contents("a" * 40, root / "guard", root / "dec")
                package.write(files, root / "x.tar.gz")
                package.write(files, root / "y.tar.gz")
            self.assertEqual((root / "x.tar.gz").read_bytes(), (root / "y.tar.gz").read_bytes())
            bundle = root / "bundle"
            for name, data in files.items():
                (bundle / name).parent.mkdir(parents=True, exist_ok=True)
                (bundle / name).write_bytes(data)
            u.verify(bundle, u.FILES, optional=u.OPTIONAL, as_root=False)
            self.assertEqual(u.unverified(u.catalog(bundle)), ["amvenc_avc-guard.ko", "n1-codec-engine-arm64"])
            self.assertEqual(u.version(bundle), __import__("control").VERSION)
            self.assertIn("devices.py", files)


class IdleTests(unittest.TestCase):
    def test_terminal_error_after_handback(self):
        from control import EngineRun
        args = SimpleNamespace(enable_engine=True, on_demand=True, workers=2, kbps=3000,
                               hardware_30=True, hybrid_60=True, direct_uvc=True,
                               width=1920, height=1080, fps=30)
        run = EngineRun(args)
        run.lease = "restored"
        with run.lock:
            run._finish_recovery("owner gone")
        self.assertEqual(run.stop("unused")[0], 200)
        with patch.object(u, "request", side_effect=lambda *_: json.dumps(run.status())), \
                patch.object(u, "version", return_value=run.status()["version"]):
            release = Path("candidate")
            def check(**kwargs):
                return u.idle("localhost", release, maintenance=True, **kwargs)
            self.assertEqual(check()["error"], "owner gone")
            with self.assertRaises(RuntimeError):
                u.idle("localhost", release)
            with self.assertRaises(RuntimeError):
                check(fresh=True)
            for field, value in (("confirming", True), ("drain_failed", True), ("session", "active"),
                                 ("lease", "unconfirmed"), ("state", "recovering"), ("process", object())):
                with self.subTest(field=field), patch.object(run, field, value), self.assertRaises(RuntimeError):
                    check()

    def test_restored_session_can_roll_back_but_is_not_fresh(self):
        data = dict(enabled=True, state="idle", error=None, active_capture=None, process={},
                    direct_enabled=True, direct_active=False, version="2026.12.27", kbps=3000,
                    hardware30_enabled=True, hybrid60_enabled=True, hardware30_active=False,
                    hybrid60_active=False, lease="restored", last_run={"frames": 22}, summary=None,
                    generation=1, shared_trial_seconds=0, viewer_trial_seconds=0, fixed_import_seconds=0)
        with patch.object(u, "request", side_effect=lambda *_: json.dumps(data)), \
                patch.object(u, "version", return_value="2026.12.27"):
            self.assertEqual(u.idle("localhost", u.STUDIO), data)
            with self.assertRaises(RuntimeError):
                u.idle("localhost", u.STUDIO, fresh=True)
            data.update(lease="unconfirmed")
            with self.assertRaises(RuntimeError):
                u.idle("localhost", u.STUDIO)
            data.update(lease="idle", generation=0, last_run=None)
            u.idle("localhost", u.STUDIO, fresh=True)


if __name__ == "__main__":
    unittest.main()
