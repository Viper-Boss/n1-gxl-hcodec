import os
import socket
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import control


@unittest.skipUnless(sys.platform.startswith("linux"), "Unix descriptor passing on Linux")
class LeaseTests(unittest.TestCase):
    def test_fake_devices_and_restore_after_disconnect(self):
        import hardware
        for mode in control.MODES:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp, \
                    socket.socket(socket.AF_UNIX) as server, socket.socket(socket.AF_UNIX) as client:
                path = temp + "/broker"
                server.bind(path)
                server.listen()
                calls = []
                failures = []
                original_open = os.open

                def run():
                    try:
                        with server.accept()[0] as peer:
                            hardware.lease(peer, peer.recv(1))
                            peer.sendall(b"R")
                    except Exception as exc:
                        failures.append(exc)

                def cmd(*args):
                    calls.append(args)
                    return "MJPG YM12 H264"

                with patch("control.LEASE_PATH", path), patch("hardware.preflight", return_value="base"), \
                        patch("hardware.baseline", return_value="base"), patch("hardware.command", cmd), \
                        patch("hardware.devices.codec", side_effect=lambda name: SimpleNamespace(path=name)), \
                        patch("hardware.open_node", side_effect=lambda _: original_open("/dev/null", os.O_RDWR)), \
                        patch("hardware.unload", side_effect=lambda mod: calls.append(("unload", mod))), \
                        patch("hardware.PARAMS") as params, \
                        patch("hardware.os.open", side_effect=lambda _, flags: original_open("/dev/null", flags)):
                    params.read_text.return_value = ""
                    thread = threading.Thread(target=run, daemon=True)
                    thread.start()
                    nodes = ["d", "e", "h"]
                    fds = control.acquire(client, mode, nodes)
                    self.assertEqual(len(fds), 3 if mode == "hybrid" else 2)
                    for fd in fds:
                        self.assertIn(f"fd:{fd}", nodes)
                        os.close(fd)
                    client.shutdown(socket.SHUT_WR)
                    self.assertEqual(client.recv(1), b"R")
                    thread.join(2)
                    self.assertFalse(failures)
                    self.assertEqual(calls[-4:-1], [("unload", "amvenc_avc"), ("unload", "meson_vdec"),
                                                    ("insmod", hardware.STOCK)])

    def test_partial_start_failure_restores_stock(self):
        import hardware
        calls = []

        def command(*args):
            calls.append(args)
            if args[0:2] == ("insmod", hardware.ENC):
                raise RuntimeError("fake encoder failure")

        with patch("hardware.preflight", return_value="base"), patch("hardware.baseline", return_value="base"), \
                patch("hardware.PARAMS"), patch("hardware.command", command), patch("hardware.unload") as unload:
            with self.assertRaisesRegex(RuntimeError, "fake encoder"):
                hardware.lease(None, b"H")
            unload.assert_called_once_with("meson_vdec")
            self.assertIn(("insmod", hardware.STOCK), calls)
