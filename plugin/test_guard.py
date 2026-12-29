"""No camera or kernel driver required. Exercise blocked pipes and FD handback."""
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from control import EngineRun
from monitor import RunSummary, host_sample, host_rates


def engine():
    return EngineRun(SimpleNamespace(enable_engine=True, on_demand=True, width=1920, height=1080,
        fps=60, workers=2, one_kvm_port=3389, engine="engine", decoder="d", encoder="e",
        heap="h", kbps=3000))


class SummaryTests(unittest.TestCase):
    def test_missing_or_fragmented_cma_is_not_an_allocation_guarantee(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            (p / "stat").write_text("cpu 0 1 2 3 4 5 6 7\n")
            mem = p / "meminfo"
            mem.write_text("MemTotal: 4000 kB\nMemAvailable: 1000 kB\n")
            self.assertNotIn("cma_free_bytes", host_rates(None, host_sample(p)))
            mem.write_text(mem.read_text() + "CmaFree: 1 kB\nCmaTotal: 400 kB\n")
            out = host_rates(None, host_sample(p))
            self.assertEqual(out["cma_total_bytes"], 409600)
            self.assertEqual(out["cma_free_bytes"], 1024)
            a = RunSummary()
            a.host(out)
            a.host({"cma_free_bytes": 5000})
            a.host({})
            self.assertEqual(a.snapshot()["cma_min_bytes"], 1024)

    def test_validated_windows_and_time_weighted_summary(self):
        a = RunSummary()
        window = dict(hcodec_window=1, fps=60, p_frames=59, p_late=1, p1_frames=1,
                      p1_late=0, p_max_us=18110, p95_us=13000, p1_max_us=13000,
                      idr_frames=1, idr_max_us=22000, p_cpu=23, p_hw=36, p_cpu_us=400000,
                      p_hw_us=390000, idr_bytes=40000, p_bytes=240000)
        for bad in ({"p_hw": False}, {"p1_late": 2}, {"p_frames": 300}, {"fps": 0},
                    {"p_max_us": -5}, {"p95_us": 20000}, {"p1_max_us": 10**30}):
            a.window(dict(window, **bad))
            self.assertFalse(a.last)
        a.window(dict(window, sdp="ignore", owner="ignore"))
        a.window(window)
        self.assertNotIn("owner", a.last)
        a.window(dict(window, hcodec_window=2))
        a.observe(dict(sample_ms=1000, h264_frames=59, h264_bytes=400000), {"h264_mbps": 3.2})
        a.observe(dict(sample_ms=2500, h264_frames=150, h264_bytes=937500), {"h264_mbps": 2.87})
        out = a.snapshot()
        self.assertEqual((out["mean_fps"], out["mean_mbps"], out["peak_mbps"]), (60, 3, 3.2))
        self.assertEqual((out["p_frames"], out["p_late"], out["p_max_us"]), (118, 2, 18110))

    def test_whole_run_quantiles_and_nested_timings(self):
        s = RunSummary()
        def add(seq, values):
            n = len(values)
            s.window(dict(hcodec_window=seq, fps=60, p_frames=n, p_late=0, p1_frames=0,
                          p1_late=0, p_max_us=max(values), p95_us=min(values), p1_max_us=0,
                          idr_frames=0, idr_max_us=0, p_cpu=0, p_hw=n, p_cpu_us=0, p_hw_us=sum(values),
                          idr_bytes=0, p_bytes=100, p_us=values, submit_us=300, capture_us=9500,
                          qbuf_us=150, poll_us=9300, capture_dq_us=130, held=2, resumed=1,
                          max_hold_us=1250, slow_cpu=False, slow_p1=False, address="discard"))
        add(1, [12003]*96 + [12998]*3)
        add(2, [16002])
        out = s.snapshot()
        self.assertEqual((out["p95_upper_us"],out["p99_upper_us"]), (12010,13000))
        self.assertEqual(out["p_worst_window"]["capture_dq_us"], 130)
        self.assertEqual(out["p_worst_window"]["hcodec_window"], 2)
        self.assertEqual((out["held"],out["resumed"],out["max_hold_us"]), (2,1,1250))
        self.assertNotIn("address", json.dumps(out))
        self.assertNotIn("p_us", s.last)
        add(3, [11000]*257)
        self.assertIsNone(s.snapshot()["p95_upper_us"])
        self.assertEqual(s.snapshot()["p_worst_window"]["hcodec_window"], 2)

    def test_partial_window_keeps_totals_but_does_not_inflate_peak(self):
        s = RunSummary()
        s.observe(dict(sample_ms=1000, h264_frames=60, h264_bytes=250000), {})
        s.observe(dict(sample_ms=1012, h264_frames=61, h264_bytes=300000, ready_drops=1),
                  {"h264_mbps":33.33})
        self.assertEqual(s.snapshot()["peak_mbps"], 2)
        self.assertAlmostEqual(s.snapshot()["mean_mbps"], 2400 / 1012)
        self.assertEqual(s.snapshot()["drops"], 1)

    def test_input_to_output_includes_idr_and_is_bounded(self):
        s = RunSummary()
        s.idrs = 1
        s.total_p = 19
        stats = dict(p_frames=19, idr_frames=1)
        for malformed in (None, [], [50], [False]*20, [0]*20, [-1]*20, [1e20]*20):
            s.pipeline(dict(stats, ingest_us=malformed))
        self.assertIsNone(s.snapshot()["ingest_mean_us"])
        s.pipeline(dict(stats, ingest_us=[49021]*19 + [73420]))
        out = s.snapshot()
        self.assertEqual(out["ingest_frames"],20)
        self.assertEqual(out["ingest_p95_upper_us"],49100)
        self.assertEqual(out["ingest_max_us"],73420)
        self.assertAlmostEqual(out["ingest_mean_us"],(49021*19+73420)/20)

    def test_first_key_must_not_skip_setup_or_direct_checks(self):
        for ready, direct, state in ((False, False, "starting"), (True, True, "starting"),
                                      (True, False, "running")):
            e = engine()
            e.state, e.feed_ready, e.direct = "starting", ready, direct
            e._read_statistics([b'{"first_h264":1}', b'{"first_h264":true,"payload":"extra"}'])
            self.assertEqual(e.state, "starting")
            e._read_statistics([b'{"first_h264":true}'])
            self.assertEqual(e.state, state)

    def test_malformed_stats_do_not_claim_ready(self):
        e = engine()
        e.state = "starting"
        e.feed_ready = True
        e._read_statistics([b"invalid", b"null", b"[]", b'{"h264_frames":true,"sample_ms":1}',
                            b'{"sample_ms":false,"h264_frames":300}'])
        self.assertEqual(e.state, "starting")
        e._read_statistics([b'{"sample_ms":500,"h264_frames":1}'])
        self.assertEqual(e.state, "running")


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux pipes and SCM_RIGHTS")
class GuardTests(unittest.TestCase):
    def test_real_child_with_blocked_pipe(self):
        for case, message in (("no_frame", "首帧"), ("stall", "停滞"), ("lost", "硬件服务"),
                              ("ignored_term", "停滞"), ("unconfirmed", "恢复")):
            with self.subTest(case=case):
                self.run_case(case, message)

    def run_case(self, case, text):
        e = engine()
        jpeg = (Path(__file__).parent / "engine/tests/fixtures/synthetic-422.jpg").read_bytes()
        info = dict(switching=False, stream_mode="mjpeg", configured={},
                    input=dict(format="MJPEG", width=640, height=360, fps=30, state="locked"))

        @contextmanager
        def source(*_):
            def frames():
                while True:
                    time.sleep(.002)
                    yield jpeg
            yield frames()

        popen = subprocess.Popen
        with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_UNIX) as server:
            path = folder + "/lease"
            server.bind(path)
            server.listen()
            server.settimeout(6)
            events = []

            def broker():
                with server.accept()[0] as peer, open("/dev/null") as dev:
                    events.append(peer.recv(1))
                    socket.send_fds(peer, [b"K"], [dev.fileno()] * 2)
                    if case != "lost":
                        events.append(peer.recv(1))
                        if case != "unconfirmed":
                            peer.sendall(b"R")

            def launch(cmd, **kwargs):
                code = """
from pathlib import Path
import sys, time, signal
if sys.argv[2] == 'ignored_term':
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
Path(sys.argv[1]).touch()
if sys.argv[2] != 'no_frame':
    print('{"sample_ms":550,"h264_frames":16}', file=sys.stderr, flush=True)
time.sleep(9)
"""
                return popen([sys.executable, "-IB", "-c", code, cmd[-1].split("=", 1)[1], case],
                             **kwargs)

            t = threading.Thread(target=broker, daemon=True)
            t.start()
            with patch("control.LEASE_PATH", path), patch("control.capture_source_info", return_value=info), \
                    patch("control.PROGRESS_TIMEOUT", .32), patch("control.one_kvm_source", source), \
                    patch("control.subprocess.Popen", side_effect=launch):
                self.assertEqual(e.start("hardware", "private-session")[0], 202)
                states = []
                deadline = time.monotonic() + 5
                while e.session and time.monotonic() < deadline:
                    states.append(e.state)
                    time.sleep(.01)
                t.join(1)
                status = e.status()
                self.assertEqual(status["state"], "error")
                self.assertIn(text, status["error"])
                self.assertNotIn("private-session", json.dumps(status))
                self.assertEqual(events[0], b"H")
                self.assertFalse(t.is_alive())
                self.assertIsNone(e.process)
                if case == "no_frame":
                    self.assertNotIn("running", states)
                elif case != "lost":
                    self.assertIn("running", states)
                if case in ("lost", "unconfirmed"):
                    self.assertEqual(status["lease"], "unconfirmed")
                    self.assertEqual(e.start("hardware", "private-session")[0], 503)
                else:
                    self.assertEqual(status["lease"], "restored")
                    self.assertEqual(events[1], b"")


class ProfileTests(unittest.TestCase):
    def test_profile_is_opt_in_and_never_uses_direct_capture(self):
        a = engine().args
        self.assertFalse(EngineRun(a).status()["hybrid60_enabled"])
        a.hybrid_60 = True
        e = EngineRun(a)
        self.assertTrue(e.status()["hybrid60_enabled"])
        for name, wrong in (("workers", 1), ("kbps", 5000), ("on_demand", False),
                            ("enable_engine", False)):
            old = getattr(a, name)
            setattr(a, name, wrong)
            self.assertFalse(EngineRun(a).status()["hybrid60_enabled"])
            setattr(a, name, old)
        with patch("control.capture_source_info") as src:
            for x in ("hardware","software"):
                self.assertEqual(e.start(x,"test",tuned=True)[0],409)
            self.assertEqual(e.start("hybrid","test",direct=True,tuned=True)[0],409)
            self.assertEqual(e.start("hybrid","test",shared=True,tuned=True)[0],409)
            src.assert_not_called()
            src.return_value = dict(switching=False, stream_mode="mjpeg", configured={},
                input=dict(width=1920,height=1080,format="MJPEG",state="locked",fps=30))
            self.assertEqual(e.start("hybrid","test",tuned=True)[0],409)
            self.assertIsNone(e.session)

    def test_hardware_profile_requires_its_own_switch_and_real_30hz_input(self):
        from control import validate_profile
        from mjpeg_source import SourceError
        a = engine().args
        self.assertFalse(EngineRun(a).status()["hardware30_enabled"])
        a.hardware_30 = True
        e = EngineRun(a)
        self.assertTrue(e.status()["hardware30_enabled"])
        self.assertFalse(e.status()["hybrid60_enabled"])
        self.assertEqual(e.start("hardware", "test", direct=True, tuned=True)[0], 409)
        self.assertEqual(e.start("hybrid", "test", tuned=True)[0], 409)
        signal = dict(width=1920, height=1080, format="MJPEG", state="locked", fps=30)
        info = dict(input=signal, switching=False, stream_mode="mjpeg", configured={})
        for frame_rate in (30, 30000/1001, 29.97):
            signal["fps"] = frame_rate
            self.assertEqual(validate_profile(info, "hardware")["fps"], 30)
        for frame_rate in (29, 30.1, 50, 59.94, 60):
            signal["fps"] = frame_rate
            with self.assertRaises(SourceError):
                validate_profile(info, "hardware")
        with patch("control.capture_source_info", return_value=info):
            self.assertEqual(e.start("hardware","test",tuned=True)[0],409)
            self.assertIsNone(e.session)

    def test_managed_direct_profile(self):
        import control, hardware
        args = engine().args
        args.hardware_30 = args.direct_uvc = True
        e = EngineRun(args)
        self.assertEqual(e.start("hardware", "test", True, tuned=True, assist=True)[0], 409)
        args.assist_30 = True
        signal = dict(width=1920, height=1080, format="MJPEG", state="locked", fps=30)
        info = dict(input=signal, switching=False, stream_mode="mjpeg", configured=signal)
        for enabled, name in ((False, "uvc30"), (True, "uvc_assist30")):
            e = EngineRun(args)
            with patch("control.capture_source_info", return_value=info), patch("control.threading.Thread.start"):
                self.assertEqual(e.start("hardware", "test", True, True, True, enabled)[0], 409)
                self.assertEqual(e.start("hardware", "test", True, False, True, enabled)[0], 202)
                self.assertTrue(e.direct and e.tuned)
                self.assertEqual(e.assist, enabled)
            code, order = control.REQUESTS[name]
            self.assertEqual(order, (3, 0, 1, 2) if enabled else (3, 0, 1))
            self.assertEqual(len(hardware.NODES[code]), len(order) - 1)

    def test_profile_boundary_and_chroma(self):
        from control import validate_profile
        from mjpeg_source import SourceError, checked_frames
        signal = dict(width=1920,height=1080,format="MJPEG",state="locked",fps=60)
        info = dict(input=signal,switching=False, stream_mode="mjpeg",configured={})
        for rate in (59.94, 60, 60000/1001):
            signal["fps"] = rate
            self.assertEqual(validate_profile(info, "hybrid")["fps"],60)
        for wrong in (dict(width=1280),dict(height=720),dict(format="YUYV"),dict(fps=30),
                      dict(fps=59),dict(fps=61),dict(state="no_signal")):
            with self.assertRaises(SourceError):
                validate_profile(dict(info,input=dict(signal,**wrong)), "hybrid")
        jpeg=(Path(__file__).parent / "engine/tests/fixtures/synthetic-422.jpg").read_bytes()
        index=jpeg.index(b"\xff\xc0")
        p=dict(width=640,height=360)
        self.assertEqual(list(checked_frames([jpeg],p,require_422=True)),[jpeg])
        bad=jpeg[:index+11]+b"\x22"+jpeg[index+12:]
        self.assertEqual(list(checked_frames([bad],p)),[bad])
        with self.assertRaises(SourceError):
            list(checked_frames([jpeg,bad],p,require_422=True))

    def test_low_memory_and_hash_failure_precede_driver_switch(self):
        import hardware
        from unittest.mock import Mock
        peer=Mock()
        with patch("hardware.preflight"),patch("hardware.check_profile") as verify, \
                patch("hardware.command") as command,patch("hardware.memory_ready",return_value=False):
            hardware.lease(peer,b"T")
            peer.sendall.assert_called_once_with(b"C")
            command.assert_not_called()
            verify.side_effect=RuntimeError("profile mismatch")
            with self.assertRaises(RuntimeError):
                hardware.lease(peer,b"T")
            command.assert_not_called()
