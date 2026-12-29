"""Local transaction tests. No systemd, hardware, login or root access."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch

import upgrade as u


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.deps = ExitStack()
        self.addCleanup(self.deps.close)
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
                                                ROOT=root, EXTRA=extra, LOCK=root / "lock"))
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

    def test_identical_binaries_use_the_same_inode(self):
        old = u.OLD / "unit.ko"
        candidate = u.HERE / old.name
        dest = u.ROOT / old.name
        old.write_bytes(b"known")
        old.chmod(0o600)
        candidate.write_bytes(b"drift")
        with patch.object(u, "trusted"):
            with self.assertRaisesRegex(RuntimeError, "artifact"):
                u.copy_artifact(candidate, u.OLD, dest, 0o600)
            self.assertFalse(dest.exists())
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


class PredecessorTests(unittest.TestCase):
    def setUp(self):
        deps = ExitStack()
        self.addCleanup(deps.close)
        root = Path(deps.enter_context(TemporaryDirectory()))
        deps.enter_context(patch.multiple(u, HERE=root / "bundle", OLD=root / "old",
                                          FIRST=root / "first", PRE_STUDIO=root / "pre-studio"))
        self.candidate = root / "studio"
        self.baseline = deps.enter_context(patch.object(u, "baseline"))
        self.installed = deps.enter_context(patch.object(u, "installed"))
        self.fixed = (*u.ARTIFACTS, u.EXTRA.name, "control.py", "monitor.py", "hardware.py", "mjpeg_source.py")
        for directory in (u.FIRST, u.PRE_STUDIO, u.HERE):
            for name in u.FILES:
                file = directory / name
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_bytes(b"fixed" if name in self.fixed else directory.name.encode())
        (u.FIRST / "mjpeg_source.py").write_bytes(b"old message")

    def test_ui_update_checks_entire_rollback_chain(self):
        u.verify_previous(u.PRE_STUDIO, self.candidate)
        self.baseline.assert_called_once_with()
        self.assertEqual(self.installed.call_args_list, [call(u.FIRST, u.OLD, u.FIRST_HASH),
                                                        call(u.PRE_STUDIO, u.FIRST, u.PRE_STUDIO_HASH)])
        self.installed.side_effect = [None, RuntimeError("release differs")]
        with self.assertRaisesRegex(RuntimeError, "release differs"):
            u.verify_previous(u.PRE_STUDIO, self.candidate)

    def test_ui_update_rejects_each_runtime_change(self):
        for name in self.fixed:
            with self.subTest(name=name):
                file = u.HERE / name
                file.write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError, "unexpected runtime change"):
                    u.verify_previous(u.PRE_STUDIO, self.candidate)
                file.write_bytes(b"fixed")

    def test_earlier_releases_and_reserved_names(self):
        u.verify_previous(u.OLD, self.candidate)
        self.installed.assert_not_called()
        u.verify_previous(u.FIRST, self.candidate)
        self.installed.assert_called_once_with(u.FIRST, u.OLD, u.FIRST_HASH)
        for previous, candidate in ((u.HERE, self.candidate), (u.OLD, u.PRE_STUDIO),
                                    (u.PRE_STUDIO, u.FIRST), (u.PRE_STUDIO, u.PRE_STUDIO)):
            with self.subTest(previous=previous, candidate=candidate):
                with self.assertRaisesRegex(RuntimeError, "unsupported predecessor"):
                    u.verify_previous(previous, candidate)


class IdleTests(unittest.TestCase):
    def test_restored_session_can_roll_back_but_is_not_fresh(self):
        data = dict(enabled=True, state="idle", error=None, active_capture=None, process={},
                    direct_enabled=True, direct_active=False, version="2026.12.27", kbps=3000,
                    hardware30_enabled=True, hybrid60_enabled=True, hardware30_active=False,
                    hybrid60_active=False, lease="restored", last_run={"frames": 22}, summary=None,
                    generation=1, shared_trial_seconds=0, viewer_trial_seconds=0, fixed_import_seconds=0)
        with patch.object(u, "request", side_effect=lambda *_: json.dumps(data)):
            self.assertEqual(u.idle("localhost", True), data)
            with self.assertRaises(RuntimeError):
                u.idle("localhost", True, fresh=True)
            data.update(lease="unconfirmed")
            with self.assertRaises(RuntimeError):
                u.idle("localhost", True)
            data.update(lease="idle", generation=0, last_run=None)
            u.idle("localhost", True, fresh=True)


if __name__ == "__main__":
    unittest.main()
