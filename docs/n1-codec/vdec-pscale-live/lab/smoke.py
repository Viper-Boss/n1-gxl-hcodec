import sys,time
from pathlib import Path
from soak import serve
a,b=[sys.stdin.readline().strip() for _ in range(2)]
assert len(a)==len(b)==40 and a!=b
for key in [a,b]:
    server=serve(Path.cwd(),key,{})
    time.sleep(4)
    server.shutdown()
    server.server_close()
