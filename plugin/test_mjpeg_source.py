import io
from http.client import HTTPResponse, IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import threading
import struct
import unittest
from unittest.mock import patch

from mjpeg_source import (MAX_JPEG, Multipart, SourceError, SourceAuthError, feed_engine,
                          checked_frames, capture_source_info, operating_point, drain_startup)


class Fragmented(io.BytesIO):
    def read1(self, n=-1):
        return self.read(min(n, 3))


class MjpegSourceTests(unittest.TestCase):
    @staticmethod
    def chunked(parts, terminate=True):
        data = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
        data += b"".join(b"%x\r\n" % len(p) + p + b"\r\n" for p in parts)
        data += b"0\r\n\r\n" if terminate else b"50000\r\n\xff\xd8short"
        class Sock:
            def makefile(self, *args):
                return io.BytesIO(data)
        response = HTTPResponse(Sock())
        response.begin()
        return response

    def test_http_payload_readinto_follows_mime_across_http_boundaries(self):
        header = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        middle = b"\r\n" + header
        end = b"\r\n--frame--\r\n"
        a = b"\xff\xd8" + b"ax" * 135000 + b"\xff\xd9"
        b = b"\xff\xd8" + b"bx" * 92000 + b"\xff\xd9"
        for parts in ([header, a, middle, b, end],
                      [header, a[:53000], a[53000:]+middle[:6], middle[6:]+b[:1], b[1:], end],
                      [header, a+middle+b, end],
                      [header, a[:1], a[1:], middle+b+end],
                      [header+a+middle+b+end]):
            with self.chunked(parts) as response:
                with patch.object(response, "readinto", wraps=response.readinto) as spy:
                    frames = list(Multipart(response, b"frame").frames())
                    self.assertEqual(frames, [a,b])
                    if len(parts) == 5 and parts[1] is a and hasattr(response, "chunk_left"):
                        self.assertEqual(spy.call_count, 2)

    def test_http_declared_chunk_truncation_and_limits(self):
        header = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        end = b"\r\n--frame--\r\n"
        with self.chunked([header], terminate=False) as response:
            with self.assertRaises((SourceError, IncompleteRead)):
                next(Multipart(response, b"frame").frames())
        jpeg = b"\xff\xd8" + b"y"*(MAX_JPEG-4) + b"\xff\xd9"
        with self.chunked([header, jpeg, end]) as response:
            self.assertEqual(list(Multipart(response, b"frame").frames()), [jpeg])
        with self.chunked([header, jpeg+b"x", end]) as response:
            with self.assertRaises(SourceError):
                next(Multipart(response, b"frame").frames())

    def test_large_jpeg_handoff_preserves_next_part_across_short_reads(self):
        jpeg = b"\xff\xd8" + b"x" * 210000 + b"\xff\xd9"
        header = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        data = io.BytesIO(header + jpeg + b"\r\n" + header + jpeg + b"\r\n--frame--\r\n")
        self.assertEqual(list(Multipart(data, b"frame").frames()), [jpeg, jpeg])
        with self.assertRaises(SourceError):
            next(Multipart(io.BytesIO(header + b"x"*(MAX_JPEG + 1) + b"\r\n--frame--"), b"frame").frames())

    def test_drain_hands_back_one_iterator_without_a_backlog(self):
        busy, release = threading.Event(), threading.Event()
        def incoming():
            for i in range(8):
                yield i
            busy.set()
            release.wait(2)
            yield 8
            yield 9
        frames = incoming()
        with drain_startup(frames) as count:
            self.assertTrue(busy.wait(1))
            timer = threading.Timer(.04, release.set)
            timer.start()
        timer.join()
        self.assertEqual(count.result(), 9)
        self.assertEqual(next(frames), 9)

    def test_nominal_sixty_to_thirty_uses_actual_arrival_time(self):
        output = io.BytesIO()
        times = [2_000_000_000 + i*1_000_000_000//60 for i in range(120)]
        with patch("mjpeg_source.monotonic_ns", side_effect=times):
            feed_engine((bytes([i]) for i in range(120)), output, limit=30)
        rows = list(struct.iter_unpack("<qIB", output.getvalue()))
        self.assertEqual([index for _, _, index in rows], list(range(0, 120, 2)))
        self.assertEqual([stamp for stamp, _, _ in rows], [n * 1000 // 30 for n in range(60)])

    def test_metadata_is_authenticated_and_follows_uvc_parameters(self):
        calls = []
        class Upstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                calls.append(self.path)
                if self.headers.get("Cookie") != "one_kvm_session=fixture":
                    self.send_error(401)
                    return
                replies = {
                    "/api/config/video": dict(width=1920, height=1080, format="MJPEG", fps=60,
                                              device="/dev/video1", secret="hidden"),
                    "/api/stream/mode": dict(mode="mjpeg", switching=False),
                    "/api/video/input-status?device=%2Fdev%2Fvideo1": dict(
                        state="locked", width=1920, height=1080, format="MJPEG", fps=29.97),
                }
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(replies[self.path]).encode())

        with HTTPServer(("127.0.0.1", 0), Upstream) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with self.assertRaises(SourceAuthError):
                    capture_source_info(server.server_port, "expired")
                info = capture_source_info(server.server_port, "fixture")
                self.assertEqual(len(calls), 4)
                self.assertNotIn("/api/stream/mjpeg", calls)
                self.assertNotIn("hidden", json.dumps(info))
                self.assertNotIn("/dev/", json.dumps(info))
                self.assertEqual(info["configured"]["fps"], 60)
                self.assertEqual(operating_point(info, "hardware")["fps"], 30)
                info["input"]["fps"] = 60
                self.assertEqual(operating_point(info, "hybrid")["fps"], 60)
                self.assertEqual(operating_point(info, "hardware")["fps"], 30)
                for change in (dict(stream_mode="h264"), dict(switching=True),
                               dict(input=dict(info["input"], state="no_signal")),
                               dict(input=dict(info["input"], width=1921)),
                               dict(input=dict(info["input"], format="YUYV"))):
                    with self.assertRaises(SourceError):
                        operating_point(dict(info, **change), "hybrid")
            finally:
                server.shutdown()
                thread.join()

    def test_jpeg_resolution_guard(self):
        jpg = (Path(__file__).parent / "engine/tests/fixtures/synthetic-422.jpg").read_bytes()
        size = dict(width=640, height=360)
        self.assertEqual(list(checked_frames([jpg], size)), [jpg])
        for bad in (jpg[:4], jpg[:100], jpg.replace(b"\xff\xc0", b"\xff\xc2"), jpg[:10]+b"\xff\xff"):
            with self.assertRaises(SourceError):
                list(checked_frames([bad], size))
        with self.assertRaises(SourceError):
            list(checked_frames([jpg], dict(width=1920, height=1080)))

    def test_stock_multipart_without_content_length(self):
        jpeg = b"\xff\xd8\x01\x02\xff\xd9"
        part = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
        data = Fragmented(part * 2 + b"--frame--\r\n")
        self.assertEqual(list(Multipart(data, b"frame").frames()), [jpeg, jpeg])

    def test_content_lengths_and_oversized_body(self):
        jpeg = b"\xff\xd8\x01\x02\xff\xd9"
        header = b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
        data = Fragmented(header % len(jpeg) + jpeg + b"\r\n--frame--\r\n")
        self.assertEqual(list(Multipart(data, b"frame").frames()), [jpeg])
        with self.assertRaisesRegex(SourceError, "decoder input size"):
            next(Multipart(Fragmented(header % (MAX_JPEG + 1)), b"frame").frames())

    def test_engine_framing_retains_jpeg_and_increasing_timestamps(self):
        jpeg = b"\xff\xd8\xff\xd9"
        output = io.BytesIO()
        feed_engine([jpeg, jpeg], output)
        data = output.getvalue()
        first, size = struct.unpack_from("<qI", data)
        second, next_size = struct.unpack_from("<qI", data, 12 + size)
        self.assertEqual((size, next_size), (4, 4))
        self.assertEqual(data[12:16], jpeg)
        self.assertEqual(data[28:32], jpeg)
        self.assertGreater(second, first)
