"""Independent HTTP control panel for the N1 codec engine."""

import argparse
from collections import deque
from contextlib import nullcontext
import select
from http.client import HTTPException
from itertools import chain
import os
import hmac
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, sleep, time

import devices
from mjpeg_source import (SESSION, SourceAuthError, SourceError, capture_source_info,
                          checked_frames, drain_startup, feed_engine, one_kvm_source, operating_point)
from monitor import (RunSummary, engine_rates, host_rates, host_sample, idr_guard, process_rates, process_sample,
                     transport_rates)


MODES = ("software", "hardware", "hybrid")
ROOT = Path(__file__).resolve().parent
MAX_SIGNAL = 65536
PROGRESS_TIMEOUT = 5
HEARTBEAT_TIMEOUT = 90
VERSION = "1.0.0"
# Waits before each automatic restart. A run this long starts a new series.
BACKOFF = (1, 3, 8, 15, 30)
STABLE_SECONDS = 60
CAMERA_SETTLE = 2
CONFIRM_DELAYS = (1, 3, 10, 30, 60, 120, 300)
# Faults that a restart cannot fix, or where the user must decide.
FINAL_FAULTS = {"login", "owner_gone", "stream_mode", "profile_mismatch", "unsupported_input",
                "device_mismatch", "camera_ambiguous", "restore_unconfirmed"}
ENGINE_FAULTS = {"vdec_wait", "vdec_rejected", "vdec_return", "decoder", "direct_input", "hcodec_wait",
                 "hcodec_rejected", "encoder", "scheduling", "input_pipe", "webrtc_socket", "device_open",
                 "panic", "unclassified"}
LEASE_PATH = "/run/n1-codec-hardware.sock"
REQUESTS = {"uvc30": (b"V", (3, 0, 1)), "uvc_assist30": (b"W", (3, 0, 1, 2)),
            "assist30": (b"A", (0, 1, 2)), "hardware30": (b"P", (0, 1)), "hybrid60": (b"T", (0, 1, 2)), "shared": (b"D", (3, 0, 1)), "uvc": (b"U", (3, 0, 1)), "hardware": (b"H", (0, 1)), "hybrid": (b"M", (0, 1, 2)), "software": (b"S", (1, 2))}
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def handshake():
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.settimeout(3)
            peer.connect(LEASE_PATH)
            peer.sendall(b"?")
            return peer.recv(1) == b"Y"
    except OSError:
        return False


def confirm_baseline():
    """Ask the broker to verify, and after a crash to restore, the stock driver.

    b"R" confirms it. b"L" means that another task holds the hardware lock.
    """
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.settimeout(20)
            peer.connect(LEASE_PATH)
            peer.sendall(b"X")
            return peer.recv(1)
    except OSError:
        return b""


class LeaseUnknown(SourceError):
    """The broker may have begun a transition and no baseline reply arrived."""

    def __init__(self, message=""):
        super().__init__(message, "restore_unconfirmed")


def validate_profile(info, mode):
    point = operating_point(info, mode)
    rate = 30 if mode == "hardware" else 60
    if (mode not in ("hardware", "hybrid")
            or (point["width"], point["height"], point["fps"]) != (1920, 1080, rate)
            or not rate * .9985 <= point["source_fps"] <= rate):
        choices = "29.97 或 30" if rate == 30 else "59.94 或 60"
        raise SourceError(f"增强档需要 1920×1080、{choices} fps 的 MJPEG 输入。可取消增强继续使用普通档。", "profile_mismatch")
    return point


def acquire(peer, mode, nodes):
    code, indexes = REQUESTS[mode]
    peer.settimeout(10)
    peer.connect(LEASE_PATH)
    peer.sendall(code)
    try:
        reply, handles, flags, _ = socket.recv_fds(peer, 1, len(indexes), socket.MSG_CMSG_CLOEXEC)
    except OSError as cause:
        raise LeaseUnknown("硬件服务未返回驱动状态。") from cause
    if reply != b"K" or flags & socket.MSG_CTRUNC or len(handles) != len(indexes):
        for fd in handles:
            os.close(fd)
        if reply == b"B":
            raise SourceError("采集卡忙或格式不符。请关闭其他预览，确认设备为 1080p30 MJPEG。", "camera_busy")
        if reply == b"C":
            raise SourceError("系统可用内存或 CMA 预留不足，未切换驱动。", "memory")
        if reply == b"F":
            raise SourceError("未能取得硬件，原驱动已就绪。请检查设备、温度和驱动版本。", "hardware")
        if reply == b"N":
            raise SourceError("未识别到唯一的受支持采集卡，原驱动已就绪。请检查 USB 连接。", "camera_missing")
        if reply == b"L":
            raise SourceError("硬件正由另一任务使用，请稍后重试。", "hardware_busy")
        raise LeaseUnknown("硬件申请失败，无法确认驱动状态。")
    for index, fd in zip(indexes, handles):
        nodes[index] = f"fd:{fd}"
    return handles


def signal_offer(path, offer):
    deadline = monotonic() + 2
    while not path.exists() and monotonic() < deadline:
        sleep(0.05)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(10)
        connection.connect(str(path))
        connection.sendall(json.dumps(offer).encode() + b"\n")
        with connection.makefile("rb") as response:
            line = response.readline(MAX_SIGNAL + 1)
        if len(line) > MAX_SIGNAL:
            raise ValueError("oversized WebRTC answer")
        return json.loads(line)


class EngineRun:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()
        self.sample = host_sample()
        self.sample_at = 0
        self.summary = None
        self.last_run = None
        self.lease = "idle"
        self.feed_ready = False
        self.host = {}
        self.process_sample = None
        self.usage = {}
        self.mode = None
        self.generation = 0
        self.session = None
        self.tuned = False
        capable = bool(args.enable_engine and getattr(args, "on_demand", False)
                       and args.workers == 2 and args.kbps == 3000)
        self.profiles = {
            "hardware": capable and bool(getattr(args, "hardware_30", False)),
            "hybrid": capable and bool(getattr(args, "hybrid_60", False)),
        }
        self.direct_enabled = bool(args.enable_engine and getattr(args, "on_demand", False)
                                   and getattr(args, "direct_uvc", False))
        seconds = getattr(args, "shared_trial_seconds", 0)
        if seconds and (not self.direct_enabled or type(seconds) is not int or not 5 <= seconds <= 90):
            raise ValueError("shared trial requires direct mode and 5..90 seconds")
        self.fixed_seconds = getattr(args, "fixed_import_seconds", 0)
        if self.fixed_seconds and (not self.direct_enabled or type(self.fixed_seconds) is not int
                                   or not 5 <= self.fixed_seconds <= 90):
            raise ValueError("fixed imports require direct mode and 5..90 seconds")
        self.imports = {}
        self.viewer_seconds = getattr(args, "viewer_trial_seconds", 0)
        if type(self.viewer_seconds) is not int or (self.viewer_seconds and (
                not self.direct_enabled or not 5 <= self.viewer_seconds <= 90)):
            raise ValueError("viewer trial requires direct mode and 5..90 seconds")
        self.viewer_stats = {}
        self.shared_seconds = seconds
        self.shared = False
        self.jpeg_input = {}
        self.direct = False
        self.last_encoded = 0
        self.encoded_count = 0
        self.process = None
        self.stop_requested = False
        self.direct_stopped = False
        self.metrics = {}
        self.transport = {}
        self.transport_path = None
        self.source_label = None
        self.active_capture = None
        self.owner_seen = 0
        self.arrival = {}
        self.startup_skipped = None
        self.state = "idle"
        self.error = None
        self.assist_enabled = self.profiles["hardware"] and bool(getattr(args, "assist_30", False))
        self.assist = False
        self.auto_recover = bool(getattr(args, "auto_recover", False))
        self.camera = devices.CameraWatch()
        self.camera_at = 0
        self.faults = deque(maxlen=20)
        self.engine_fault = None
        self.damaged = 0
        self.run_began = 0
        self.recovery = None
        self.recoveries = 0
        self.guard_counters = None
        self.confirming = False
        self.drain_failed = False

    def _poll_camera(self, now):
        """Read sysfs at most once a second. Call with the lock held."""
        if now - self.camera_at >= 1:
            self.camera_at = now
            self.camera.poll(now)

    def status(self):
        with self.lock:
            now = monotonic()
            self._poll_camera(now)
            if now - self.sample_at >= 1:
                sample = host_sample()
                self.host = host_rates(self.sample, sample)
                self.sample = sample
                self.sample_at = now
                if self.summary is not None:
                    self.summary.host(self.host)
                current = process_sample(self.process.pid, now) if self.process else None
                self.usage = process_rates(self.process_sample, current)
                self.process_sample = current
                self.guard_counters = idr_guard() if self.assist and self.process else None
            recovery = self.recovery
            return {
                "version": VERSION, "lease": self.lease, "generation": self.generation,
                "hybrid60_enabled": self.profiles["hybrid"],
                "hardware30_enabled": self.profiles["hardware"],
                "hybrid60_active": self.tuned and self.mode == "hybrid",
                "hardware30_active": self.tuned and self.mode == "hardware",
                "summary": self.summary.snapshot() if self.summary else None,
                "last_run": self.last_run,
                "timing": self.summary.last if self.summary else {},
                "kbps": getattr(self.args, "kbps", None),
                "state": self.state, "mode": self.mode, "error": self.error,
                # Preserve the fault for diagnosis. Only a fully quiescent run can
                # be serviced, and only after the broker confirmed handback.
                "maintenance_ready": (self.state == "error" and self.session is None
                                      and self.process is None and self.summary is None
                                      and self.recovery is None and not self.confirming
                                      and not self.drain_failed and self.lease in ("idle", "restored")),
                "enabled": self.args.enable_engine, "host": self.host, "process": self.usage,
                "engine": {**self.metrics, **self.arrival},
                "transport": self.transport, "source_label": self.source_label,
                "capture": {"width": self.args.width, "height": self.args.height, "fps": self.args.fps},
                "active_capture": self.active_capture,
                "direct_enabled": self.direct_enabled, "direct_active": self.direct,
                "shared_trial_seconds": self.shared_seconds, "shared_active": self.shared,
                "fixed_import_seconds": self.fixed_seconds, "hcodec_imports": self.imports,
                "jpeg_input": self.jpeg_input,
                "viewer_trial_seconds": self.viewer_seconds, "viewer_stats": self.viewer_stats,
                "startup_skipped": self.startup_skipped,
                "cpu_workers": self.args.workers,
                "assist30_enabled": self.assist_enabled, "assist30_active": self.assist,
                "idr_guard": self.guard_counters, "damaged_frames": self.damaged,
                "camera": self.camera.status(now),
                "frame_age_ms": round(1000 * (now - self.last_encoded)) if self.last_encoded else None,
                "auto_recover": self.auto_recover, "recoveries": self.recoveries,
                "recovery": recovery and {
                    "attempt": recovery["attempt"], "limit": len(BACKOFF), "waiting": recovery["waiting"],
                    "fault": recovery["fault"],
                    "retry_in_s": max(0, round(recovery["due"] - now, 1)) if self.state == "recovering" else None},
                "faults": list(self.faults),
            }

    def source_info(self, session):
        with self.lock:
            direct = self.direct
        return capture_source_info(self.args.one_kvm_port, session, direct=direct)

    def start(self, mode, session, direct=False, shared=False, tuned=False, assist=False):
        if assist and not (tuned and mode == "hardware" and self.assist_enabled):
            return 409, "CPU 辅助仅可与 1080p30 硬解增强一起使用，且需由管理员开放。"
        if tuned and (not self.profiles.get(mode) or shared or
                      direct and (self.fixed_seconds or self.viewer_seconds)):
            return 409, "增强档需要匹配的驱动，不能与限时直采试验共用。"
        if shared and (not direct or not self.shared_seconds):
            return 409, "共享缓冲试验需要启用限时测试与采集卡直连。"
        if direct and (not self.direct_enabled or mode != "hardware"):
            return 409, "直采仅在启用独立硬件服务的硬件解码档可用。"
        with self.lock:
            unconfirmed = self.lease == "unconfirmed"
            if not unconfirmed and self.session is not None:
                return 409, "已有转码任务。请先停止该任务，再切换模式。"
        if unconfirmed:
            self.confirm_later()
            return 503, "上次驱动恢复尚未确认，正在重新核查原驱动，请稍后重试。"
        if self.args.enable_engine:
            try:
                info = capture_source_info(self.args.one_kvm_port, session, direct=direct)
            except SourceAuthError as exc:
                return 401, str(exc)
            except SourceError as exc:
                return 503, str(exc)
            if info["switching"] or info["stream_mode"] != "mjpeg":
                return 409, "请先将 OneKVM 切换到纯 MJPEG。"
            if tuned:
                try:
                    validate_profile(info, mode)
                except SourceError as exc:
                    return 409, str(exc)
        with self.lock:
            if not self.args.enable_engine:
                return 503, "当前仅开放监控，独立转码尚未开启。"
            if self.lease == "unconfirmed":
                return 503, "上次驱动恢复尚未确认。请先核查硬件服务与原驱动。"
            if self.session is not None:
                return 409, "已有转码任务。请先停止该任务，再切换模式。"
            self.session = session
            self.owner_seen = monotonic()
            self.mode = mode
            self.stop_requested = False
            self.recovery = None
            self.recoveries = 0
            self._prepare(direct, shared, tuned, assist)
        threading.Thread(target=self._supervise, args=(session, mode, direct, shared, tuned, assist),
                         daemon=True).start()
        return 202, "正在连接采集源。"

    def _prepare(self, direct, shared, tuned, assist):
        """Fresh state for one engine process. Call with the lock held."""
        self.generation += 1
        self.summary = RunSummary()
        self.feed_ready = False
        self.lease = "pending" if getattr(self.args, "on_demand", False) else "external"
        self.tuned = tuned
        self.assist = assist
        self.direct = direct
        self.shared = shared
        self.imports = {}
        self.jpeg_input = {}
        self.viewer_stats = {}
        self.direct_stopped = False
        self.last_encoded = self.encoded_count = 0
        self.run_began = monotonic()
        self.startup_skipped = None
        self.state = "starting"
        self.error = None
        self.metrics = {}
        self.transport = {}
        self.engine_fault = None
        self.guard_counters = None
        self.damaged = 0

    def _supervise(self, session, mode, direct, shared, tuned, assist):
        """Run the engine, restarting it a limited number of times after a fault.

        Only a run that already produced H.264 is restarted, and only once its
        driver lease was handed back and confirmed. The user's stop, the login
        and the heartbeat of the control page apply while waiting as well.
        """
        while self._run(session, mode, direct, shared):
            if not self._wait_to_retry():
                return
            with self.lock:
                if self.stop_requested:
                    self._finish_recovery(None)
                    return
                self.recovery["waiting"] = None
                self.recoveries += 1
                self._prepare(direct, shared, tuned, assist)

    def _finish_recovery(self, error):
        """End a series between two runs. Call with the lock held."""
        self.session = None
        self.recovery = None
        self.error = error
        self.state = "error" if error else "idle"

    def _wait_to_retry(self):
        while True:
            sleep(.1)
            with self.lock:
                now = monotonic()
                self._poll_camera(now)
                if self.stop_requested:
                    self._finish_recovery(None)
                    return False
                if now - self.owner_seen > HEARTBEAT_TIMEOUT:
                    self._finish_recovery("控制页已离线或登录已过期，已取消自动恢复。")
                    return False
                if self.recovery["camera"]:
                    # Do not spend restarts on an unplugged card.
                    card = self.camera.card
                    if card is None or now - self.camera.changed_at < CAMERA_SETTLE:
                        self.recovery["waiting"] = "camera"
                        continue
                self.recovery["waiting"] = "backoff"
                if now >= self.recovery["due"]:
                    return True

    def _plan_recovery(self, code, ran_for, trial):
        """Decide on a restart after a fault. Call with the lock held."""
        if (not self.auto_recover or self.stop_requested or trial or code in FINAL_FAULTS
                or self.lease == "unconfirmed" or not (ran_for or self.recovery)):
            self.recovery = None
            return False
        previous = 0 if not self.recovery or ran_for >= STABLE_SECONDS else self.recovery["attempt"]
        if previous >= len(BACKOFF):
            self.recovery = None
            return False
        now = monotonic()
        self.recovery = {"attempt": previous + 1, "due": now + BACKOFF[previous], "fault": code,
                         "waiting": "backoff", "camera": code == "camera_missing"}
        return True

    def confirm_later(self):
        """Re-check an unconfirmed driver in the background, a few times."""
        with self.lock:
            if self.confirming or not getattr(self.args, "on_demand", False):
                return
            self.confirming = True
        threading.Thread(target=self._confirm, daemon=True).start()

    def _confirm(self):
        try:
            for delay in CONFIRM_DELAYS:
                if confirm_baseline() == b"R":
                    with self.lock:
                        if self.lease == "unconfirmed":
                            self.lease = "restored"
                            print("n1-codec: stock driver confirmed", file=sys.stderr, flush=True)
                    return
                sleep(delay)
        finally:
            with self.lock:
                self.confirming = False

    def _record_fault(self, code, message, exit_code, ran_for, action):
        """Keep and log what ended a run. Call with the lock held."""
        fault = {"at": int(time()), "code": code, "message": message, "exit_code": None, "signal": None,
                 "ran_s": round(ran_for, 1), "action": action, "detail": None}
        if exit_code is not None:
            if exit_code < 0:
                try:
                    fault["signal"] = signal.Signals(-exit_code).name
                except ValueError:
                    fault["signal"] = str(-exit_code)
            else:
                fault["exit_code"] = exit_code
        if self.engine_fault:
            fault["detail"] = self.engine_fault[1]
        self.faults.append(fault)
        # Codes and numbers only. No addresses, sessions or media.
        print("n1-codec: fault " + " ".join(f"{k}={fault[k]}" for k in
              ("code", "exit_code", "signal", "ran_s", "action")), file=sys.stderr, flush=True)

    def _skip_damaged(self):
        with self.lock:
            self.damaged += 1

    def _camera_lost(self, had_camera, now):
        """True once a card that was present at the start is gone. Lock held."""
        self._poll_camera(now)
        return had_camera and self.camera.code == "camera_missing"

    def seen(self, session):
        with self.lock:
            if self.session and hmac.compare_digest(self.session, session):
                self.owner_seen = monotonic()

    def _frames(self, frames):
        sampled = monotonic()
        total = count = 0
        for frame in frames:
            now = monotonic()
            total += len(frame)
            count += 1
            with self.lock:
                if self.stop_requested:
                    return
                if now - self.owner_seen > HEARTBEAT_TIMEOUT:
                    raise SourceError("控制页已离线或登录已过期，转码已停止。", "owner_gone")
                if now - sampled >= 1:
                    self.arrival = {"arrival_fps": count / (now - sampled),
                                    "arrival_mbps": total * 8e-6 / (now - sampled)}
                    total = count = 0
                    sampled = now
            yield frame
            del frame

    def stop(self, session):
        with self.lock:
            if self.session is None:
                return 200, "当前没有转码任务。"
            if not hmac.compare_digest(self.session, session):
                return 403, "请使用启动任务时的登录会话。"
            self.stop_requested = True
            if self.state == "recovering":
                return 202, "正在取消自动恢复。"
            self.state = "stopping"
            if not self.direct and not self.feed_ready and self.process and self.process.poll() is None:
                self.process.terminate()
            return 202, "正在停止独立转码。"

    def offer(self, session, description):
        with self.lock:
            if self.session is None or self.transport_path is None or self.stop_requested or self.state != "running":
                return 409, {"message": "请先开启独立转码。"}
            if not hmac.compare_digest(self.session, session):
                return 403, {"message": "请使用启动任务时的登录会话。"}
            path = self.transport_path
        try:
            reply = signal_offer(path, description)
        except (OSError, ValueError):
            return 503, {"message": "编码器尚未准备好播放。"}
        if "answer" not in reply:
            return 422, {"message": reply.get("error", "WebRTC 协商失败。")}
        return 200, reply

    def disconnect(self, session, playback_id):
        with self.lock:
            if not (self.transport_path and self.session and not self.stop_requested):
                return 409, {"disconnected": False}
            if not hmac.compare_digest(self.session, session):
                return 403, {"disconnected": False}
            path = self.transport_path
        try:
            reply = signal_offer(path, {"disconnect": playback_id})
        except (OSError, ValueError):
            return 503, {"disconnected": False}
        return 200, {"disconnected": isinstance(reply, dict) and reply.get("disconnected") is True}

    def _watch_feed(self, process, peer, done, faults, had_camera=False):
        # The producer can be blocked in a pipe write. The reader of encoder
        # progress therefore runs independently of both producer and browser.
        began = monotonic()
        while not done.wait(.20):
            if process.poll() is not None:
                return
            with self.lock:
                if self.process is not process:
                    return
                now = monotonic()
                code = "stalled"
                if self.stop_requested:
                    reason = ""
                elif now - self.owner_seen > HEARTBEAT_TIMEOUT:
                    code, reason = "owner_gone", "控制页已离线或登录已过期，转码已停止。"
                elif self._camera_lost(had_camera, now):
                    code, reason = "camera_missing", "采集卡已断开，转码已停止。"
                elif now - (self.last_encoded or began) > PROGRESS_TIMEOUT:
                    reason = ("H.264 输出已停滞，已停止转码。" if self.last_encoded
                              else "等待 H.264 首帧超时，已停止转码。")
                else:
                    reason = None
            if reason is None and peer is not None:
                try:
                    if select.select([peer], [], [], 0)[0]:
                        code, reason = "broker_lost", "硬件服务连接已断开。"
                except (OSError, ValueError):
                    code, reason = "broker_lost", "无法确认硬件服务连接。"
            if reason is None:
                continue
            if done.is_set():
                return
            if reason:
                faults.append((code, reason))
            elif done.wait(.45) or process.poll() is not None:
                # A normal MJPEG stop closes stdin, drains remaining input and
                # reports final totals. Still kill a producer blocked in write().
                return
            with self.lock:
                if self.process is not process:
                    return
                self.state = "stopping"
            try:
                process.terminate()
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
            except ProcessLookupError:
                pass
            return

    def _watch_direct(self, process, peer, session, had_camera=False):
        # No stdin feed in this path. Supervise the lease and the session here.
        recheck = monotonic() + 15
        while process.poll() is None:
            now = monotonic()
            with self.lock:
                if self.stop_requested:
                    return
                if now - self.owner_seen > HEARTBEAT_TIMEOUT:
                    raise SourceError("控制页已离线，直采已停止。", "owner_gone")
                if self._camera_lost(had_camera, now):
                    raise SourceError("采集卡已断开，直采已停止。", "camera_missing")
                if now - self.last_encoded > PROGRESS_TIMEOUT:
                    raise SourceError("未收到新的 H.264 帧，直采已停止。", "stalled")
            if select.select([peer], [], [], 0.25)[0]:
                raise SourceError("硬件服务连接已断开。", "broker_lost")
            if now >= recheck:
                info = self.source_info(session)
                if info["switching"] or info["stream_mode"] != "mjpeg":
                    raise SourceError("OneKVM 串流模式发生变化，直采已停止。", "stream_mode")
                recheck = monotonic() + 15
        raise SourceError("直采已退出，请检查输入信号、帧率和硬件状态。", "engine_exit")

    def _expire_trial(self, child):
        # A late callback must never stop a subsequent run.
        with self.lock:
            if self.process is child and self.direct and (self.shared or self.fixed_seconds or self.viewer_seconds) and child.poll() is None:
                self.stop_requested = True
                self.state = "stopping"
                child.stdin.close()

    def _direct_trial(self, direct, shared):
        if not direct:
            return [], 0
        timeout = min((n for n in (self.shared_seconds if shared else 0,
                                   self.fixed_seconds, self.viewer_seconds) if n), default=0)
        flags = []
        if shared:
            flags.append("--uvc-shared")
        if self.fixed_seconds:
            flags.append("--fixed-imports")
        if self.viewer_seconds:
            flags.extend(["--uvc-viewer-gate", "--capture-limit=3000"])
        elif timeout:
            flags.append("--capture-limit=3600")
        return flags, timeout

    def _run(self, session, mode, direct=False, shared=False):
        """One engine process from source to released driver. True asks for a restart."""
        timer = None
        code = None
        own_exit = None
        with self.lock:
            self._poll_camera(monotonic())
            had_camera = self.camera.card is not None
            assist = self.assist
        fixed = bool(direct and self.fixed_seconds)
        trial_flags, timeout = self._direct_trial(direct, shared)
        args = self.args
        process = None
        readers = []
        error = None
        runtime = None
        peer = None
        handles = []
        acquired = False
        done = threading.Event()
        faults = []
        guard = None
        restore_error = False
        drain_error = False
        try:
            nodes = [args.decoder, args.encoder, args.heap]
            if not args.on_demand:
                check = subprocess.run([str(args.engine), "--probe", *nodes, mode],
                                       capture_output=True, timeout=4)
                if check.returncode:
                    raise SourceError("视频设备未通过格式检查。", "hardware")
            if direct:
                nodes.append(None)
            with (nullcontext(None) if direct else one_kvm_source(args.one_kvm_port, session)) as frames:
                if direct:
                    # The broker and engine verify the actual UVC format independently.
                    point = dict(width=1920, height=1080, fps=30, source_fps=30)
                else:
                    # Opening the first stream can change the UVC node's idle format.
                    first = next(frames, None)
                    if not first:
                        raise SourceError("没有收到 MJPEG 帧。", "source_stream")
                    info = capture_source_info(args.one_kvm_port, session)
                    point = validate_profile(info, mode) if self.tuned else operating_point(info, mode)
                    verified = checked_frames(chain([first], frames), point, require_422=self.tuned,
                                              damaged=self._skip_damaged)
                    next(verified)
                    del first
                runtime = TemporaryDirectory(prefix="n1rtc-")
                path = Path(runtime.name) / "s"
                with (nullcontext(None) if direct else drain_startup(verified)) as startup:
                    if args.on_demand:
                        with self.lock:
                            if self.stop_requested:
                                return
                        peer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                        request = "shared" if shared else "uvc" if direct else mode
                        if self.tuned and direct:
                            request = "uvc_assist30" if assist else "uvc30"
                        elif self.tuned:
                            request = "hybrid60" if mode == "hybrid" else "assist30" if assist else "hardware30"
                        handles = acquire(peer, request, nodes)
                        acquired = True
                        with self.lock:
                            self.lease = "active"
                    inputs = ([f"--uvc={nodes[3]}", "--uvc-stop-stdin"] if direct else
                              [f"--cpu-workers={args.workers}", f"--dma-heap={nodes[2]}"])
                    if direct and assist:
                        inputs.append(f"--dma-heap={nodes[2]}")
                    inputs.extend(trial_flags)
                    if self.tuned:
                        inputs.append("--hybrid-60" if mode == "hybrid" else "--hardware-30")
                    if assist:
                        inputs.append("--cpu-assist")
                    command = [str(args.engine), *nodes[:2], str(point["width"]),
                               str(point["height"]), str(point["fps"]), str(args.kbps), f"--mode={mode}",
                               *inputs,
                               "--jpeg-bt601-full-range", f"--webrtc-socket={path}"]
                    with self.lock:
                        if self.stop_requested:
                            return
                        process = self.process = subprocess.Popen(
                            command, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            pass_fds=tuple(handles)
                        )
                    if timeout:
                        timer = threading.Timer(timeout, self._expire_trial, (process,))
                        timer.daemon = True
                        timer.start()
                    for fd in handles:
                        os.close(fd)
                    handles.clear()
                    readers = [threading.Thread(
                        target=self._read_statistics, args=(process.stderr,), daemon=True
                    )]
                    for reader in readers:
                        reader.start()
                    deadline = monotonic() + 4
                    while not path.exists() or (direct and not self.last_encoded):
                        if self.stop_requested:
                            return
                        if process.poll() is not None or monotonic() > deadline:
                            raise SourceError("编码器启动失败，正在释放硬件。", "engine_start")
                        if startup is not None and startup.done():
                            startup.result()
                        sleep(.01)
                skipped = None if direct else 1 + startup.result()
                with self.lock:
                    if self.stop_requested:
                        return
                    if shared and (self.jpeg_input.get("jpeg_shared") is not True
                                   or self.jpeg_input.get("jpeg_copied") != 0):
                        raise SourceError("未确认 DMA-BUF 共享输入，已停止。")
                    if fixed and (self.imports.get("hcodec_indices") != 4
                                  or self.imports.get("changes") != 0 or not self.imports.get("binds")):
                        raise SourceError("未确认 HCODEC 固定导入索引，已停止。")
                    if direct and self.viewer_seconds and not self.viewer_stats:
                        raise SourceError("未确认无人观看降频功能，已停止。")
                    self.startup_skipped = skipped
                    self.transport_path = path
                    self.active_capture = point
                    self.feed_ready = True
                    if self.last_encoded:
                        self.state = "running"
                if direct:
                    self._watch_direct(process, peer, session, had_camera)
                    return
                guard = threading.Thread(target=self._watch_feed, args=(process, peer, done, faults, had_camera),
                                         daemon=True, name="n1-output-guard")
                guard.start()
                feed_engine(self._frames(verified), process.stdin,
                            point["fps"] if point["source_fps"] > point["fps"] else None)
                process.stdin.close()
                process.wait(timeout=5)
                code, error = "input_ended", "MJPEG 输入已结束，独立转码已停止。"
        except LeaseUnknown as exc:
            code, error = exc.code, str(exc)
            restore_error = True
        except SourceError as exc:
            code, error = exc.code, str(exc)
        except (OSError, HTTPException, subprocess.TimeoutExpired):
            code, error = "source_stream", "独立转码连接已关闭。请检查采集源、硬件节点和进程权限。"
            if process is not None and not direct:
                # A broken pipe is usually the engine on its way out. Its own
                # exit status and fault line say more than the pipe does.
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        except Exception:
            # No HTTP data, command lines or session identifiers in responses.
            code, error = "internal", "转码运行异常，已进入资源回收流程。"
        finally:
            if process is not None and not done.is_set() and not faults:
                own_exit = process.poll()
            done.set()
            if guard:
                guard.join(timeout=2)
            if faults:
                code, error = faults[0]
                own_exit = None
            with self.lock:
                self.state = "stopping"
                if acquired:
                    self.lease = "restoring"
            if timer:
                timer.cancel()
            if process:
                if direct and process.poll() is None:
                    # One private pipe per child. Closing the writer requests a frame-boundary stop.
                    try:
                        process.stdin.close()
                        process.wait(timeout=2.5)
                    except (OSError, subprocess.TimeoutExpired):
                        drain_error = True
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                for reader in readers:
                    reader.join()
                if direct and (process.returncode != 0 or not self.direct_stopped):
                    drain_error = True
                for pipe in (process.stdin, process.stderr):
                    try:
                        if pipe is not None:
                            pipe.close()
                    except OSError:
                        pass
            for fd in handles:
                os.close(fd)
            if peer:
                try:
                    if acquired:
                        peer.settimeout(18)
                        peer.shutdown(socket.SHUT_WR)
                        restore_error = peer.recv(1) != b"R"
                except OSError:
                    restore_error = True
                finally:
                    peer.close()
            if runtime:
                runtime.cleanup()
            with self.lock:
                if acquired or restore_error:
                    self.lease = "unconfirmed" if restore_error else "restored"
                elif self.lease == "pending":
                    self.lease = "idle"
                ran_for = max(0, self.last_encoded - self.run_began) if self.last_encoded else 0
                self.camera_at = 0
                if ((self._camera_lost(had_camera, monotonic()) or had_camera and self.camera.lost_since(self.run_began))
                        and code not in (None, "owner_gone", "restore_unconfirmed")):
                    code, error = "camera_missing", "采集卡已断开，转码已停止。"
                elif own_exit is not None and code not in (None, "input_ended") or own_exit:
                    # The process ended by itself. Its report is the cause.
                    if self.engine_fault:
                        code = self.engine_fault[0]
                    else:
                        code = "engine_signal" if own_exit < 0 else "engine_exit"
                    error = f"编码引擎异常退出（{code}），已停止转码。"
                retry = self._plan_recovery(code, ran_for, bool(timeout)) if code else False
                if code and not self.stop_requested:
                    self._record_fault(code, error, own_exit, ran_for, "restart" if retry else "stop")
                if self.summary is not None:
                    self.last_run = dict(self.summary.snapshot(), mode=mode, direct=direct, tuned=self.tuned,
                                         assist=assist, damaged=self.damaged, idr_guard=self.guard_counters,
                                         fault=code if not self.stop_requested else None,
                                         capture=self.active_capture, lease=self.lease)
                self.summary = None
                self.feed_ready = False
                self.process = None
                self.usage = {}
                self.process_sample = None
                if not retry:
                    # A waiting restart still shows what it will restart.
                    self.direct = self.shared = self.tuned = self.assist = False
                self.guard_counters = None
                self.imports = {}
                self.jpeg_input = {}
                self.viewer_stats = {}
                self.active_capture = None
                self.startup_skipped = None
                self.transport_path = None
                if not retry:
                    self.session = None
                self.metrics = {}
                self.arrival = {}
                self.transport = {}
                self.error = None if self.stop_requested else error
                self.drain_failed = drain_error
                if drain_error:
                    self.error = ((self.error or "") + "未确认直采引擎正常回收缓冲，请检查日志。")
                if restore_error:
                    self.error = (self.error or "") + "未确认驱动恢复。请检查 N1 硬件服务日志。"
                self.state = "recovering" if retry else "error" if self.error else "idle"
            if restore_error:
                self.confirm_later()
        return retry

    def _read_statistics(self, stderr):
        last_engine_sample = None
        last_transport_sample = None
        for line in stderr:
            try:
                current = json.loads(line)
                if not isinstance(current, dict):
                    continue
                if current == {"first_h264": True} and current["first_h264"] is True:
                    with self.lock:
                        if not self.direct and not self.last_encoded and self.state == "starting":
                            self.last_encoded = monotonic()
                            if self.feed_ready and not self.stop_requested:
                                self.state = "running"
                elif "engine_fault" in current:
                    name, text = current["engine_fault"], current.get("message")
                    if name in ENGINE_FAULTS and isinstance(text, str):
                        # Socket errors can name a network address.
                        text = None if name == "webrtc_socket" else text[:160]
                        with self.lock:
                            self.engine_fault = self.engine_fault or (name, text)
                elif "hcodec_window" in current:
                    with self.lock:
                        if self.summary is not None:
                            self.summary.window(current)
                elif current == {"uvc_stopped": True} and current["uvc_stopped"] is True:
                    with self.lock:
                        self.direct_stopped = True
                elif isinstance(current, dict) and type(current.get("viewer_connected")) is bool:
                    keys = ("idle_omitted", "idle_bytes")
                    if all(type(current.get(k)) is int and current[k] >= 0 for k in keys):
                        with self.lock:
                            if self.direct and self.viewer_seconds:
                                self.viewer_stats = {k: current[k] for k in (*keys, "viewer_connected")}
                elif isinstance(current, dict) and "hcodec_indices" in current:
                    keys = ("hcodec_indices", "binds", "changes", "reuses", "qbuf_ns")
                    if (all(type(current.get(k)) is int and current[k] >= 0 for k in keys)
                            and current["hcodec_indices"] in (1, 4, 5)
                            and current["binds"] <= current["hcodec_indices"]):
                        with self.lock:
                            if self.direct:
                                self.imports = {k: current[k] for k in keys}
                elif isinstance(current, dict) and type(current.get("jpeg_shared")) is bool:
                    keys = ("jpeg_copied", "jpeg_submitted", "jpeg_returns", "jpeg_gaps")
                    if all(type(current.get(k)) is int and current[k] >= 0 for k in keys):
                        with self.lock:
                            if self.direct:
                                self.jpeg_input = {k: current[k] for k in (*keys, "jpeg_shared")}
                elif "rtp_sample_ms" in current:
                    rates = transport_rates(last_transport_sample, current) if last_transport_sample else {}
                    last_transport_sample = current
                    with self.lock:
                        self.transport = rates
                        if self.summary is not None:
                            self.summary.rtp_drops = rates.get("rtp_queue_drops", self.summary.rtp_drops)
                            self.summary.rtp_timeouts = rates.get("rtp_timeouts", self.summary.rtp_timeouts)
                elif "sample_ms" in current:
                    if (type(current["sample_ms"]) is not int or current["sample_ms"] < 0
                            or type(current.get("h264_frames")) is not int or current["h264_frames"] < 0):
                        continue
                    rates = engine_rates(last_engine_sample, current) if last_engine_sample else {}
                    last_engine_sample = current
                    with self.lock:
                        if current.get("h264_frames", 0) > self.encoded_count:
                            self.last_encoded = monotonic()
                            self.encoded_count = current["h264_frames"]
                            if self.feed_ready and not self.stop_requested and self.state == "starting":
                                self.state = "running"
                        if self.summary is not None:
                            self.summary.observe(current, rates)
                            sample = host_sample()
                            if sample is not None:
                                self.summary.host(host_rates(None, sample))
                        self.metrics = rates
            except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
                continue


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Do not write request paths or browser identifiers to logs.
        pass

    def _reply(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, data):
        self._reply(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _session(self):
        try:
            session = SimpleCookie(self.headers.get("Cookie", ""))["one_kvm_session"].value
            if SESSION.fullmatch(session):
                return session
        except (CookieError, KeyError, ValueError):
            pass
        return None

    def do_GET(self):
        if self.path == "/api/status":
            self._json(200, self.server.engine.status())
        elif self.path == "/api/source":
            session = self._session()
            if not session:
                return self._json(401, {"message": "请先在同一个主机名下登录 OneKVM。"})
            try:
                info = self.server.engine.source_info(session)
            except SourceAuthError as exc:
                return self._json(401, {"message": str(exc)})
            except SourceError as exc:
                return self._json(503, {"message": str(exc)})
            self.server.engine.seen(session)
            self._json(200, info)
        elif self.path in self.server.assets:
            data, content_type = self.server.assets[self.path]
            self._reply(200, data, content_type)
        else:
            self._json(404, {"message": "页面不存在。"})

    def do_POST(self):
        if self.path not in ("/api/start", "/api/stop", "/api/offer", "/api/disconnect"):
            return self._json(404, {"message": "操作不存在。"})
        if self.headers.get("Origin") != self.server.origin:
            return self._json(403, {"message": "请从独立控制页提交操作。"})
        session = self._session()
        if not session:
            return self._json(401, {"message": "请先在同一个主机名下登录 OneKVM。"})
        if self.path == "/api/disconnect":
            try:
                key = self._read_json(80)["playback_id"]
                if not isinstance(key, str) or len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
                    raise ValueError
            except (ValueError, TypeError, KeyError, OSError):
                return self._json(400, {"disconnected": False})
            status, response = self.server.engine.disconnect(session, key)
            return self._json(status, response)
        if self.path == "/api/offer":
            try:
                self.server.engine.source_info(session)
            except SourceAuthError as exc:
                return self._json(401, {"message": str(exc)})
            except SourceError as exc:
                return self._json(503, {"message": str(exc)})
            try:
                offer = self._read_json(MAX_SIGNAL - 1)
                if offer["type"] != "offer" or not isinstance(offer["sdp"], str):
                    raise ValueError
            except (ValueError, KeyError, TypeError, OSError):
                return self._json(400, {"message": "浏览器发送了无效的 WebRTC 请求。"})
            status, response = self.server.engine.offer(session, offer)
            return self._json(status, response)
        if self.path == "/api/stop":
            # Consume the small JSON body before closing the HTTP/1.0 connection.
            # Unread request bytes can reset the socket before the client reads the reply.
            try:
                if self.headers.get("Content-Length", "0") != "0" and self._read_json(64) != {}:
                    raise ValueError
            except (ValueError, TypeError, OSError):
                return self._json(400, {"message": "停止请求格式错误。"})
            status, message = self.server.engine.stop(session)
        else:
            try:
                request = self._read_json(128)
                if not isinstance(request, dict) or set(request) - {"mode", "direct", "shared", "hybrid60", "hardware30", "assist30"}:
                    raise ValueError
                mode = request["mode"]
                hybrid = request.get("hybrid60", False)
                hardware = request.get("hardware30", False)
                assist = request.get("assist30", False)
                if (type(hybrid) is not bool or type(hardware) is not bool or type(assist) is not bool
                        or (assist and not hardware) or (hybrid and mode != "hybrid") or (hardware and mode != "hardware")):
                    raise ValueError
                tuned = hybrid or hardware
                direct = request.get("direct", False)
                shared = request.get("shared", False)
                if mode not in MODES or type(direct) is not bool or type(shared) is not bool:
                    raise ValueError
            except (ValueError, KeyError, TypeError, OSError):
                return self._json(400, {"message": "请选择有效的解码模式。"})
            if assist:
                status, message = self.server.engine.start(mode, session, direct, shared, tuned=True, assist=True)
            elif tuned:
                status, message = self.server.engine.start(mode, session, direct, shared, tuned=True)
            else:
                status, message = self.server.engine.start(mode, session, direct, shared)
        self._json(status, {"message": message})

    def _read_json(self, max_length):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= max_length or self.headers.get_content_type() != "application/json":
            raise ValueError
        self.connection.settimeout(3)
        return json.loads(self.rfile.read(length))


class ControlServer(ThreadingHTTPServer):
    def __init__(self, address, handler, allowed_clients=None):
        self.slots = threading.BoundedSemaphore(12)
        self.allowed_clients = allowed_clients
        super().__init__(address, handler)

    def verify_request(self, request, address):
        return self.allowed_clients is None or ipaddress.ip_address(address[0]) in self.allowed_clients

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(8)
        return connection, address

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bind", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=3390)
    cli.add_argument("--allow-cidr", type=ipaddress.ip_network, help="Optional subnet allowed to open the control page")
    cli.add_argument("--origin", help="Exact public origin for browser controls")
    cli.add_argument("--one-kvm-port", type=int, default=3389)
    cli.add_argument("--enable-engine", action="store_true")
    cli.add_argument("--on-demand", action="store_true")
    cli.add_argument("--hardware-30", action="store_true",
                     help="Offer a manual 1080p30 profile with separately verified hardware")
    cli.add_argument("--hybrid-60", action="store_true",
                     help="Offer a manual 1080p60 profile with separately verified hardware")
    cli.add_argument("--assist-30", action="store_true",
                     help="Offer CPU assistance in the 1080p30 profile. A candidate, off by default")
    cli.add_argument("--no-auto-recover", dest="auto_recover", action="store_false",
                     help="Stay stopped after a fault instead of restarting a few times")
    cli.add_argument("--viewer-trial-seconds", type=int, default=0,
                     help="Sample idle direct sessions at about 5 fps for 5..90 seconds (off by default)")
    cli.add_argument("--fixed-import-seconds", type=int, default=0,
                     help="Use four HCODEC DMA-BUF indices on manual direct runs, 5..90 seconds")
    cli.add_argument("--shared-trial-seconds", type=int, default=0,
                     help="Expose a manual DMA-BUF direct trial for 5..90 seconds (default off)")
    cli.add_argument("--direct-uvc", action="store_true", help="Offer exclusive 1080p30 hardware capture")
    cli.add_argument("--engine", type=Path, default=ROOT / "n1-codec-engine-arm64")
    cli.add_argument("--decoder", default="/dev/video0")
    cli.add_argument("--encoder", default="/dev/video3")
    cli.add_argument("--heap", default="/dev/dma_heap/linux,cma")
    cli.add_argument("--width", type=int, default=1920)
    cli.add_argument("--height", type=int, default=1080)
    cli.add_argument("--fps", type=int, default=60)
    cli.add_argument("--kbps", type=int, default=5000)
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = cli.parse_args()
    if (args.hybrid_60 or args.hardware_30) and not (args.enable_engine and args.on_demand and args.workers == 2
                               and args.kbps == 3000):
        cli.error("enhanced profiles require on-demand engine, --workers 2 and --kbps 3000")
    if args.assist_30 and not args.hardware_30:
        cli.error("--assist-30 requires --hardware-30")
    if args.direct_uvc and not (args.enable_engine and args.on_demand):
        cli.error("--direct-uvc requires --enable-engine --on-demand")
    if args.shared_trial_seconds and (not args.direct_uvc or not 5 <= args.shared_trial_seconds <= 90):
        cli.error("--shared-trial-seconds requires --direct-uvc and 5..90 seconds")
    if args.viewer_trial_seconds and (not args.direct_uvc or not 5 <= args.viewer_trial_seconds <= 90):
        cli.error("--viewer-trial-seconds requires --direct-uvc and 5..90 seconds")
    if args.fixed_import_seconds and (not args.direct_uvc or not 5 <= args.fixed_import_seconds <= 90):
        cli.error("--fixed-import-seconds requires --direct-uvc and 5..90 seconds")
    if args.on_demand and not handshake():
        raise SystemExit("Local codec broker unavailable")
    with ControlServer((args.bind, args.port), Handler, args.allow_cidr) as http:
        http.origin = args.origin or f"http://{args.bind}:{http.server_port}"
        http.engine = EngineRun(args)
        # An upgrade in progress holds the lock and has checked the driver.
        if args.on_demand and confirm_baseline() not in (b"R", b"L"):
            # A crash of this service and the broker can leave test modules.
            http.engine.lease = "unconfirmed"
            http.engine.confirm_later()
        http.assets = {route: ((ROOT / "web" / filename).read_bytes(), kind)
                       for route, (filename, kind) in STATIC.items()}
        http.serve_forever()


if __name__ == "__main__":
    main()
