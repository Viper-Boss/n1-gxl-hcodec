"""Compile the exact midpoint helper from patched source in a temporary directory."""
from pathlib import Path
import subprocess,sys,tempfile
c = Path(sys.argv[1]).read_text(encoding="utf8")
start=c.index("static int venc_p1_qp(")
body=c[start:c.index("\n}",start)+2]
program="""#define min(a,b) ((a)<(b)?(a):(b))
#define DIV_ROUND_UP(a,b) (((a)+(b)-1)/(b))
""" + body + """
int main(void)
{
    for (int p=0; p<=51; ++p)
        for (int i=0; i<=51; ++i)
            for (int max=p; max<=51; ++max) {
                int out=venc_p1_qp(p,i,max);
                int expected=i<=p?p:(p+i+1)/2;
                if (out != min(expected,max) || out<p || out>max) return 1;
            }
    return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    exe=Path(d)/"check"
    subprocess.run(["cc","-Wall","-Werror","-x","c","-o",exe,"-"],input=program,text=True,check=True)
    subprocess.run([exe],check=True)
print("71656 QP combinations passed")
