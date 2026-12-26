"""Compile the P1 selector and register helpers from the applied driver."""
from pathlib import Path
import re,subprocess,sys,tempfile
s=Path(sys.argv[1]).read_text(encoding='utf8')
header="""#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
typedef uint32_t u32;
enum { ENCODER_NON_IDR=4, FMT_YUV420=3 };
struct encode_request_s { u32 cmd, fmt, plane_num; };
"""
for name in ('ADV_MV_16x16_WEIGHT','V3_FORCE_SKIP_SAD_2'):
    header+=re.search(r'^#define '+name+r'\s+\w+',s,re.M)[0]+'\n'
helpers=s[s.index("static bool gxl_planar_p1("):s.index("static void avc_prot_init(")]
test="""
int main(void) {
    assert(!gxl_planar_p1(0,1));
    for(unsigned cmd=0;cmd<12;++cmd)
    for(unsigned fmt=0;fmt<10;++fmt)
    for(unsigned planes=0;planes<=4;++planes)
    for(unsigned frame=0;frame<=240;++frame) {
        struct encode_request_s r={cmd,fmt,planes};
        assert(gxl_planar_p1(&r,frame)==(cmd==4&&fmt==FMT_YUV420&&planes==3&&frame==1));
    }
    for(unsigned mask=0;mask<8;++mask)
    for(unsigned i=0;i<4096;++i) {
        unsigned word=(i<<12)|17;
        assert(p1_enough(word,mask&1)==((i<<12)|((mask&1)?32:17)));
        assert(p1_weight(mask&2)==((mask&2)?64:128));
        assert(p1_sad(mask&4)==((mask&4)?768:592));
    }
}
"""
with tempfile.TemporaryDirectory() as d:
    exe=Path(d)/'test'
    subprocess.run(['cc','-Wall','-Werror','-x','c','-o',exe,'-'],input=header+helpers+test,text=True,check=True)
    subprocess.run([exe],check=True)
print('P1 gate, masked fields and all combinations passed')
