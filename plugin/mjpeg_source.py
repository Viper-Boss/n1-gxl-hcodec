"""Read the stock authenticated OneKVM MJPEG stream over N1 loopback."""

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from http.client import HTTPConnection, HTTPException, HTTPResponse
import json
import math
import re
import struct
from time import monotonic_ns
import threading
from urllib.parse import urlencode

import devices


MAX_JPEG = 1024 * 1024 - (1024 + 7 + 512)
READ_SIZE = 128 * 1024
SESSION = re.compile(r"[a-zA-Z0-9_-]{1,128}")


DAMAGED_LIMIT = 30


class SourceError(Exception):
    """`code` is a stable fault name for status and for the recovery policy."""

    def __init__(self, message="", code="source_stream"):
        super().__init__(message)
        self.code = code


class SourceAuthError(SourceError):
    def __init__(self, message=""):
        super().__init__(message, "login")


def capture_source_info(port, session, *, direct=False):
    """Whitelist metadata only. Never proxy arbitrary URLs, headers or media."""
    if not SESSION.fullmatch(session):
        raise SourceAuthError("请先登录 OneKVM。")

    def get(path):
        client = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            client.request("GET", path, headers={"Cookie": "one_kvm_session=" + session,
                                                 "Accept": "application/json"})
            response = client.getresponse()
            if response.status in (401, 403):
                raise SourceAuthError("请先在同一个主机名下登录 OneKVM。")
            if response.status != 200:
                raise SourceError("OneKVM 暂未提供采集参数。")
            raw = response.read(16385)
            if len(raw) > 16384:
                raise ValueError
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (OSError, HTTPException, ValueError, RecursionError):
            raise SourceError("读取 OneKVM 采集参数失败。") from None
        finally:
            client.close()

    def values(obj):
        result = {}
        for name in ("width", "height"):
            n = obj.get(name)
            result[name] = n if type(n) is int and 0 < n <= 16384 else None
        fps = obj.get("fps")
        result["fps"] = fps if type(fps) in (float, int) and 0 < fps <= 1000 else None
        fmt = obj.get("format")
        result["format"] = fmt if fmt in ("MJPEG", "MJPG", "JPEG", "YUYV", "NV12", "UYVY") else None
        return result

    config = get("/api/config/video")
    stream = get("/api/stream/mode")
    mode = stream.get("mode")
    device = config.get("device")
    if direct:
        try:
            node = devices.camera().path
        except devices.DeviceError as exc:
            raise SourceError("未识别到唯一的受支持采集卡，请检查 USB 连接。", exc.code) from None
        if device != node:
            raise SourceError("OneKVM 所选设备与识别到的采集卡不一致。", "device_mismatch")
    signal = {}
    if not direct and isinstance(device, str) and re.fullmatch(r"/dev/video[0-9]{1,5}", device):
        try:
            signal = get("/api/video/input-status?" + urlencode({"device": device}))
        except SourceAuthError:
            raise
        except SourceError:
            pass  # Some capture backends cannot report hardware parameters.
    state = signal.get("state")
    return {"configured": values(config), "input": dict(values(signal),
            state=state if state in ("locked", "no_signal") else "unavailable"),
            "stream_mode": mode if mode in ("mjpeg", "h264", "h265", "vp8", "vp9", "av1") else None,
            "switching": stream.get("switching") is not False}


def operating_point(info, mode):
    if info["switching"] or info["stream_mode"] != "mjpeg":
        raise SourceError("请等 OneKVM 切换到纯 MJPEG 后再启动独立转码。", "stream_mode")
    signal = info["input"]
    if signal["state"] == "no_signal":
        raise SourceError("采集卡没有输入信号。", "no_signal")
    source = signal if signal["state"] == "locked" else info["configured"]
    if source["format"] not in ("MJPEG", "MJPG"):
        raise SourceError("需要采集卡输出 MJPEG。")
    w, h = source["width"], source["height"]
    fps = source["fps"] or info["configured"]["fps"]
    if not (w and h and fps and 256 <= w <= 1920 and 144 <= h <= 1080
            and w % 2 == h % 2 == 0 and 1 <= fps <= 60):
        raise SourceError("采集尺寸或帧率未知，或超出引擎范围。")
    return {"width": w, "height": h, "fps": min(30 if mode == "hardware" else 60, math.ceil(fps)),
            "source_fps": fps}


def ended(data):
    """True unless the tail proves that the JPEG was cut short."""
    tail = bytes(data[-4096:]).rstrip(b"\0")
    return not tail or tail.endswith(b"\xff\xd9")


def checked_frames(frames, point, *, require_422=False, damaged=None):
    """Reject a size change before a JPEG reaches the fixed-size DMA pool.

    A frame cut short by USB errors is skipped, never sent to the decoder. Some
    cards omit the end marker on every frame, so this only starts once the
    source has shown that it writes one.
    """
    complete = missing = 0
    for data in frames:
        if ended(data):
            complete, missing = complete + 1, 0
        elif complete >= 30:
            missing += 1
            if damaged is not None:
                damaged()
            if missing >= DAMAGED_LIMIT:
                raise SourceError("采集卡持续输出不完整的 JPEG，请检查 USB 连接和供电。", "source_damaged")
            continue
        if data[:2] != b"\xff\xd8":
            raise SourceError("JPEG 起始标记无效。")
        i, valid = 2, False
        while i + 4 <= len(data) and i < 65536 and data[i] == 255:
            if data[i+1] == 255:
                i += 1
                continue
            marker, size = struct.unpack_from(">BH", data, i + 1)
            if size < 2 or i + size + 2 > len(data) or marker == 0xda:
                break
            if marker == 0xc0 and size == 17:
                bits, h, w, components = struct.unpack_from(">BHHB", data, i + 4)
                if (bits, w, h, components) != (8, point["width"], point["height"], 3):
                    raise SourceError("JPEG 尺寸或格式发生变化，请重新启动转码。", "source_changed")
                if data[i+11:i+18:3] not in (b"\x21\x11\x11", b"\x22\x11\x11"):
                    break
                if require_422 and data[i+11:i+18:3] != b"\x21\x11\x11":
                    raise SourceError("增强档需要 MJPEG 4:2:2，已安全停止。", "unsupported_input")
                valid = True
                break
            i += 2 + size
        if not valid:
            raise SourceError("仅支持已验证的基线 JPEG 4:2:2 或 4:2:0。", "unsupported_input")
        yield data
        del data


class Multipart:
    def __init__(self, reader, boundary):
        self.reader = reader
        self.buffer = bytearray()
        self.marker = b"--" + boundary

    def _read_more(self):
        data = self.reader.read1(READ_SIZE)
        if not data:
            raise SourceError("MJPEG stream closed")
        self.buffer.extend(data)

    def _jpeg_part(self):
        # Stock OneKVM normally writes one HTTP chunk per JPEG. On CPython,
        # the remaining chunk size after read1 is a useful allocation hint.
        # Never read into the following chunk, trust the hint as a multipart
        # delimiter, or allocate an unbounded amount from an HTTP header.
        if not self.buffer and isinstance(self.reader, HTTPResponse) and self.reader.chunked:
            head = self.reader.read1(2)
            if not head:
                raise SourceError("MJPEG stream closed")
            left = getattr(self.reader, "chunk_left", None)
            if head == b"\xff\xd8" and type(left) is int and 16384 <= left <= MAX_JPEG - 2:
                # Reserve space for the next multipart marker and header.
                size = left + 2
                self.buffer = bytearray(size + 64)
                self.buffer[:2] = head
                with memoryview(self.buffer)[2:size] as tail:
                    if self.reader.readinto(tail) != left:
                        raise SourceError("incomplete MJPEG chunk")
                del self.buffer[size:]
            else:
                self.buffer.extend(head)
        return self._until(b"\r\n" + self.marker, MAX_JPEG)

    def _take(self, length):
        while len(self.buffer) < length:
            self._read_more()
        data = bytes(memoryview(self.buffer)[:length])
        del self.buffer[:length]
        return data

    def _until(self, delimiter, max_size):
        offset = 0
        while True:
            end = self.buffer.find(delimiter, offset)
            if end != -1:
                if end > max_size:
                    break
                if end >= 16384:
                    # Transfer the JPEG buffer to the caller. Only copy the
                    # small remainder (typically the next multipart header).
                    part = self.buffer
                    self.buffer = part[end + len(delimiter):]
                    del part[end:]
                    return part
                part = bytes(memoryview(self.buffer)[:end])
                del self.buffer[:end + len(delimiter)]
                return part
            if len(self.buffer) > max_size + len(delimiter):
                break
            offset = max(0, len(self.buffer) - len(delimiter) + 1)
            self._read_more()
        raise SourceError("MJPEG part exceeded its size limit")

    def frames(self):
        self._until(self.marker, 1024)
        while True:
            suffix = self._take(2)
            if suffix == b"--":
                return
            if suffix != b"\r\n":
                raise SourceError("invalid MJPEG boundary line")
            fields = {}
            for line in self._until(b"\r\n\r\n", 8192).split(b"\r\n"):
                name, separator, value = line.partition(b":")
                name = name.lower()
                if not separator or name in fields:
                    raise SourceError("invalid MJPEG part header")
                fields[name] = value.strip()
            if fields.get(b"content-type", b"").lower() != b"image/jpeg":
                raise SourceError("unexpected MJPEG part type")
            if b"content-length" in fields:
                length = fields[b"content-length"]
                if not length.isdigit() or len(length) > 7 or int(length) > MAX_JPEG:
                    raise SourceError("MJPEG part exceeds the decoder input size")
                frame = self._take(int(length))
                if self._take(len(self.marker) + 2) != b"\r\n" + self.marker:
                    raise SourceError("MJPEG part length did not match its boundary")
            else:
                frame = self._jpeg_part()
            if len(frame) < 4 or not frame.startswith(b"\xff\xd8"):
                raise SourceError("invalid JPEG in MJPEG stream")
            yield frame
            del frame


@contextmanager
def one_kvm_source(port, session):
    if not SESSION.fullmatch(session):
        raise SourceAuthError("OneKVM login is required")
    upstream = HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        upstream.request("GET", "/api/stream/mjpeg", headers={
            "Cookie": f"one_kvm_session={session}",
            "Accept": "multipart/x-mixed-replace",
        })
        response = upstream.getresponse()
        if response.status in (401, 403):
            raise SourceAuthError("OneKVM login expired or access was denied")
        if response.status == 503:
            raise SourceError("the OneKVM MJPEG source is currently unavailable")
        if response.status != 200:
            raise SourceError(f"OneKVM MJPEG returned HTTP {response.status}")
        content = Message()
        content["content-type"] = response.getheader("content-type", "")
        boundary = content.get_boundary()
        if (content.get_content_type() != "multipart/x-mixed-replace"
                or not boundary or not re.fullmatch(r"[a-zA-Z0-9_-]{1,70}", boundary)):
            raise SourceError("OneKVM did not return an MJPEG stream")
        yield Multipart(response, boundary.encode("ascii")).frames()
    finally:
        upstream.close()


@contextmanager
def drain_startup(frames):
    """Keep loopback flowing while the device lease and engine start.

    The initial JPEG is only for validation. Hand the iterator back to the
    caller before entering the hot path. No queue or per-frame thread hops.
    """
    ready = threading.Event()

    def discard():
        count = 0
        while not ready.is_set():
            if next(frames, None) is None:
                raise SourceError("启动期间 MJPEG 输入已结束。")
            count += 1
        return count

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="mjpeg-start") as pool:
        consumed = pool.submit(discard)
        try:
            yield consumed
        finally:
            ready.set()


def feed_engine(frames, output, limit=None):
    period = 1_000_000_000 // limit if limit else 0
    last_pts = -1
    origin = None
    for frame in frames:
        now = monotonic_ns()
        if origin is None:
            origin = due = now
        if period:
            if now + period // 5 < due:
                del frame
                continue
            due = max(due + period, now + period * 4 // 5)
        pts_ms = max(last_pts + 1, (now - origin) // 1_000_000)
        output.write(struct.pack("<qI", pts_ms, len(frame)))
        output.write(frame)
        output.flush()
        del frame
        last_pts = pts_ms
