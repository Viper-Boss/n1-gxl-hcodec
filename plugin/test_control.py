from http.client import HTTPConnection
import json
from contextlib import contextmanager
from pathlib import Path
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from control import ControlServer, EngineRun, Handler, ROOT, STATIC
from monitor import engine_rates


class ControlTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux pipe and descriptor semantics")
    def test_startup_drops_backlog_and_releases_after_stop(self):
        # The child provides only the ready signal and a counter. No device access.
        jpeg = (ROOT / "engine/tests/fixtures/synthetic-422.jpg").read_bytes()
        original = subprocess.Popen
        args = SimpleNamespace(enable_engine=True, on_demand=True, width=1920, height=1080, fps=60,
                               workers=2, one_kvm_port=1, decoder="d", encoder="e", heap="h",
                               engine="unused", kbps=3000)
        info = dict(switching=False, stream_mode="mjpeg", configured={},
                    input=dict(format="MJPEG", width=640, height=360, fps=30, state="locked"))
        run = EngineRun(args)

        @contextmanager
        def source(*_):
            def frames():
                for n in range(200):
                    sleep(.01)
                    yield jpeg + struct.pack("<I", n)
            yield frames()

        with TemporaryDirectory() as directory:
            signal = Path(directory) / "fake.sock"
            received = Path(directory) / "observed"
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(str(signal))
                server.listen()
                server.settimeout(3)

                def broker():
                    with server.accept()[0] as client:
                        if client.recv(1) != b"H":
                            return
                        with open("/dev/null", "rb") as dummy:
                            socket.send_fds(client, [b"K"], [dummy.fileno(), dummy.fileno()])
                        if not client.recv(1):
                            client.sendall(b"R")

                def launch(command, **kwargs):
                    self.assertTrue(all(node.startswith("fd:") for node in command[1:3]))
                    self.assertEqual(command[3:6], ["640", "360", "30"])
                    path = command[-1].split("=", 1)[1]
                    code = """
import pathlib, struct, sys, time
time.sleep(.15)
pathlib.Path(sys.argv[1]).touch()
reader = sys.stdin.buffer
pts, size = struct.unpack('<qI', reader.read(12))
number, = struct.unpack('<I', reader.read(size)[-4:])
print('{"sample_ms":1000,"h264_frames":1}', file=sys.stderr, flush=True)
pathlib.Path(sys.argv[2]).write_text(str(number))
while reader.read(8192): pass
"""
                    return original([sys.executable, "-IB", "-c", code, path, str(received)], **kwargs)

                helper = threading.Thread(target=broker, daemon=True)
                helper.start()
                with patch("control.LEASE_PATH", str(signal)), patch("control.one_kvm_source", source), \
                        patch("control.capture_source_info", return_value=info), \
                        patch("control.subprocess.Popen", side_effect=launch):
                    self.assertEqual(run.start("hardware", "test-session")[0], 202)
                    until = monotonic() + 4
                    try:
                        while (not received.exists() or not received.stat().st_size
                               or run.status()["state"] != "running") and monotonic() < until:
                            sleep(.01)
                        self.assertEqual(run.status()["state"], "running")
                        self.assertGreater(int(received.read_text()), 5)
                        self.assertEqual(int(received.read_text()), run.status()["startup_skipped"])
                        self.assertEqual(run.stop("other")[0], 403)
                    finally:
                        run.stop("test-session")
                        helper.join(3)
                        until = monotonic() + 2
                        while run.session is not None and monotonic() < until:
                            sleep(.01)
                    self.assertEqual(run.status()["state"], "idle")
                    self.assertIsNone(run.status()["active_capture"])
                    self.assertFalse(helper.is_alive())

    def test_rates_from_cumulative_counts(self):
        previous = dict.fromkeys((
            "input_frames", "input_bytes", "hardware_decoded", "hardware_decode_us", "cpu_decoded",
            "cpu_decode_us", "cpu_time_us", "encoder_input_frames", "h264_frames",
            "h264_encode_us", "h264_bytes", "mailbox_drops", "scheduler_drops",
            "decode_drops", "ready_drops",
        ), 0)
        previous.update(sample_ms=0, cpu_worker_frames=[0, 0, 0, 0])
        current = dict(
            previous, sample_ms=1000, input_frames=60, input_bytes=6_000_000,
            hardware_decoded=29, hardware_decode_us=870000,
            cpu_decoded=18, cpu_decode_us=360000, cpu_time_us=250000,
            cpu_worker_frames=[9, 9, 0, 0], encoder_input_frames=44,
            h264_frames=43, h264_encode_us=602000, h264_bytes=400000, ready_drops=3,
        )
        metrics = engine_rates(previous, current)
        self.assertEqual(metrics["hardware_ms"], 30)
        self.assertEqual(metrics["software_ms"], 20)
        self.assertEqual(metrics["encode_ms"], 14)
        self.assertEqual(metrics["cpu_workers_active"], 2)
        self.assertEqual(metrics["cpu_cores_equivalent"], 0.25)
        self.assertEqual(metrics["h264_mbps"], 3.2)
        self.assertEqual(metrics["source_mbps"], 48)
        self.assertEqual(metrics["encoder_input_fps"], 44)
        self.assertEqual(metrics["encoded_fps"], 43)
        self.assertEqual(metrics["drops_per_second"], 3)
        self.assertEqual(engine_rates(current, current), {})

    def test_preview_routes_and_control_access(self):
        with ControlServer(("127.0.0.1", 0), Handler) as http:
            http.origin = f"http://127.0.0.1:{http.server_port}"
            http.engine = EngineRun(SimpleNamespace(
                enable_engine=False, width=1920, height=1080, fps=60, workers=2
            ))
            http.assets = {route: ((ROOT / "web" / filename).read_bytes(), kind)
                           for route, (filename, kind) in STATIC.items()}
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()

            def request(method, route, origin=None, cookie=None):
                connection = HTTPConnection("127.0.0.1", http.server_port, timeout=3)
                headers = {"Content-Type": "application/json"}
                if origin:
                    headers["Origin"] = origin
                if cookie:
                    headers["Cookie"] = cookie
                try:
                    body = '{"mode":"hybrid"}' if method == "POST" else None
                    connection.request(method, route, body=body, headers=headers)
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            try:
                for route in STATIC:
                    self.assertEqual(request("GET", route)[0], 200)
                status, payload = request("GET", "/api/status")
                self.assertEqual(status, 200)
                preview = json.loads(payload)
                self.assertEqual(preview["capture"]["fps"], 60)
                self.assertFalse(preview["engine"])
                self.assertFalse(preview["enabled"])
                self.assertIsNone(preview["active_capture"])
                self.assertEqual(request("GET", "/api/source")[0], 401)
                self.assertEqual(request("GET", "/api/source", cookie="one_kvm_session=bad!")[0], 401)
                self.assertEqual(request("POST", "/api/start", "https://other.example")[0], 403)
                self.assertEqual(request("POST", "/api/start", http.origin)[0], 401)
                self.assertEqual(
                    request("POST", "/api/start", http.origin, "one_kvm_session=fixture")[0], 503
                )
            finally:
                http.shutdown()
                thread.join()

    def test_start_request_validation(self):
        import http.client
        import json
        from unittest.mock import Mock
        engine = Mock()
        engine.start.return_value = (202, "ok")
        with ControlServer(("127.0.0.1", 0), Handler) as server:
            server.origin = f"http://127.0.0.1:{server.server_port}"
            server.engine, server.assets = engine, {}
            threading.Thread(target=server.serve_forever, daemon=True).start()

            def post(body):
                client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                client.request("POST", "/api/start", json.dumps(body), {
                    "Origin": server.origin, "Cookie": "one_kvm_session=abc", "Content-Type": "application/json"})
                status = client.getresponse().status
                client.close()
                return status

            tuned = {"mode": "hardware", "hardware30": True}
            self.assertEqual(post({**tuned, "assist30": True}), 202)
            engine.start.assert_called_once_with("hardware", "abc", False, False, tuned=True, assist=True)
            self.assertEqual(post(tuned), 202)
            engine.start.assert_called_with("hardware", "abc", False, False, tuned=True)
            engine.start.reset_mock()
            for body in ({"mode": "hardware", "assist30": True}, {**tuned, "assist30": 1}, {**tuned, "assist": True},
                         {"mode": "hybrid", "hybrid60": True, "assist30": True}):
                self.assertEqual(post(body), 400, body)
            engine.start.assert_not_called()
            server.shutdown()
