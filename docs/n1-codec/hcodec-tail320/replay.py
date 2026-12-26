"""Clock the same synthetic sequence into the lab engine. Never open UVC."""
from pathlib import Path
import time,struct,sys,signal,json
from hashlib import sha256
blob=Path(__file__).with_name("scene.bin").read_bytes()
assert sha256(blob).hexdigest()=="42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a"
frames=[]
while blob:
    n,=struct.unpack("<I",blob[:4])
    frames.append(blob[4:n+4])
    blob=blob[n+4:]
assert len(frames)==12 and len(set(map(len,frames)))==12
stop=False
def finish(*_):
    global stop
    stop=True
signal.signal(signal.SIGUSR1,finish)
start=time.monotonic_ns()
i=0
while not stop and i<5400:
    wait=start+i*1000000000//60-time.monotonic_ns()
    if wait>0:time.sleep(wait/1e9)
    frame=frames[i%12]
    pts=time.monotonic_ns()
    sys.stdout.buffer.write(struct.pack("<qI",pts,len(frame)))
    sys.stdout.buffer.write(frame)
    sys.stdout.buffer.flush()
    i+=1
print(json.dumps(dict(uvc_frames=i,uvc_span_ns=pts-start,invalid=0,sequence_gaps=0)),file=sys.stderr)
