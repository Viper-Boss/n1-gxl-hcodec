import unittest
from unittest.mock import Mock,patch
import trial
from contextlib import nullcontext

class Recovery(unittest.TestCase):
    def test_exact_pair(self):
        a="[  1.001] amvenc_avc amvenc_avc: frame 0: -5"
        b="[  1.002] amvenc_avc amvenc_avc: recreating encoder instance after 1 consecutive errors"
        good={"errors":1,"frames":[["V",1]]*31}
        trial.recovered({a,b},good,3.2)
        for lines,state,age in [({a},good,3),({a,b},good,4),
                ({a,b,"[  2.003] other"},good,3),({a,b},{**good,"errors":2},3),
                ({a,b},{**good,"frames":[]},3),({a.replace("0:","1:"),b},good,3)]:
            with self.assertRaises(RuntimeError):
                trial.recovered(lines,state,age)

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
                with patch.object(trial,"health",return_value=True),patch.object(trial,"warnings",return_value=set()), \
                     patch.object(trial,"idle_camera"),patch.object(trial,"temp",return_value=40000), \
                     patch.object(trial,"camera_state",side_effect=lambda:f"1920/1080 MJPG {rate}.000 ({rate}/1)"), \
                     patch.object(trial,"PARAM") as param,patch.object(trial,"signal"),patch.object(trial,"emit"), \
                     patch.object(trial.hc,"capture",side_effect=lambda:nullcontext(None)), \
                     patch.object(trial.soak,"soak",side_effect=run_arm),patch.object(trial,"report"):
                    sm=patch.object(trial,"CAP")
                    sm.start().read_text.side_effect=list(map(str,trial.CAPS))
                    st=patch.object(trial,"STARTUP")
                    st.start().read_text.return_value="Y"
                    self.addCleanup(st.stop)
                    self.addCleanup(sm.stop)
                    param.read_text.side_effect=["3","3"]
                    param.exists.return_value=False
                    if fail:
                        with self.assertRaisesRegex(RuntimeError,"shutdown"):
                            trial.run(b,["A","B"])
                    else:trial.run(b,["A","B"])
                    self.assertEqual(rate,30)
                    self.assertEqual(b.preflight.call_count,2)
                    self.assertEqual(calls[-5:-2],[("unload","amvenc_avc"),("unload","meson_vdec"),("insmod","original")])
if __name__=="__main__":unittest.main()
