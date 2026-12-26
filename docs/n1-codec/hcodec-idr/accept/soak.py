"""N1-only short-lived SSH-loopback signaling and measurement gate."""
import json, math, os, socket, subprocess, threading, time, tempfile, signal
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean

BASE=Path(__file__).resolve().parent
PORT=29847
INTERVAL=1
lock=threading.Lock()
def emit(kind,**kw):
    with lock:
        print(json.dumps(dict(kind=kind,**kw),separators=(',',':'),allow_nan=False),flush=True)

def request(sock,body):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(6)
        s.connect(str(sock))
        s.sendall(body)
        return json.loads(s.makefile('rb').readline(65536))

def numeric(v):
    if isinstance(v,list):
        return len(v)<=8 and all(numeric(t) for t in v)
    return v is None or type(v) in (int,float) and math.isfinite(v)

def serve(folder,ticket,state):
    prefix='/'+ticket+'/'
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def setup(self):
            super().setup()
            self.connection.settimeout(6)
        def reply(self,data,html=False):
            content=data if html else json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=UTF-8" if html else "application/json")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Length",str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        def do_GET(self):
            if self.headers.get('Host')!=f"127.0.0.1:{PORT}" or self.path!=prefix:
                return self.send_error(404)
            self.reply((BASE/'viewer.html').read_bytes(),True)
        def do_POST(self):
            if (self.headers.get('Origin')!=f'http://127.0.0.1:{PORT}' or
                    not self.path.startswith(prefix)):
                return self.send_error(403)
            n=int(self.headers.get('Content-Length','0'))
            if n<0 or n>130565: return self.send_error(413)
            body=self.rfile.read(n)
            route=self.path[len(prefix):]
            if route=='offer' and n<64000 and not state.get('offered'):
                obj=json.loads(body)
                if obj.get('type')!='offer': return self.send_error(400)
                state['offered']=True
                return self.reply(request(folder/'rtc',json.dumps(obj).encode()+b'\n'))
            if route=='record' and n<=4096:
                r=json.loads(body)
                if not all(k.isalpha() or k=='h264' for k in r) or not all(map(numeric,r.values())):
                    return self.send_error(400)
                emit('browser',**r)
                if r.get('fatal'): state['fatal']=True
                if 'pictures' in r:
                    state['last']=time.monotonic()
                    if r['pictures'] and r.get('age',1e6)<5000:
                        state['video']=state['last']
                        if r.get('t',0)>=state['target']*1000+2000:
                            state['done']=True
                return self.reply(0 if state.get('done') else 1)
            self.send_error(404)
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server

def consume(engine,state):
    for line in engine.stderr:
        if line.startswith(b'{'):
            r=json.loads(line)
            if not all(map(numeric,r.values())):raise ValueError("non-numeric metric")
            if 'sample_ms' in r:
                state["errors"]=max(r["encode_errors"],state.get("errors",0))
                emit('codec',**r)
            if 'rtp_sample_ms' in r:emit("rtp",**r)

def proc(pid):
    ts=Path(f'/proc/{pid}/stat').read_text().split()
    return int(ts[13])+int(ts[14]),int(ts[23])*os.sysconf('SC_PAGE_SIZE')//1024

def soak(broker,level,seconds,ticket,guard):
    from trial import idle_camera,system_cpu,CAMERA
    idle_camera()
    flags=os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW
    with ExitStack() as stack:
        folder=Path(stack.enter_context(tempfile.TemporaryDirectory(dir=BASE)))
        os.chown(folder,65534,65534)
        def device(name):
            fd=os.open(name,flags if name==broker.H else flags|os.O_NONBLOCK)
            stack.callback(os.close,fd)
            return fd
        uvc,dec,enc,heap=map(device,(CAMERA,broker.D,broker.E,broker.H))
        args=[str(BASE/'n1-codec-engine-arm64'),f'fd:{dec}',f'fd:{enc}','1920','1080','60','3000',
              '--mode=hybrid','--cpu-workers=2','--jpeg-bt601-full-range',
              f'--dma-heap=fd:{heap}',f'--webrtc-socket={folder}/rtc']
        if INTERVAL:args.append(f"--refresh-seconds={INTERVAL}")
        options=dict(user=65534, group=65534, extra_groups=[],stderr=subprocess.PIPE)
        state={'target':seconds}
        children=[]
        def end():
            for child in children:
                if child.poll() is None:child.terminate()
            for child in children:
                try:child.wait(timeout=2)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=2)
        stack.callback(end)
        start=time.monotonic()
        cam=subprocess.Popen([str(BASE/'uvc-pipe'),str(uvc),'--soak'],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,pass_fds=(uvc,),**options)
        children.append(cam)
        engine=subprocess.Popen(args,stdin=cam.stdout,stdout=subprocess.DEVNULL,pass_fds=(dec,enc,heap),
            env={},**options)
        children.append(engine)
        cam.stdout.close()
        thread=threading.Thread(target=consume,args=(engine,state),daemon=True)
        thread.start()
        for _ in range(100):
            if (folder/'rtc').exists():break
            time.sleep(.04)
        server=serve(folder,ticket,state)
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        emit('start',seconds=seconds,level=level,hz=os.sysconf('SC_CLK_TCK'))
        tick=0
        while True:
            if any(c.poll() is not None for c in children) or not thread.is_alive():
                raise RuntimeError('camera, codec or measurement reader stopped')
            now=time.monotonic()
            temp=int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())
            mem={line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()
                if line.startswith(('MemAvailable:','CmaFree:','MemTotal:','SwapFree:'))}
            if temp>=70000 or mem['MemAvailable']<131072:raise RuntimeError('temperature or memory guard')
            guard(state,now-start)
            if tick%3==0 or state.get('done'):
                cp,rp=proc(cam.pid);ce,re=proc(engine.pid)
                total,idle=system_cpu()
                emit('host',t=now-start,temp=temp,camTicks=cp,engineTicks=ce,rss=rp+re,
                     total=total,idle=idle,**mem)
            if state.get('done'):break
            if state.get('fatal') or now-state.get('video',start)>(15 if 'video' in state else 14):
                raise RuntimeError('viewer unavailable')
            if now-start>seconds+46:raise RuntimeError('time limit')
            tick+=1
            time.sleep(1)
        cam.send_signal(signal.SIGUSR1)
        cam.wait(timeout=4)
        engine.wait(timeout=5)
        thread.join(timeout=3)
        if thread.is_alive() or cam.returncode or engine.returncode:raise RuntimeError('capture shutdown')
        guard(state,time.monotonic()-start)
        emit('end',**json.loads(cam.stderr.read()))
