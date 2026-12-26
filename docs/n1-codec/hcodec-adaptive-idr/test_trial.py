import unittest
from unittest.mock import Mock,patch
import trial
from contextlib import nullcontext

class Recovery(unittest.TestCase):
    def test_cma_failure(self):
        with patch.object(trial.soak,"cma",return_value={"failed":2}):
            with self.assertRaisesRegex(RuntimeError,"CMA"):
                trial.soak.check_cma({"failed":1})

    def test_restore(self):
        for fail in (None,"A","B"):
            with self.subTest(fail=fail):
                b=Mock()
                calls=[]
                rate=30
                def command(*args):
                    nonlocal rate
                    calls.append(args)
                    if args[-1]=="--set-parm=60":rate=60
                    if args[-1]=="--set-parm=30":rate=30
                    return "MJPG YM12"
                def run_arm(_,level,seconds,ticket,*args):
                    self.assertEqual(level,"0")
                    if fail==ticket:raise RuntimeError("test shutdown")
                b.command.side_effect=command
                b.preflight.return_value="original"
                b.STOCK="original"
                b.PARAMS.read_text.return_value="a=2"
                b.name.side_effect=lambda i:"meson-video-decoder" if i==0 else "meson-venc-h264"
                b.unload.side_effect=lambda name:calls.append(("unload",name))
                with patch.object(trial.soak,"cma",return_value={"failed":0}), \
                     patch.object(trial,"health",return_value=True),patch.object(trial,"warnings",return_value=set()), \
                     patch.object(trial,"idle_camera"),patch.object(trial,"temp",return_value=40000), \
                     patch.object(trial,"camera_state",side_effect=lambda:f"1920/1080 MJPG {rate}.000 ({rate}/1)"), \
                     patch.object(trial,"PARAM") as param,patch.object(trial,"signal"),patch.object(trial,"emit"), \
                     patch.object(trial.hc,"capture",side_effect=lambda:nullcontext(None)), \
                     patch.object(trial.soak,"soak",side_effect=run_arm),patch.object(trial,"report"),patch.object(trial,"knobs"),patch.object(trial,"setup_count"):
                    pc=patch.object(trial,"CAP")
                    cap=pc.start()
                    cap.read_text.return_value="34"
                    cap.with_name.return_value.read_text.side_effect=["0","N","0","N"]
                    self.addCleanup(pc.stop)
                    sm=patch.object(trial,"FORCED")
                    sm.start().read_text.side_effect=list(map(str,trial.CAPS))
                    st=patch.object(trial,"STARTUP")
                    st.start().read_text.return_value="Y"
                    self.addCleanup(st.stop)
                    self.addCleanup(sm.stop)
                    param.read_text.side_effect=["3","3"]
                    param.exists.return_value=False
                    if fail:
                        with self.assertRaisesRegex(RuntimeError,"shutdown"):
                            trial.run(b,["A","B"],0)
                    else:trial.run(b,["A","B"],0)
                    caps=[a[-6:] for a in calls if a[0]=="insmod" and a[1]==trial.ENCODER]
                    self.assertEqual(caps,[("forced_idr_cap=32","forced_idr_floor=0","retry_stalled_idr=0",*trial.flags(0))]+([] if fail=="A" else [("forced_idr_cap=32","forced_idr_floor=0","retry_stalled_idr=0",*trial.flags(0))]))
                    self.assertEqual(rate,30)
                    self.assertEqual(b.preflight.call_count,2)
                    self.assertEqual(calls[-5:-2],[("unload","amvenc_avc"),("unload","meson_vdec"),("insmod","original")])
if __name__=="__main__":unittest.main()
