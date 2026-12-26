"""Disposable Chrome receiver for the SSH-forwarded, loopback-only test origin."""
import subprocess, sys, time, tempfile, urllib.request, shutil
from pathlib import Path
def main():
    ticket=sys.stdin.readline().strip()
    assert len(ticket)==40 and ticket.isalnum()
    url='http://127.0.0.1:29847/'+ticket+'/'
    chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for i in range(185):
        try:
            with opener.open(url,timeout=1) as r:
                if b'GXL receive test' in r.read(512):break
        except OSError:pass
        time.sleep(.5)
    else:raise SystemExit('forward not ready')
    with tempfile.TemporaryDirectory(prefix="n1-viewer-",ignore_cleanup_errors=True) as profile:
        cmd=[str(chrome),'--headless=new','--user-data-dir='+profile,'--no-first-run',
             '--no-default-browser-check','--disable-extensions','--disable-sync','--disable-background-networking',
             '--disable-background-timer-throttling','--disable-renderer-backgrounding',
             '--disable-backgrounding-occluded-windows','--window-size=1920,1080','--incognito',
             '--autoplay-policy=no-user-gesture-required',url]
        proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        print('Chrome receiver launched',flush=True)
        misses=0
        try:
            for i in range(90):
                time.sleep(1)
                if proc.poll() is not None:raise RuntimeError('Chrome exited')
                if i%2==1:
                    try:
                        with opener.open(url,timeout=2) as r:r.read(32)
                        misses=0
                    except OSError:
                        misses+=1
                        if misses>=2:break
        finally:
            if proc.poll() is None:proc.terminate()
            proc.wait(timeout=10)
            time.sleep(2)
    print('Chrome receiver closed; profile removed:',not Path(profile).exists(),flush=True)
if __name__=='__main__':main()
