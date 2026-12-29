"""Automatic restarts with real child processes and a fake broker. No hardware."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import control
from control import EngineRun
from mjpeg_source import SourceError, checked_frames

JPEG = (Path(__file__).parent / "engine/tests/fixtures/synthetic-422.jpg").read_bytes()


def engine(**options):
    values = dict(enable_engine=True, on_demand=True, width=1920, height=1080, fps=60, workers=2,
                  one_kvm_port=3389, engine="engine", decoder="d", encoder="e", heap="h", kbps=3000,
                  auto_recover=True, hardware_30=True, assist_30=True)
    return EngineRun(SimpleNamespace(**{**values, **options}))


class PolicyTests(unittest.TestCase):
    def plan(self, code="vdec_wait", ran=5, trial=False, **state):
        e = engine()
        for key, value in state.items():
            setattr(e, key, value)
        return e, e._plan_recovery(code, ran, trial)

    def test_only_a_proven_run_restarts(self):
        self.assertTrue(self.plan()[1])
        self.assertFalse(self.plan(ran=0)[1])
        self.assertFalse(self.plan(trial=True)[1])
        self.assertFalse(self.plan(stop_requested=True)[1])
        self.assertFalse(self.plan(lease="unconfirmed")[1])
        self.assertFalse(self.plan(auto_recover=False)[1])
        for code in control.FINAL_FAULTS:
            self.assertFalse(self.plan(code)[1], code)

    def test_restarts_are_bounded_and_reset_after_a_stable_run(self):
        e, _ = self.plan()
        attempts = [e.recovery["attempt"]]
        while e._plan_recovery("vdec_wait", 2, False):
            attempts.append(e.recovery["attempt"])
        self.assertEqual(attempts, list(range(1, len(control.BACKOFF) + 1)))
        self.assertIsNone(e.recovery)
        e, _ = self.plan()
        for _ in range(20):
            self.assertTrue(e._plan_recovery("vdec_wait", control.STABLE_SECONDS, False))
            self.assertEqual(e.recovery["attempt"], 1)

    def test_assist_needs_its_switch_and_profile(self):
        self.assertTrue(engine().status()["assist30_enabled"])
        self.assertFalse(engine(assist_30=False).status()["assist30_enabled"])
        self.assertFalse(engine(hardware_30=False).status()["assist30_enabled"])
        for e, mode, tuned in ((engine(assist_30=False), "hardware", True), (engine(), "hardware", False),
                               (engine(), "hybrid", True)):
            self.assertEqual(e.start(mode, "owner", tuned=tuned, assist=True)[0], 409)

    def test_damaged_frames_are_skipped_only_with_evidence(self):
        size = dict(width=640, height=360)
        cut = JPEG[:-200]
        bad = []
        count = lambda: bad.append(1)
        # A card that never writes the end marker keeps working.
        self.assertEqual(len(list(checked_frames([cut] * 100, size, damaged=count))), 100)
        self.assertEqual(len(list(checked_frames([JPEG] * 29 + [cut], size, damaged=count))), 30)
        self.assertFalse(bad)
        frames = [JPEG + b"\0" * 64] * 30 + [cut, JPEG, cut, JPEG]
        self.assertEqual(len(list(checked_frames(frames, size, damaged=count))), 32)
        self.assertEqual(len(bad), 2)
        with self.assertRaises(SourceError) as caught:
            list(checked_frames([JPEG] * 30 + [cut] * 30, size))
        self.assertEqual(caught.exception.code, "source_damaged")

    def test_engine_fault_is_validated(self):
        e = engine()
        e._read_statistics([b'{"engine_fault":"rm -rf","message":"x"}', b'{"engine_fault":["panic"],"message":"x"}',
                            b'{"engine_fault":"panic","message":5}'])
        self.assertIsNone(e.engine_fault)
        e._read_statistics([b'{"engine_fault":"webrtc_socket","message":"bind 192.168.1.2"}',
                            b'{"engine_fault":"panic","message":"later"}'])
        self.assertEqual(e.engine_fault, ("webrtc_socket", None))


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux pipes and SCM_RIGHTS")
class RestartTests(unittest.TestCase):
    """`script` holds one behaviour per engine process."""

    @contextmanager
    def world(self, script, camera=None, silent=()):
        info = dict(switching=False, stream_mode="mjpeg", configured={},
                    input=dict(format="MJPEG", width=640, height=360, fps=30, state="locked"))
        self.launched = []
        self.requests = []

        @contextmanager
        def source(*_):
            def frames():
                while True:
                    time.sleep(.002)
                    yield JPEG
            yield frames()

        popen = subprocess.Popen
        code = """
from pathlib import Path
import os, signal, sys, time
def say(text): print(text, file=sys.stderr, flush=True)
Path(sys.argv[1]).touch()
case = sys.argv[2]
if case != "never":
    say('{"first_h264":true}')
if case in ("exit", "kill", "never"):
    until = time.monotonic() + .25
    while time.monotonic() < until: os.read(0, 65536)
    if case == "exit":
        say('{"engine_fault":"vdec_wait","message":"completion timed out","final":"x"}')
        sys.exit(1)
    if case == "kill": os.kill(os.getpid(), signal.SIGKILL)
    sys.exit(3)
frames = 0
while os.read(0, 65536):
    frames += 1
    if frames % 100 == 0: say('{"sample_ms":%d,"h264_frames":%d}' % (frames, frames))
"""

        def launch(cmd, **kwargs):
            case = script[min(len(self.launched), len(script) - 1)]
            self.launched.append(case)
            return popen([sys.executable, "-IB", "-c", code, cmd[-1].split("=", 1)[1], case], **kwargs)

        with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_UNIX) as server:
            path = folder + "/lease"
            server.bind(path)
            server.listen()
            closing = threading.Event()

            def broker():
                while True:
                    try:
                        peer = server.accept()[0]
                    except OSError:
                        return
                    with peer, open("/dev/null") as dev:
                        request = peer.recv(1)
                        self.requests.append(request)
                        if closing.is_set():
                            return
                        if request == b"X":
                            peer.sendall(b"R")
                            continue
                        socket.send_fds(peer, [b"K"], [dev.fileno()] * 2)
                        peer.recv(1)
                        if len(self.launched) not in silent:
                            peer.sendall(b"R")

            thread = threading.Thread(target=broker, daemon=True)
            thread.start()
            with patch("control.LEASE_PATH", path), patch("control.capture_source_info", return_value=info), \
                    patch("control.one_kvm_source", source), patch("control.BACKOFF", (.1, .1, .1)), \
                    patch("control.CAMERA_SETTLE", .1), patch("control.CONFIRM_DELAYS", (.05, .05)), \
                    patch("devices.camera", side_effect=camera or (lambda _=None: SimpleNamespace(
                        port="1-1", devnum=1, path="/dev/video1"))), \
                    patch("control.subprocess.Popen", side_effect=launch), patch("sys.stderr"):
                try:
                    yield
                finally:
                    closing.set()
                    with socket.socket(socket.AF_UNIX) as last:
                        last.connect(path)
                        last.sendall(b"?")
                    thread.join(2)

    def wait(self, test, seconds=6):
        until = time.monotonic() + seconds
        while not test():
            self.assertLess(time.monotonic(), until, "condition not reached")
            time.sleep(.01)

    def test_restart_after_engine_fault_then_stop(self):
        with self.world(["exit", "kill", "ok"]):
            e = engine()
            self.assertEqual(e.start("hardware", "private-session")[0], 202)
            self.wait(lambda: len(self.launched) == 3 and e.state == "running")
            status = e.status()
            self.assertEqual([(f["code"], f["exit_code"], f["signal"], f["action"]) for f in status["faults"]],
                             [("vdec_wait", 1, None, "restart"), ("engine_signal", None, "SIGKILL", "restart")])
            self.assertEqual(status["faults"][0]["detail"], "completion timed out")
            self.assertEqual((status["recoveries"], status["generation"], status["lease"]), (2, 3, "active"))
            self.assertNotIn("private-session", json.dumps(status))
            self.assertEqual(e.start("hardware", "private-session")[0], 409)
            self.assertEqual(e.stop("other")[0], 403)
            self.assertEqual(e.stop("private-session")[0], 202)
            self.wait(lambda: e.session is None)
            self.assertEqual((e.state, e.error, e.lease, len(self.launched)), ("idle", None, "restored", 3))

    def test_first_start_failure_and_exhausted_budget(self):
        with self.world(["never"]):
            e = engine()
            e.start("hardware", "owner")
            self.wait(lambda: e.session is None)
            self.assertEqual((e.state, len(self.launched)), ("error", 1))
            self.assertEqual(e.status()["faults"][0]["code"], "engine_exit")
        with self.world(["exit"]):
            e = engine()
            e.start("hardware", "owner")
            self.wait(lambda: e.session is None)
            self.assertEqual((e.state, len(self.launched)), ("error", 4))
            self.assertIn("vdec_wait", e.error)
            self.assertEqual([f["action"] for f in e.faults], ["restart"] * 3 + ["stop"])

    def test_stop_while_waiting(self):
        with self.world(["exit"]), patch("control.BACKOFF", (30,)):
            e = engine()
            e.start("hardware", "owner")
            self.wait(lambda: e.state == "recovering")
            status = e.status()
            self.assertEqual((status["recovery"]["fault"], status["recovery"]["attempt"]), ("vdec_wait", 1))
            self.assertGreater(status["recovery"]["retry_in_s"], 25)
            self.assertEqual(status["lease"], "restored")
            self.assertEqual(e.stop("other")[0], 403)
            self.assertEqual(e.stop("owner")[0], 202)
            self.wait(lambda: e.session is None)
            self.assertEqual((e.state, e.error, len(self.launched)), ("idle", None, 1))

    def test_heartbeat_ends_the_wait(self):
        with self.world(["exit"]), patch("control.BACKOFF", (30,)), patch("control.HEARTBEAT_TIMEOUT", .8):
            e = engine()
            e.start("hardware", "owner")
            self.wait(lambda: e.session is None)
            self.assertEqual((e.state, len(self.launched)), ("error", 1))

    def test_unplugged_card_is_awaited(self):
        import devices
        present = [True]

        def camera(_=None):
            if not present[0]:
                raise devices.DeviceError("camera_missing", "")
            return SimpleNamespace(port="1-1", devnum=1, path="/dev/video1")

        with self.world(["ok"], camera):
            e = engine()
            e.start("hardware", "owner")
            self.wait(lambda: e.state == "running")
            present[0] = False
            self.wait(lambda: e.state == "recovering" and e.recovery["waiting"] == "camera")
            self.assertEqual(e.status()["faults"][0]["code"], "camera_missing")
            time.sleep(.5)  # Longer than the whole retry budget.
            self.assertEqual(len(self.launched), 1)
            present[0] = True
            self.wait(lambda: e.state == "running")
            self.assertEqual((e.camera.losses, e.camera.returns, len(self.launched)), (1, 1, 2))
            e.stop("owner")
            self.wait(lambda: e.session is None)

    def test_unconfirmed_driver_is_checked_again_not_restarted(self):
        with self.world(["exit"], silent=(1,)):
            e = engine()
            e.start("hardware", "owner")
            self.wait(lambda: e.session is None)
            self.assertEqual((e.state, len(self.launched)), ("error", 1))
            self.wait(lambda: e.lease == "restored")
            self.assertEqual(self.requests, [b"H", b"X"])


if __name__ == "__main__":
    unittest.main()
