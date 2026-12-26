"""Exercise the actual C helpers in a disposable candidate checkout."""
from pathlib import Path
import sys, subprocess, tempfile
v=Path(sys.argv[1]).read_text(encoding="utf8")
i=v.index("static int venc_idr_request(")
code=v[i:v.index("static void venc_work(",i)]
src="""#include <stdbool.h>
#include <assert.h>
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
"""+code+"""
int main(void) {
 for(int top=10;top<=51;top++)
  for(int low=10;low<=top;low++)
   for(int q=low;q<=top;q++)
    for(int g=31;g<=51;g++)
     for(int f=0;f<8;f++){
      int guard=g==31?0:g;
      bool fresh=f&1, forced=f&2;
      int before=venc_idr_request(q,low,top,fresh,forced,f&4,34,32);
      int after=venc_guard_forced(before,top,fresh,forced,guard);
      assert(after>=low && after<=top);
      if (!forced||fresh||!guard) assert(after==before);
      else assert(after==min(top,max(before,guard)));
     }
 return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"test"
    subprocess.run(["cc","-Werror","-Wall","-O2","-x","c","-o",p,"-"],input=src,text=True,check=True)
    subprocess.run([p],check=True)
print("forced guard and bounds passed")
