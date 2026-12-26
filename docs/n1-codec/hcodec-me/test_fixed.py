import unittest
from unittest.mock import Mock,patch
from contextlib import ExitStack
import fixed

class Fixed(unittest.TestCase):
    def test_rollback(self):
        for failure in (None,1,2,3,4,5,6):
            with self.subTest(failure=failure),ExitStack() as st:
                b=Mock()
                b.STOCK="stock"
                b.PARAMS.read_text.return_value="a=2"
                b.name.side_effect=lambda i:"meson-video-decoder" if not i else "meson-venc-h264"
                for n in ("health","signal","verify","temp","knobs","check_cma","emit"):
                    st.enter_context(patch.object(fixed,n))
                for n,v in dict(PARAM="3",STARTUP="Y",CAP="34",FORCED="32").items():
                    m=st.enter_context(patch.object(fixed,n))
                    m.read_text.return_value=v
                    m.exists.return_value=False
                for n,v in dict(camera_state="1920/1080 30.000 (30/1)",cma=dict(failed=0),warnings=set()).items():
                    st.enter_context(patch.object(fixed,n,return_value=v))
                seen=[]
                def capture(_,mask):
                    seen.append(mask)
                    if len(seen)==failure:raise RuntimeError("injected")
                st.enter_context(patch.object(fixed,"encode",side_effect=capture))
                if failure:
                    with self.assertRaisesRegex(RuntimeError,"injected"):
                        fixed.run(b,True)
                else:
                    fixed.run(b,True)
                self.assertEqual(seen,[0,1,2,4,7,0][:failure])
                self.assertEqual(b.command.call_args_list[-2].args,("insmod","stock"))
                self.assertEqual(b.preflight.call_count,2)
                self.assertTrue(fixed.emit.call_args.kwargs["stock"])

if __name__=="__main__":unittest.main()
