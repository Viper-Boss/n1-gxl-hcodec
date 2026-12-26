"""Compile and exhaustively check the production arithmetic on valid V4L2 QPs."""
from pathlib import Path
import subprocess,tempfile
s=Path('venc-h264/venc_v4l2.c').read_text()
i=s.index('static int venc_forced_p1(')
body=s[i:s.index('\n}',i)+2]
code="""#include <assert.h>
#define min(a,b) ((a)<(b)?(a):(b))
"""+body+"""
int main(void) {
    for (int max=0;max<=51;max++)
        for (int base=0;base<=max;base++)
            for (int ref=0;ref<=51;ref++) {
                int y=venc_forced_p1(base,ref,max);
                int delta=ref>base ? ref-base : 0;
                int expected=base+delta-delta/3;
                if (expected>base+10) expected=base+10;
                if (expected>max) expected=max;
                assert(y==expected && y>=base && y<=max);
            }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    out=Path(tmp)/'p1'
    subprocess.run(['cc','-Wall','-Werror','-x','c','-','-o',out],input=code,text=True,check=True)
    subprocess.run([out],check=True)
print('Forced P1 bounds passed')
