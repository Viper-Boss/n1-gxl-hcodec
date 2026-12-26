"""Exercise the actual encoder table writer, including guard bytes and the fixture ROI."""
from pathlib import Path
import json,subprocess,sys,tempfile
s=Path('venc-h264/encoder.c').read_text()
a=s.index('static bool mb_text_cell(')
b=s.index('s32 avc_k_frame(',a)
edges=json.loads(Path(sys.argv[1]).read_text())
ids=sorted(set(((i//64//60)//4)*15+((i//64%60)//4) for i,g in edges if i//64//60<32))
assert len(ids)==40
src="""#include <stdint.h>
#include <assert.h>
#include <stdbool.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define WRITE_ONCE(x,y) ((x)=(y))
#define READ_ONCE(x) (x)
#define max(x,y) ((x)>(y)?(x):(y))
#define clamp(x,y,z) ((x)<(y)?(y):((x)>(z)?(z):(x)))
static unsigned int mb_trial, mb_tables;
"""
for line in s.splitlines():
    if line.startswith('#define ') and line.split()[1] in 'CBR_TABLE_SIZE CBR_LONG_THRESH START_TABLE_ID ME_WEIGHT_OFFSET I4MB_WEIGHT_OFFSET I16MB_WEIGHT_OFFSET V3_IE_F_ZERO_SAD_I4 V3_IE_F_ZERO_SAD_I16 V3_ME_F_ZERO_SAD'.split():
        src+=line+'\n'
src+=s[a:b]+'static int ids[]={'+','.join(map(str,ids))+'};\n'+"""
int main(void) {
    u16 mem[1282];
    u32 args[56];
    unsigned opts[]={1,3,5,9,11,17,25,27};
    for(int j=0;j<8;j++) for(int q=10;q<=50;q++) {
        mb_trial=opts[j];
        memset(mem,0xcd,sizeof mem);
        memset(args,0,sizeof args);
        mb_lab_table((u8*)(mem+1),args,q);
        assert(mem[0]==0xcdcd && mem[1281]==0xcdcd);
        assert(args[44]==8 && args[45]==8 && args[46]==4 && args[47]==8);
        int sum=0,matched=0;
        for(int i=0;i<256;i++){
            int t=mem[1025+i];
            if(i<120)sum+=t;
            if((mb_trial&8) && i<120){
                if(t==315){assert(matched<40 && ids[matched++]==i);}
                else assert(t==78);
            }else assert(t==157);
        }
        assert(sum==120*157 && matched==((mb_trial&8)?40:0));
        for(int i=0;i<16;i++){
            u8 *r=(u8*)(mem+1)+i*128;
            for(int x=0;x<96;x++)assert(r[x]>=10 && r[x]<=50 && (i!=8 || r[x]==q));
            assert(((u16*)r)[50]==((mb_trial&16)?0x180:ME_WEIGHT_OFFSET));
            assert(((u16*)r)[53]==((u16*)r)[50]+16);
            assert(((u16*)r)[54]==0x55aa && ((u16*)r)[55]==0xaa55);
        }
    }
    assert(mb_tables==328);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe=Path(tmp)/'test'
    subprocess.run(['cc','-x','c','-std=c11','-Wall','-Werror','-o',exe,'-'],input=src.encode(),check=True)
    subprocess.run([exe],check=True)
print('PASS 328 table writes, QP, ROI membership, budget conservation and bounds')
