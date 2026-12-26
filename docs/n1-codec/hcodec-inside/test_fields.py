from pathlib import Path
import subprocess,tempfile
src=Path('venc-h264/encoder.c').read_text()
a=src.index("static u32 gxl_step1(")
b=src.index("/* Stable scalar",a)
body="""#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
typedef uint32_t u32;
"""+src[a:b]+"""
int main(void) {
    for (u32 v=0;v<4096;v++) {
        u32 w=(v<<20) ^ (v<<12) ^ v ^ 0x55000000;
        assert(gxl_step1(w,false)==w && gxl_step2(w,false)==w);
        assert((gxl_step1(w,true)&0x00fff000)==0x10000);
        assert(!((gxl_step1(w,true)^w)&0xff000fff));
        assert((gxl_step2(w,true)&0xfff)==64);
        assert(!((gxl_step2(w,true)^w)&0xfffff000));
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    out=Path(tmp)/'fields'
    subprocess.run(['cc','-Wall','-Werror','-x','c','-','-o',out],input=body,text=True,check=True)
    subprocess.run([out],check=True)
print("Both threshold masks passed")
