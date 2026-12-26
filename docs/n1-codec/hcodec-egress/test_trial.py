import unittest
from unittest.mock import Mock,patch
import trial
from contextlib import nullcontext

class Recovery(unittest.TestCase):
    def test_thresholds(self):
        for threshold in range(601):
            if threshold==160:
                self.assertEqual(trial.settings(400+threshold),threshold)
                self.assertEqual(trial.flags(threshold),["p1_me=0","p1_mb=0","p1_skip=0",
                    f"p1_step2_sad={threshold}","p1_step1_16=0","mb_profile=0"])
            else:
                with self.assertRaises(RuntimeError):
                    trial.settings(400+threshold)

    def test_stop_window(self):
        state=dict(signal_at=12.0,camera_exit=12.1)
        line="[   12.025000] uvcvideo 1-1:1.1: Failed to resubmit video URB (-1)."
        self.assertEqual(trial.streamoff_line([line],state),[(line,12.025)])
        for a,b in [('12.025','11.999'),('12.025','12.101'),('-1','-71'),('1-1','1-2')]:
            self.assertFalse(trial.streamoff_line([line.replace(a,b)],state))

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
                     patch.object(trial,"usb_device_id",return_value=1),patch.object(trial,"idle_camera"),patch.object(trial,"temp",return_value=40000), \
                     patch.object(trial,"camera_state",side_effect=lambda:f"1920/1080 MJPG {rate}.000 ({rate}/1)"), \
                     patch.object(trial,"PARAM") as param,patch.object(trial,"signal"),patch.object(trial,"emit"), \
                     patch.object(trial.hc,"capture",side_effect=lambda:nullcontext(None)), \
                     patch.object(trial.soak,"soak",side_effect=run_arm),patch.object(trial,"report"),patch.object(trial,"knobs"),patch.object(trial,"setup_count"):
                    pc=patch.object(trial,"CAP")
                    cap=pc.start()
                    cap.read_text.return_value="34"
                    cap.with_name.return_value.read_text.side_effect=["N","Y","N","40","Y","Y","Y","N","40","Y"]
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
                            trial.run(b,["A","B"],560561)
                    else:trial.run(b,["A","B"],560561)
                    caps=[a[-12:-2] for a in calls if a[0]=="insmod" and a[1]==trial.ENCODER]
                    self.assertEqual(caps,[("forced_idr_cap=32","forced_idr_floor=40","retry_stalled_idr=1","adaptive_forced_p1=0",*trial.flags(160))]+([] if fail=="A" else [("forced_idr_cap=32","forced_idr_floor=40","retry_stalled_idr=1","adaptive_forced_p1=0",*trial.flags(160))]))
                    self.assertEqual(rate,30)
                    self.assertEqual(b.preflight.call_count,2)
                    self.assertEqual(calls[-5:-2],[("unload","amvenc_avc"),("unload","meson_vdec"),("insmod","original")])
if __name__=="__main__":unittest.main()
