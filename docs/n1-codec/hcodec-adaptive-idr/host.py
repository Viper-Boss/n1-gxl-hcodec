"""Run the existing headless Chrome receiver against a pair of loopback-only sessions."""
import os
from pathlib import Path
import re, secrets, subprocess, sys, time
import urllib.request

def main():
    sock,host,folder,action=sys.argv[1:]
    assert re.fullmatch(r"/tmp/n1-live-ssh\.[a-zA-Z0-9]+/control",sock)
    assert re.fullmatch(r"/tmp/n1-hybrid-live\.[a-zA-Z0-9]+",folder)
    assert action in ("check","live")
    unit="n1-live-"+folder.split(".")[-1]+"-"+action
    prefix=["wsl.exe","-e","ssh","-S",sock,"-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
            "-o","UserKnownHostsFile=../n1-known_hosts",host]
    if action=="check":
        sub="exec /usr/bin/python3 -EB smoke.py"
    else:
        sub="test ! -e records.jsonl && exec /usr/bin/python3 -EB trial.py --live >records.jsonl 2>trial.err"
    cmd=(f"cd {folder} && sha256sum --status -c manifest && systemd-run --unit={unit} "
         f"-p WorkingDirectory={folder} -p RuntimeMaxSec=165s -p TimeoutStopSec=14s "
         "-p KillMode=mixed -p LimitCORE=0 -p UMask=0077 --wait --collect --pipe /bin/sh -c '"+sub+"'")
    tickets=[secrets.token_hex(20) for _ in range(2)]
    proc=subprocess.Popen(prefix+[cmd],stdin=subprocess.PIPE)
    proc.stdin.write(("\n".join(tickets)+"\n").encode())
    proc.stdin.close()
    try:
        if action=="check":
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for t in tickets:
                for _ in range(60):
                    if proc.poll() is not None: raise RuntimeError("no smoke unit")
                    try:
                        with opener.open("http://127.0.0.1:29847/"+t+"/", timeout=2) as resp:
                            if b"GXL receive test" in resp.read(512):break
                    except OSError:pass
                    time.sleep(.2)
                else:raise RuntimeError("signaling check failed")
                print("Loopback connection OK",flush=True)
        else:
            for i,t in enumerate(tickets):
                if proc.poll() is not None:break
                print("Waiting for browser arm",i+1,flush=True)
                viewer=subprocess.Popen([sys.executable,"-IB","receiver.py"],stdin=subprocess.PIPE)
                viewer.stdin.write((t+"\n").encode())
                viewer.stdin.close()
                while viewer.poll() is None:
                    if proc.poll() is not None:
                        try:viewer.wait(timeout=10)
                        except subprocess.TimeoutExpired:viewer.terminate()
                        break
                    time.sleep(.25)
                if viewer.returncode: break
    finally:
        code=proc.wait(timeout=185)
        if code:raise SystemExit(code)

if __name__=="__main__":main()
