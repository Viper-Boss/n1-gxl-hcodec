"""Offline control-plane and descriptor tests. No UVC or kernel module operations."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import control
from monitor import process_sample, process_rates
from mjpeg_source import SourceAuthError, SourceError, capture_source_info


def engine(seconds=0, fixed=0):
    return control.EngineRun(SimpleNamespace(
        enable_engine=True, on_demand=True, direct_uvc=True, width=1920, height=1080,
        fps=60, workers=2, one_kvm_port=1, decoder="d", encoder="e", heap="h",
        engine="dummy", kbps=3000, shared_trial_seconds=seconds, fixed_import_seconds=fixed))


class GateTests(unittest.TestCase):
    def test_opt_in_requires_all_three_flags(self):
        for name in ("enable_engine", "on_demand", "direct_uvc"):
            args = engine().args
            setattr(args, name, False)
            e = control.EngineRun(args)
            self.assertFalse(e.status()["direct_enabled"])
            self.assertFalse(e.status()["direct_active"])
            self.assertEqual(e.start("hardware", "owner", True)[0], 409)

    def test_no_metadata_probe_when_another_request_is_running(self):
        e = engine()
        e.session = "owner"
        e.direct = True
        with patch("control.capture_source_info") as auth:
            self.assertEqual(e.start("software", "other")[0], 409)
            auth.assert_not_called()

    def test_wrong_route_and_missing_auth(self):
        e = engine()
        with patch("control.capture_source_info", side_effect=SourceAuthError("denied")) as auth:
            for mode in ("software", "hybrid"):
                self.assertEqual(e.start(mode, "owner", True)[0], 409)
            auth.assert_not_called()
            self.assertEqual(e.start("hardware", "owner", True)[0], 401)
            e.direct_enabled = False
            self.assertEqual(e.start("hardware", "owner", True)[0], 409)
            self.assertIsNone(e.session)

    def test_trial_gate(self):
        with patch("control.capture_source_info") as source:
            self.assertEqual(engine().start("hardware", "x", True, True)[0], 409)
            for seconds in (4, 91, -1, 6.5):
                with self.assertRaises(ValueError):
                    engine(seconds)
            for mode, direct in (("hardware", False), ("software", True), ("hybrid", True)):
                self.assertEqual(engine(90).start(mode, "x", direct, True)[0], 409)
            source.assert_not_called()

    def test_viewer_trial(self):
        self.assertEqual(engine()._direct_trial(True, False), ([], 0))
        args = engine(20, 40).args
        for seconds in (4, 91, True, -1, 6.5):
            args.viewer_trial_seconds = seconds
            with self.assertRaises(ValueError):
                control.EngineRun(args)
        args.viewer_trial_seconds = 70
        e = control.EngineRun(args)
        self.assertEqual(e._direct_trial(False, False), ([], 0))
        flags, t = e._direct_trial(True, True)
        self.assertEqual(t, 20)
        self.assertEqual(flags, ["--uvc-shared", "--fixed-imports", "--uvc-viewer-gate",
                                 "--capture-limit=3000"])
        self.assertEqual(e._direct_trial(True, False)[1], 40)
        args.direct_uvc = False
        with self.assertRaises(ValueError):
            control.EngineRun(args)

    def test_viewer_timer_and_telemetry(self):
        args = engine().args
        args.viewer_trial_seconds = 5
        e = control.EngineRun(args)
        self.assertEqual(e._direct_trial(True, False),
                         (["--uvc-viewer-gate", "--capture-limit=3000"], 5))
        e.direct = True
        e.process = Mock()
        e.process.poll.return_value = None
        data = dict(viewer_connected=False, idle_omitted=25, idle_bytes=1000)
        e._read_statistics(map(json.dumps, [data, dict(data, idle_bytes=-1),
                                             dict(data, viewer_connected=1),
                                             dict(data, idle_omitted=False)]))
        self.assertEqual(e.viewer_stats, data)
        self.assertFalse(e.last_encoded)
        e._expire_trial(Mock())
        e.process.stdin.close.assert_not_called()
        e._expire_trial(e.process)
        e.process.stdin.close.assert_called_once_with()

    def test_fixed_import_policy(self):
        self.assertEqual(engine().status()["fixed_import_seconds"], 0)
        for bad in (-1, 4, 91, 5.5):
            with self.assertRaises(ValueError):
                engine(fixed=bad)
        args = engine(fixed=5).args
        args.direct_uvc = False
        with self.assertRaises(ValueError):
            control.EngineRun(args)
        e = engine(fixed=5)
        e.process = Mock()
        e.process.poll.return_value = None
        e._expire_trial(e.process)
        e.process.stdin.close.assert_not_called()
        e.direct = True
        e._expire_trial(e.process)
        e.process.stdin.close.assert_called_once_with()

    def test_import_metrics(self):
        e = engine()
        e.direct = True
        data = dict(hcodec_indices=4, binds=4, changes=0, reuses=26, qbuf_ns=5000000)
        e._read_statistics(map(json.dumps, [data, dict(data, binds=5), dict(data, qbuf_ns=-1),
                                             dict(data, changes=True), dict(data, hcodec_indices=3)]))
        self.assertEqual(e.status()["hcodec_imports"], data)

    def test_timer_cannot_stop_next_run(self):
        e = engine(5)
        e.direct = e.shared = True
        child = Mock()
        child.poll.return_value = None
        e.process = child
        e._expire_trial(Mock())
        self.assertFalse(e.stop_requested)
        child.stdin.close.assert_not_called()
        e._expire_trial(child)
        self.assertTrue(e.stop_requested)
        child.stdin.close.assert_called_once_with()

    def test_http_gate(self):
        with control.ControlServer(("127.0.0.1", 0), control.Handler) as server:
            server.origin = f"http://127.0.0.1:{server.server_port}"
            server.engine = engine()
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            def send(flag, origin=server.origin, cookie="one_kvm_session=demo", shared=False):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                try:
                    conn.request("POST", "/api/start", json.dumps(dict(mode="hardware", direct=flag, shared=shared)),
                                 headers={"Content-Type": "application/json", "Origin": origin, "Cookie": cookie})
                    return conn.getresponse().status
                finally:
                    conn.close()
            try:
                with patch.object(server.engine, "start", return_value=(202, "test")) as launch:
                    self.assertEqual(send(True, "https://other.invalid"), 403)
                    self.assertEqual(send(True, cookie=""), 401)
                    self.assertEqual(send(1), 400)
                    self.assertEqual(send("true"), 400)
                    self.assertEqual(send(True, shared=1), 400)
                    launch.assert_not_called()
                    self.assertEqual(send(True), 202)
                    launch.assert_called_once_with("hardware", "demo", True, False)
                    self.assertEqual(send(True, shared=True), 202)
                    launch.assert_called_with("hardware", "demo", True, True)
                with patch.object(server.engine, "stop", return_value=(202, "test")) as stop:
                    for body, code in ((None, 202), ("{}", 202), ("1", 400), ("{", 400)):
                        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                        try:
                            conn.request("POST", "/api/stop", body, headers={"Origin":server.origin,
                                         "Content-Type":"application/json","Cookie":"one_kvm_session=demo"})
                            reply = conn.getresponse()
                            self.assertEqual(reply.status, code)
                            self.assertIn("message", json.loads(reply.read()))
                        finally:
                            conn.close()
                    self.assertEqual(stop.call_count, 2)
            finally:
                server.shutdown()
                t.join(2)

    def test_direct_auth_reads_metadata_only(self):
        with patch("mjpeg_source.HTTPConnection") as http, \
                patch("mjpeg_source.devices.camera", return_value=SimpleNamespace(path="/dev/video1")):
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [
                b'{"device":"/dev/video1"}', b'{"mode":"mjpeg","switching":false}',
                b'{"device":"/dev/video2"}', b'{"mode":"mjpeg","switching":false}']
            self.assertEqual(capture_source_info(1, "owner", direct=True)["stream_mode"], "mjpeg")
            with self.assertRaises(SourceError):
                capture_source_info(1, "owner", direct=True)
            self.assertEqual([call.args[1] for call in http.return_value.request.call_args_list],
                             ["/api/config/video", "/api/stream/mode"] * 2)

    def test_heartbeat_stall_peer_and_reauth(self):
        e = engine()
        proc = Mock()
        proc.poll.return_value = None
        with patch("control.monotonic", return_value=100), patch("control.select.select") as ready:
            with self.assertRaisesRegex(SourceError, "\u79bb\u7ebf"):
                e._watch_direct(proc, None, "owner")
            e.owner_seen = 100
            with self.assertRaisesRegex(SourceError, "H.264"):
                e._watch_direct(proc, None, "owner")
            e.last_encoded = 100
            ready.return_value = ([1], [], [])
            with self.assertRaisesRegex(SourceError, "\u65ad\u5f00"):
                e._watch_direct(proc, None, "owner")
            ready.return_value = ([], [], [])
            e.last_encoded = 116
            with patch("control.monotonic", side_effect=[100, 116]), \
                    patch.object(e, "source_info", side_effect=SourceAuthError("expired")):
                with self.assertRaises(SourceAuthError):
                    e._watch_direct(proc, None, "owner")


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux UVC and SCM_RIGHTS")
class LinuxTests(unittest.TestCase):
    def test_process_samples(self):
        a = process_sample(os.getpid(), 1)
        self.assertGreater(a[3], 0)
        b = (a[0], 3, a[2] + 1, None)
        rates = process_rates(a, b)
        self.assertAlmostEqual(rates["cpu_percent"], 50)
        self.assertIsNone(rates["pss_bytes"])
        self.assertNotIn("cpu_percent", process_rates(a, ((0, 1), 2, 2, 1)))

    def card(self):
        """/dev/null dressed up as the identified capture node."""
        self.sysfs = tempfile.TemporaryDirectory()
        self.addCleanup(self.sysfs.cleanup)
        device = os.stat("/dev/null").st_rdev
        number = f"{os.major(device)}:{os.minor(device)}"
        (Path(self.sysfs.name) / "dev").write_text(number)
        return SimpleNamespace(path="/dev/null", paths=["/dev/null"], dev=number, sysfs=Path(self.sysfs.name))

    def test_refuse_busy_before_driver_swap(self):
        import hardware
        peer = Mock()
        with patch("hardware.preflight"), patch("hardware.PARAMS"), patch("hardware.command") as cmd, \
                patch("hardware.devices.camera", return_value=self.card()), \
                patch("hardware.subprocess.run", return_value=SimpleNamespace(returncode=0)):
            hardware.lease(peer, b"U")
            cmd.assert_not_called()
            peer.sendall.assert_called_once_with(b"B")

    def test_sandbox_fuser_is_strict_about_device_users_and_unknown_errors(self):
        import hardware
        msg = b"Cannot open a network socket.\n" * 3
        for code, out, err, may_probe in (
                (1, b"", msg, True), (1, b"", b"", True),
                (0, b" 123", msg, False), (0, b"", msg, False),
                (1, b" 123", msg, False), (2, b"", msg, False),
                (1, b"", msg + b"Permission denied\n", False),
                (1, b"", msg[:-1], False)):
            result = SimpleNamespace(returncode=code, stdout=out, stderr=err)
            with self.subTest(code=code, out=out, err=err), \
                    patch("hardware.devices.camera", return_value=self.card()), \
                    patch("hardware.subprocess.run", return_value=result) as probe, \
                    patch("hardware.open_node", side_effect=OSError("busy")) as op:
                with self.assertRaises(OSError if may_probe else RuntimeError):
                    hardware.reserve_camera()
                self.assertEqual(op.called, may_probe)
                self.assertEqual(probe.call_args.kwargs["env"]["LC_ALL"], "C")

    def test_shared_reservation_rejects_mismatches(self):
        import hardware
        for size, count, memory in ((1<<20, 2, 4), (0, 2, 4), (1<<23, 2, 4),
                                    (1<<20, 3, 4), (1<<20, 2, 1)):
            def ioctl(fd, op, buf):
                if op == 0x80685600:
                    buf[:8] = b"uvcvideo"
                    struct.pack_into("I", buf, 88, 0x04200001)
                elif op == 0xc0d05604:
                    struct.pack_into("II4s", buf, 8, 1920, 1080, b"MJPG")
                    struct.pack_into("I", buf, 28, size)
                elif op == 0xc0cc5615:
                    struct.pack_into("II", buf, 12, 1, 30)
                else:
                    self.assertEqual(op, 0xc0145608)
                    self.assertEqual(struct.unpack("5I", buf), (2, 1, 4, 0, 0))
                    struct.pack_into("III", buf, 0, count, 1, memory)
            with patch("hardware.subprocess.run", return_value=SimpleNamespace(returncode=1, stdout=b"", stderr=b"")),  \
                    patch("hardware.devices.camera", return_value=self.card()), \
                    patch("hardware.fcntl.ioctl", ioctl):
                if size == 1<<20 and count == 2 and memory == 4:
                    os.close(hardware.reserve_camera(True))
                else:
                    with self.assertRaises(RuntimeError):
                        hardware.reserve_camera(True)

    def test_reserve_format_cadence_exclusivity(self):
        import hardware
        for fmt, fps, busy in ((b"MJPG", 30, False), (b"YUYV", 30, False), (b"MJPG", 60, False),
                               (b"MJPG", 30, True)):
            calls = []
            def ioctl(fd, op, buf):
                calls.append(op)
                if op == 0x80685600:
                    buf[:8] = b"uvcvideo"
                    struct.pack_into("I", buf, 88, 0x04200001)
                elif op == 0xc0d05604:
                    struct.pack_into("II4s", buf, 8, 1920, 1080, fmt)
                elif op == 0xc0cc5615:
                    struct.pack_into("II", buf, 12, 1, fps)
                else:
                    self.assertEqual(op, 0xc0145608)
                    self.assertEqual(struct.unpack("5I", buf), (2, 1, 1, 0, 0))
                    if busy:
                        raise OSError("busy")
            with patch("hardware.subprocess.run", return_value=SimpleNamespace(returncode=1, stdout=b"", stderr=b"")), \
                    patch("hardware.devices.camera", return_value=self.card()), \
                    patch("hardware.fcntl.ioctl", ioctl):
                if fmt == b"MJPG" and fps == 30 and not busy:
                    fd = hardware.reserve_camera()
                    self.assertFalse(os.get_blocking(fd))
                    os.close(fd)
                else:
                    with self.assertRaises((OSError, RuntimeError)):
                        hardware.reserve_camera()
                self.assertEqual(len(calls), 2 if fmt != b"MJPG" else 3 if fps != 30 else 4)

    def test_camera_handoff_and_rollback(self):
        for mode in (b"U", b"D"):
            self.check_handoff(mode)

    def check_handoff(self, mode):
        import hardware
        op = os.open
        def open_node(node):
            return op("/dev/zero" if node.path == "meson-video-decoder" else "/dev/null", os.O_RDWR)
        calls = []
        def cmd(*args):
            calls.append(args)
            return "YM12 MJPG H264"
        left, right = socket.socketpair()
        with left, right, patch("hardware.preflight", return_value="baseline"), \
                patch("hardware.PARAMS"), patch("hardware.baseline", return_value="baseline"), \
                patch("hardware.command", cmd), patch("hardware.open_node", side_effect=open_node), \
                patch("hardware.reserve_camera", side_effect=lambda shared: op("/dev/full", os.O_RDWR)) as reserve, \
                patch("hardware.devices.codec", side_effect=lambda name: SimpleNamespace(path=name)), \
                patch("hardware.unload", side_effect=lambda mod: calls.append(("unload", mod))):
            right.shutdown(socket.SHUT_WR)
            hardware.lease(left, mode)
            reserve.assert_called_once_with(shared=mode == b"D")
            reply, handles, _, _ = socket.recv_fds(right, 1, 3)
            try:
                self.assertEqual(reply, b"K")
                self.assertEqual([os.readlink(f"/proc/self/fd/{n}") for n in handles],
                                 ["/dev/full", "/dev/zero", "/dev/null"])
                self.assertEqual(calls[-4:-1], [("unload", "amvenc_avc"), ("unload", "meson_vdec"),
                                                ("insmod", hardware.STOCK)])
            finally:
                for fd in handles:
                    os.close(fd)

    def test_direct_lifecycle(self):
        for exit_case in ("stop", "no_restore", "early_exit", "lease_lost", "no_ack", "bad_exit", "stuck"):
            with self.subTest(exit_case=exit_case):
                self.run_engine(exit_case)

    def run_engine(self, exit_case):
        e = engine()
        original = subprocess.Popen
        cmdlog = []
        with tempfile.TemporaryDirectory() as root, socket.socket(socket.AF_UNIX) as server:
            path = root + "/broker"
            server.bind(path)
            server.listen()
            server.settimeout(4)
            messages = []
            def broker():
                with server.accept()[0] as peer, open("/dev/null", "rb") as fd:
                    messages.append(peer.recv(1))
                    socket.send_fds(peer, [b"K"], [fd.fileno()] * 3)
                    if exit_case != "lease_lost":
                        messages.append(peer.recv(1))
                        if exit_case != "no_restore":
                            peer.sendall(b"R")
            def launch(cmd, **kw):
                cmdlog.append((cmd, kw))
                code = """
import sys, os, time, pathlib
for fd in sys.argv[2:]: os.fstat(int(fd))
pathlib.Path(sys.argv[1]).touch()
print('{"sample_ms":1000,"h264_frames":30}', file=sys.stderr, flush=True)
assert sys.stdin.buffer.read(1) == b""
"""
                if exit_case == "stuck":
                    code += "time.sleep(8)"
                elif exit_case != "no_ack":
                    code += """print('{"uvc_stopped":true}', file=sys.stderr, flush=True)
"""
                if exit_case == "bad_exit":
                    code += "raise SystemExit(1)"
                if exit_case == "early_exit":
                    code = "raise SystemExit(1)"
                return original([sys.executable, "-IB", "-c", code, cmd[-1].split("=", 1)[1],
                                 *map(str, kw["pass_fds"])], **kw)
            t = threading.Thread(target=broker, daemon=True)
            t.start()
            with patch("control.one_kvm_source") as upstream, patch("control.LEASE_PATH", path), \
                    patch("control.subprocess.Popen", side_effect=launch), \
                    patch("control.capture_source_info", return_value={"switching": False, "stream_mode": "mjpeg"}):
                self.assertEqual(e.start("hardware", "owner", True)[0], 202)
                until = monotonic() + 4
                while e.state == "starting" and monotonic() < until:
                    sleep(.01)
                try:
                    if exit_case not in ("early_exit", "lease_lost"):
                        self.assertEqual(e.state, "running")
                        self.assertEqual(e.status()["active_capture"]["fps"], 30)
                        self.assertTrue(e.status()["direct_active"])
                        self.assertEqual(e.stop("other")[0], 403)
                        self.assertEqual(e.start("hardware", "owner", True)[0], 409)
                        self.assertEqual(e.offer("other", {})[0], 403)
                        self.assertEqual(e.stop("owner")[0], 202)
                    while e.session is not None and monotonic() < until:
                        sleep(.01)
                    self.assertIsNone(e.session)
                    self.assertFalse(e.status()["direct_active"])
                    self.assertEqual(e.state, "idle" if exit_case == "stop" else "error")
                    if exit_case in ("no_restore", "lease_lost"):
                        self.assertIn("\u672a\u786e\u8ba4", e.error)
                    if exit_case in ("no_ack", "bad_exit", "stuck"):
                        self.assertIn("回收", e.error)
                    upstream.assert_not_called()
                    cmd, kw = cmdlog[0]
                    uvc, dec, enc = kw["pass_fds"]
                    self.assertEqual(kw["stdin"], subprocess.PIPE)
                    self.assertIn("--uvc-stop-stdin", cmd)
                    self.assertEqual(cmd[1:6], [f"fd:{dec}", f"fd:{enc}", "1920", "1080", "30"])
                    self.assertIn(f"--uvc=fd:{uvc}", cmd)
                    self.assertIn("--mode=hardware", cmd)
                    self.assertFalse(any("heap" in v for v in cmd))
                    t.join(2)
                    self.assertEqual(messages, [b"U"] if exit_case == "lease_lost" else [b"U", b""])
                finally:
                    e.stop("owner")
