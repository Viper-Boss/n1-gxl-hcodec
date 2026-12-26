from pathlib import Path
import subprocess,tempfile
s=Path('venc-h264/venc_v4l2.c').read_text()
i=s.index('static bool venc_retry_ok(')
c='#include <stdbool.h>\n#include <assert.h>\n#include <errno.h>\n'+s[i:s.index('\n}',i)+2]+"""
int main(void) {
 for(int m=0;m<32;m++)
  for(int qp=10;qp<=51;qp++)
   for(int max=qp;max<=51;max++)
    for(int e=0;e<3;e++){
     int rc=e==0?0:e==1?-EIO:-ETIMEDOUT;
     bool ok=venc_retry_ok(m&1,m&2,m&4,m&8,rc,m&16,qp,max);
     assert(ok==(m==29 && e==1 && qp<44 && max>=44));
    }
 return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
 p=Path(tmp)/'retry'
 subprocess.run(['cc','-Wall','-Werror','-x','c','-o',p,'-'],input=c,text=True,check=True)
 subprocess.run([p],check=True)
print('retry truth table passed')
