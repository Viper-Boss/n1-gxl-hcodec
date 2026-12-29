"""Identify devices and restore drivers against a fake sysfs. No hardware."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import devices


class FakeSysfs:
    def __init__(self, root):
        self.root = Path(root)
        self.nodes = self.root / "class"
        self.nodes.mkdir()
        self.drivers = self.root / "drivers"
        for name in ("uvcvideo", "other"):
            (self.drivers / name).mkdir(parents=True)

    def node(self, number, name, index=0, interface=None):
        path = self.nodes / f"video{number}"
        path.mkdir()
        (path / "name").write_text(name + "\n")
        (path / "dev").write_text(f"81:{number}\n")
        (path / "index").write_text(f"{index}\n")
        if interface:
            (path / "device").symlink_to(interface)

    def usb(self, port="1-1", devnum=2, ids=("345f", "2109"), driver="uvcvideo"):
        device = self.root / "usb" / port
        interface = device / (port + ":1.0")
        interface.mkdir(parents=True)
        for key, value in zip(("idVendor", "idProduct", "devnum"), (*ids, devnum)):
            (device / key).write_text(f"{value}\n")
        (interface / "driver").symlink_to(self.drivers / driver)
        return interface

    def remove(self, number):
        path = self.nodes / f"video{number}"
        for child in path.iterdir():
            child.unlink()
        path.rmdir()


class DeviceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fake = FakeSysfs(folder.name)

    def code(self, call, *args):
        with self.assertRaises(devices.DeviceError) as caught:
            call(*args, self.fake.nodes)
        return caught.exception.code

    def test_any_numbering(self):
        card = self.fake.usb()
        self.fake.node(10, "USB Video", 1, card)
        self.fake.node(2, "USB Video", 0, card)
        self.fake.node(0, devices.ENCODER)
        self.fake.node(7, devices.DECODER)
        found = devices.camera(self.fake.nodes)
        self.assertEqual((found.path, found.paths, found.port, found.devnum),
                         ("/dev/video2", ["/dev/video2", "/dev/video10"], "1-1", 2))
        self.assertEqual(devices.codec(devices.DECODER, self.fake.nodes).path, "/dev/video7")
        self.assertEqual(devices.codec(devices.ENCODER, self.fake.nodes).path, "/dev/video0")

    def test_refuse_missing_ambiguous_and_lookalikes(self):
        self.assertEqual(self.code(devices.camera), "camera_missing")
        self.assertEqual(self.code(devices.codec, devices.DECODER), "codec_missing")
        self.fake.node(0, "USB Video", 0, self.fake.usb("1-2", ids=("345f", "2130")))
        self.fake.node(1, "USB Video", 0, self.fake.usb("1-3", driver="other"))
        self.assertEqual(self.code(devices.camera), "camera_missing")
        # Only the metadata node came back.
        card = self.fake.usb()
        self.fake.node(2, "USB Video", 1, card)
        self.assertEqual(self.code(devices.camera), "camera_missing")
        self.fake.node(3, "USB Video", 0, card)
        self.assertEqual(devices.camera(self.fake.nodes).path, "/dev/video3")
        self.fake.node(4, "USB Video", 0, self.fake.usb("2-1"))
        self.assertEqual(self.code(devices.camera), "camera_ambiguous")
        self.fake.node(5, devices.ENCODER)
        self.fake.node(6, devices.ENCODER)
        self.assertEqual(self.code(devices.codec, devices.ENCODER), "codec_ambiguous")

    def test_watch_counts_losses_and_fast_replug(self):
        watch = devices.CameraWatch(self.fake.nodes)
        self.assertTrue(watch.poll(1))
        self.assertEqual((watch.losses, watch.returns, watch.code), (0, 0, "camera_missing"))
        card = self.fake.usb()
        self.fake.node(1, "USB Video", 0, card)
        self.assertTrue(watch.poll(2))
        self.assertFalse(watch.poll(3))
        self.assertEqual((watch.losses, watch.returns), (0, 0))
        self.assertFalse(watch.lost_since(0))
        self.fake.remove(1)
        watch.poll(4)
        self.assertEqual((watch.losses, watch.returns), (1, 0))
        self.fake.node(5, "USB Video", 0, card)
        watch.poll(5)
        self.assertEqual((watch.losses, watch.returns, watch.card.path), (1, 1, "/dev/video5"))
        # Unplugged and re-plugged between two polls: only devnum differs.
        (card.parent / "devnum").write_text("9\n")
        self.assertTrue(watch.poll(6))
        self.assertEqual((watch.losses, watch.returns), (2, 2))
        self.assertTrue(watch.lost_since(6))
        self.assertFalse(watch.lost_since(6.1))
        self.assertEqual(watch.status(8), {"present": True, "problem": None, "node": "/dev/video5",
                         "port": "1-1", "losses": 2, "returns": 2, "stable_s": 2})


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux broker")
class BrokerTests(unittest.TestCase):
    def test_script_finds_its_modules_when_isolated(self):
        # systemd starts the broker with python3 -IB from a foreign directory.
        script = Path(__file__).resolve().with_name("hardware.py")
        run = subprocess.run([sys.executable, "-IB", str(script), "--bad"], cwd="/", capture_output=True, text=True)
        self.assertIn("unknown argument", run.stderr)

    def test_every_restore_step_is_attempted(self):
        import hardware
        calls = []

        def unload(module):
            calls.append(("unload", module))
            if module == "amvenc_avc":
                raise RuntimeError("codec still busy")

        with patch("hardware.unload", unload), patch("hardware.command", lambda *a: calls.append(a)):
            with self.assertRaisesRegex(RuntimeError, "still busy"):
                hardware.restore("base", True, True)
        self.assertEqual(calls, [("unload", "amvenc_avc"), ("unload", "meson_vdec"), ("insmod", hardware.STOCK)])

    def run_recover(self, loaded, ours, expected=None):
        import hardware
        calls = []

        def unload(module):
            calls.append(("unload", module))
            loaded.discard(module)

        with patch("hardware.loaded", lambda m: m in loaded), patch("hardware.HASHES", {}), \
                patch("hardware.guard_digest", return_value=None), patch("hardware.Path.is_file", return_value=True), \
                patch("hardware.built_from", side_effect=lambda module, _: module in ours), \
                patch("hardware.unload", unload), patch("hardware.command", lambda *a: calls.append(a)), \
                patch("hardware.baseline", return_value="YUV"):
            result = hardware.recover()
        return result, calls

    def test_recover_only_touches_our_modules(self):
        import hardware
        both = {"amvenc_avc", "meson_vdec"}
        stock = [("insmod", hardware.STOCK), ("udevadm", "settle", "--timeout=2")]
        self.assertEqual(self.run_recover({"meson_vdec"}, set()), (False, []))
        self.assertEqual(self.run_recover(set(both), both),
                         (True, [("unload", "amvenc_avc"), ("unload", "meson_vdec"), *stock]))
        # Killed between rmmod and insmod.
        self.assertEqual(self.run_recover(set(), set()), (True, stock))
        with self.assertRaisesRegex(RuntimeError, "unknown amvenc_avc"):
            self.run_recover(set(both), {"meson_vdec"})

    def test_build_id_match(self):
        import hardware
        with tempfile.TemporaryDirectory() as folder:
            note = b"\x04\0\0\0\x14\0\0\0\x03\0\0\0GNU\0" + bytes(range(20))
            module = Path(folder) / "module.ko"
            module.write_bytes(b"\x7fELF" + note + b"tail")
            with patch("hardware.Path.read_bytes", side_effect=[note, module.read_bytes()]):
                self.assertTrue(hardware.built_from("m", module))
            with patch("hardware.Path.read_bytes", side_effect=[note[:-1] + b"!", module.read_bytes()]):
                self.assertFalse(hardware.built_from("m", module))
            with patch("hardware.Path.read_bytes", side_effect=[b"", module.read_bytes()]):
                self.assertFalse(hardware.built_from("m", module))
            self.assertFalse(hardware.built_from("no-such-module", module))

    def serve(self, mode, failure=None, stock=True):
        import hardware
        peer = Mock()
        formats = {"return_value": "YUV"} if stock else {"side_effect": RuntimeError("unexpected decoder")}
        with patch("hardware.recover"), patch("hardware.baseline", **formats), \
                patch("hardware.lease", side_effect=failure):
            try:
                hardware.serve(peer, mode)
            except Exception:
                pass
        return [call.args[0] for call in peer.sendall.call_args_list]

    def test_reply_codes(self):
        self.assertEqual(self.serve(b"H"), [b"R"])
        self.assertEqual(self.serve(b"X"), [b"R"])
        self.assertEqual(self.serve(b"X", stock=False), [])
        self.assertEqual(self.serve(b"H", RuntimeError("hot")), [b"F"])
        self.assertEqual(self.serve(b"H", devices.DeviceError("camera_missing", "")), [b"N"])
        self.assertEqual(self.serve(b"H", devices.DeviceError("codec_missing", "")), [b"F"])
        self.assertEqual(self.serve(b"H", RuntimeError("hot"), stock=False), [])

    def test_lock_waits_for_the_previous_lease(self):
        import fcntl
        import hardware
        with tempfile.NamedTemporaryFile() as file, open(file.name, "a") as a, open(file.name, "a") as b:
            fcntl.flock(a, fcntl.LOCK_EX)
            self.assertFalse(hardware.locked(b, 0))
            timer = threading.Timer(.2, lambda: fcntl.flock(a, fcntl.LOCK_UN))
            timer.start()
            self.assertTrue(hardware.locked(b))
            timer.join()

    def assisted(self, guard):
        import hardware
        calls = []
        opened = os.open

        def cmd(*args):
            calls.append(args)
            return "YM12 MJPG H264"

        left, right = socket.socketpair()
        with left, right, patch("hardware.preflight", return_value="base"), patch("hardware.check_profile"), \
                patch("hardware.check_guard", return_value=guard), patch("hardware.memory_ready", return_value=True), \
                patch("hardware.PARAMS") as params, patch("hardware.baseline", return_value="base"), \
                patch("hardware.command", cmd), patch("hardware.unload"), \
                patch("hardware.Path.read_text", autospec=True, side_effect=lambda p, **_: {
                    "mjpeg_pscale_filter": "3", "n1_stream_fps": "30", "n1_risk_flags": "15"}[p.name]), \
                patch("hardware.os.open", side_effect=lambda *_: opened("/dev/zero", os.O_RDWR)), \
                patch("hardware.open_node", side_effect=lambda _: opened("/dev/null", os.O_RDWR)), \
                patch("hardware.devices.codec", side_effect=lambda name: SimpleNamespace(path=name)):
            params.read_text.return_value = "a=1"
            right.shutdown(socket.SHUT_WR)
            hardware.lease(left, b"A")
            reply, handles, _, _ = socket.recv_fds(right, 1, 3)
            names = [os.readlink(f"/proc/self/fd/{fd}") for fd in handles]
            for fd in handles:
                os.close(fd)
        self.assertEqual((reply, names), (b"K", ["/dev/null", "/dev/null", "/dev/zero"]))
        return next(c for c in calls if c[0] == "insmod" and "a=1" in c)

    def test_assist_lease_with_and_without_guard_build(self):
        import hardware
        self.assertEqual(self.assisted(True),
                         ("insmod", hardware.GUARD_ENC, "a=1", "n1_stream_fps=30", "n1_risk_flags=15"))
        self.assertEqual(self.assisted(False), ("insmod", hardware.FAST_ENC, "a=1", "n1_stream_fps=30"))


if __name__ == "__main__":
    unittest.main()
