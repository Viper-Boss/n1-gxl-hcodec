import unittest
from unittest.mock import patch, Mock
import run_aba as a


class TestRecovery(unittest.TestCase):
    def test_warning_guard(self):
        hevc = "meson-vdec c8820000.video-codec: HEVC mailbox IRQ is unavailable"
        stage = "meson_vdec: module is from the staging directory, the quality is unknown, you have been warned."
        other = "meson_vdec: timeout"
        def events(stamp, *lines):
            log = "\n".join(f"[  {stamp}.001002] {line}" for line in lines)
            with patch.object(a.subprocess, "check_output", return_value=log):
                return a.warnings()
        before = events(14, hevc, stage, other)
        self.assertFalse(events(815, hevc, stage) - before)
        self.assertTrue(events(815, hevc) - events(14, stage))
        self.assertTrue(events(815, hevc+"!") - before)
        self.assertTrue(events(815, other) - before)

    def fake(self, fail):
        changes = []
        b = Mock()
        b.preflight.return_value = "stock"
        b.name.side_effect = lambda i: "meson-video-decoder" if i == 0 else "meson-venc-h264"
        b.PARAMS.read_text.return_value = "x=0"
        b.STOCK = "original"
        b.ENC = "encoder"
        b.unload.side_effect = lambda name: changes.append(("unload", name))
        def command(*args):
            changes.append(args)
            if fail == "load" and args[:2] == ("insmod", a.MOD):
                raise RuntimeError("load")
            return "MJPG YM12"

        b.command.side_effect = command
        def evaluate(_, idx, mode, *_args):
            if fail == idx:
                raise RuntimeError(f"phase {idx}")
        with patch.object(a,"health",return_value=1), patch.object(a,"warnings",return_value=set()), \
             patch.object(a,"temp",return_value=40000), patch.object(a,"PARAM") as p, \
             patch.object(a,"Path") as path, patch.object(a,"emit"), patch.object(a,"signal"), \
             patch.object(a,"evaluate",side_effect=evaluate):
            p.exists.return_value = False
            p.read_text.side_effect = ["0","3","0"]
            path.return_value.exists.return_value = True
            if fail is None:
                a.run(b,False)
            else:
                with self.assertRaisesRegex(RuntimeError, str(fail)):
                    a.run(b,False)
            self.assertEqual(changes[-4:-1], [("unload","amvenc_avc"),("unload","meson_vdec"),("insmod","original")])
            self.assertEqual(b.preflight.call_count, 2)
            if fail is None:
                self.assertEqual([r[-1] for r in changes if r[:2] == ("insmod", a.MOD)],
                                 ["mjpeg_pscale_filter="+x for x in "030"])

    def test_restore(self):
        for item in (None, "load", 0, 1, 2):
            with self.subTest(item=item):
                self.fake(item)


if __name__ == "__main__":
    unittest.main()
