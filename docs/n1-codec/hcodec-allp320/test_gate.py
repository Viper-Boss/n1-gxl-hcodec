"""Compile the effective gate and both selector functions from the patched driver."""
import subprocess,tempfile
from pathlib import Path
src=Path("venc-h264/encoder.c").read_text()
def body(name):
    start=src.index(name)
    return src[start:src.index("\n}",start)+2]
assert src.count("p1 || ordinary")==1
assert src.count("p1 && p1_skip")==1 and src.count("p1 && p1_mb")==1
code="""#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stddef.h>
typedef uint32_t u32;
enum {ENCODER_NON_IDR=1,FMT_YUV420=2};
struct encode_request_s {unsigned cmd,plane_num,fmt;};
static bool extend_me320;
static unsigned p1_step2_sad;
"""+"\n".join(body(n) for n in ["static u32 gxl_step2(","static bool gxl_ordinary_me320(","static bool gxl_planar_p1("])+"""
int main(void) {
    unsigned frames[]={0,1,2,3,89,239,65535};
    unsigned levels[]={0,160,256,319,320,321};
    for(unsigned f=0;f<7;f++)for(unsigned l=0;l<6;l++)
    for(unsigned on=0;on<2;on++)for(unsigned cmd=0;cmd<3;cmd++)
    for(unsigned planes=1;planes<5;planes++)for(unsigned fmt=0;fmt<4;fmt++){
        struct encode_request_s r={cmd,planes,fmt};
        unsigned n=frames[f];
        bool planar=cmd==1 && fmt==2 && planes==3;
        extend_me320=on;
        p1_step2_sad=levels[l];
        assert(!gxl_ordinary_me320(NULL,n));
        bool ordinary=gxl_ordinary_me320(&r,n);
        bool p1=gxl_planar_p1(&r,n);
        assert(p1==(planar && n==1));
        assert(ordinary==(planar && on && n!=1 && levels[l]==320));
        unsigned w=0xa55af011;
        unsigned new_word=gxl_step2(w,p1||ordinary);
        if (ordinary)assert(new_word==0xa55af140);
        else assert(new_word==gxl_step2(w,p1));
    }
}
"""
with tempfile.TemporaryDirectory() as d:
    exe=Path(d)/"gate"
    subprocess.run(['cc','-Wall','-Werror','-x','c','-','-o',exe],input=code,text=True,check=True)
    subprocess.run([exe],check=True)
print('PASS ordinary P only, field bounds, P1 and non-planar preservation')
