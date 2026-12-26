"""Run the unmodified candidate functions extracted from the reconstructed driver."""
from pathlib import Path
import subprocess,tempfile
driver=Path('venc-h264/venc_v4l2.c').read_text()
source="""#include <assert.h>
#include <stdint.h>
typedef uint32_t u32;
#define min(a,b) ((a)<(b)?(a):(b))
#define min_t(t,a,b) min((t)(a),(t)(b))
#define clamp(x,l,h) ((x)<(l)?(l):min(x,h))
"""
source+=driver[driver.index("static u32 look_target"):driver.index("static bool mb_reserve;")]
source+="""
int main(void) {
    for (unsigned span=48;span<=160;span++) {
        for(unsigned cost=0;cost<=192000;cost+=1000){
            int sum=0;
            for(unsigned age=1;age<=span+1;age++){
                int t=look_target(age,span,cost,0);
                int d=look_target(age,span,cost,192000);
                assert(d>=3000 && d<=t && t<=6800);
                if(age<=span)sum+=6000-t;
                else assert(t==6000);
            }
            if(cost+9600<=3000*(span-12))assert(sum==(int)cost);
        }
    }
    for(int q=10;q<=50;q++)for(int ref=40;ref<=44;ref+=4){
        assert(look_transition(q,ref,1)==ref-2);
        assert(look_transition(q,ref,12)==q);
        for(int a=1;a<=12;a++)assert(look_transition(q,ref,a)>=10 && look_transition(q,ref,a)<=50);
    }
}
"""
with tempfile.TemporaryDirectory() as t:
    exe=Path(t)/'look'
    subprocess.run(['cc','-std=c11','-Wall','-Werror','-O2','-fsanitize=undefined','-x','c','-','-o',exe],input=source.encode(),check=True)
    subprocess.run([exe],check=True)
print('PASS budget bounds, unclipped conservation, transition endpoints and QP limits')
