from pathlib import Path
import subprocess,tempfile
src=Path('venc-h264/encoder.c').read_text()
a=src.index("static u32 gxl_step1(")
b=src.index("/* Stable scalar",a)
body="""#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
typedef uint32_t u32;
static unsigned int p1_step2_sad;
"""+src[a:b]+"""
int main(void) {
    unsigned int levels[]={0,1,32,63,64,65,80,96,128,160,161,191,192,193,224,255,256,257,319,320,321,4095,4096,UINT32_MAX};
    for (unsigned int j=0;j<sizeof(levels)/sizeof(*levels);j++) {
    p1_step2_sad=levels[j];
    u32 t=levels[j];
    bool allowed=t==64 || t==80 || t==96 || t==128 || t==160 || t==192 || t==224 || t==256 || t==320;
    for (u32 v=0;v<4096;v++) {
        u32 w=(v<<20) ^ (v<<12) ^ v ^ 0x55000000;
        assert(gxl_step1(w,false)==w && gxl_step2(w,false)==w);
        assert((gxl_step1(w,true)&0x00fff000)==0x10000);
        assert(!((gxl_step1(w,true)^w)&0xff000fff));
        assert((gxl_step2(w,true)&0xfff)==(allowed?t:(w&0xfff)));
        assert(!((gxl_step2(w,true)^w)&0xfffff000));
    }
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    out=Path(tmp)/'fields'
    subprocess.run(['cc','-Wall','-Werror','-x','c','-','-o',out],input=body,text=True,check=True)
    subprocess.run([out],check=True)
print("Both threshold masks passed")
