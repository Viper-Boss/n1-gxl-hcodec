"""Fault checks for the PSCALE verifier and the historical replay."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import replay
import verify_pscale_patch as verifier


class ReplayTests(unittest.TestCase):
    def test_luma(self):
        g = next(x["fit"][0] for x in replay.read(replay.FIT) if "fit" in x)
        self.assertEqual(replay.response(g), self.reference()["q55"])

    def reference(self):
        return json.loads(Path(__file__).with_name("reference.json").read_text())

    def test_groups_and_counter_reset(self):
        data = [x for x in replay.read(replay.LIVE) if x["kind"] == "codec"]
        self.assertEqual(replay.windows(data), self.reference()["edge4"])
        data[2]["ready_drops"] = -1
        with self.assertRaisesRegex(ValueError, "Counter reset"):
            replay.windows(data)

    def test_direction(self):
        # One 5x5 neighborhood: vertical neighbors 0, horizontal 128, center 0.
        x = [0] * 27
        x[11] = x[13] = 128
        x[25], x[26] = 1, 64
        out = replay.response([[a*b for a in x] for b in x])
        self.assertEqual(out["horizontal"]["rmse"], 0)
        self.assertEqual(out["vertical"]["rmse"], 64)

    def test_checkout_and_faults(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = root / "tests" / "verify_pscale_patch.py"
            script.parent.mkdir()
            script.write_bytes(Path(verifier.__file__).read_bytes())
            for name in ("n1-gxl-mjpeg-decoder-experimental.patch", "vdec-recycle-wake.patch",
                         "vdec-pscale-sharp-luma.patch"):
                path = root / name
                path.write_bytes((replay.DOCS / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            patch = path.read_bytes()
            cmd = [sys.executable, str(script)]
            subprocess.run(cmd, stdout=subprocess.PIPE, check=True, cwd=root)
            for old, new, reason in [
                (b"0400);\r\n+MODULE_PARM_DESC(mjpeg_pscale", b"0644);\r\n+MODULE_PARM_DESC(mjpeg_pscale", "read-only"),
                (b"0x017e0100U", b"0x027d0100U", "captured[0]"),
                (b"if (mode > MJPEG", b"if (mode >= MJPEG", "mjpeg_pscale_ops.set"),
                (b"return filt_coef[index];", b"return filt_coef[index == 2 ? 4 : index];", "Assertion"),
            ]:
                with self.subTest(change=new):
                    self.assertIn(old, patch)
                    path.write_bytes(patch.replace(old, new))
                    proc = subprocess.run(cmd, capture_output=True, cwd=root, text=True)
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertIn(reason, proc.stderr)


if __name__ == "__main__":
    unittest.main()
