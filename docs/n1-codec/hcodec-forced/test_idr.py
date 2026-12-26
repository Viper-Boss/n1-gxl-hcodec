"""Offline tests of the actual candidate helper in the patched kernel tree."""
from pathlib import Path
import sys,subprocess,tempfile
src=Path(sys.argv[1]).read_text(encoding="utf8")
i=src.index("static int venc_idr_request(")
s=src[i:src.index("\n}",i)+2]
program="""#include <stdbool.h>
#include <assert.h>
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
"""+s+"""
int main(void) {
 for(int floor=10;floor<=51;floor++)
  for(int top=floor;top<=51;top++)
   for(int q=floor;q<=top;q++)
    for(int c=31;c<=51;c++)
     for(int flags=0;flags<8;flags++){
       int cap=c==31?0:c;
       bool fresh=flags&1, force=flags&2, safe=flags&4;
       for(int f=31;f<=51;f++){
       int fc=f==31?0:f;
       int val=venc_idr_request(q,floor,top,fresh,force,safe,cap,fc);
       int active=force?fc:cap;
       assert(val>=floor && val<=top);
       if(fresh) assert(val==(safe && q<38 ? min(38,top) : q));
       else if(!active || q<=active) assert(val==q);
       else assert(val==(floor>active?floor:active));
       }
     }
 return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/"test"
    subprocess.run(["cc","-Wall","-Werror","-x","c","-o",path,"-"],input=program,text=True,check=True)
    subprocess.run([path],check=True)
print("IDR bounds and policy passed")
