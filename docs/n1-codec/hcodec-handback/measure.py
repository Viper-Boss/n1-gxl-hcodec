"""Offline luma diagnostics for the synthetic test only. Requires numpy, Pillow, imageio-ffmpeg."""
import json,gzip,sys,hashlib,subprocess,io,struct,math,threading
from pathlib import Path
import numpy as np
from PIL import Image
import imageio_ffmpeg as ff
def tiles(y):
    return y.reshape(135,8,60,32)[::4,:,:,:8].transpose(0,2,1,3).copy().reshape(-1,64).astype('f8')
def references():
    scene=Path('scene.bin')
    b=scene.read_bytes() if scene.exists() else gzip.decompress(Path('../hcodec-tail320/scene.bin.gz').read_bytes())
    assert hashlib.sha256(b).hexdigest()=='42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a'
    ref={}
    while b:
        n,=struct.unpack_from('<I',b)
        im=Image.open(io.BytesIO(b[4:4+n]))
        im.draft('L',im.size)
        ref[n]=tiles(np.asarray(im))
        b=b[4+n:]
    assert len(ref)==12
    return ref

def scores(ref,edges):
    x=np.arange(2040)%60*32
    y=np.arange(2040)//60*32
    roi=(x>=608)&(x<1280)&(y>=416)&(y<=640)
    seq=np.array([a[roi].ravel() for a in ref.values()])
    outer=(x<608)|(x>=1312)
    ix,g=edges.T
    data={}
    for key,a in ref.items():
        u=a.sum(1);uu=(a*a).sum(1)
        data[key]=a,u,uu
    def calc(frame,key):
        b=tiles(frame)
        a,u,uu=data[key]
        v=b.sum(1);vv=(b*b).sum(1);uv=(a*b).sum(1)
        c1=6.5025*4096;c2=58.5225*4096
        ssim=((2*u*v+c1)*(2*(64*uv-u*v)+c2)/((u*u+v*v+c1)*(64*(uu+vv)-u*u-v*v+c2))).mean()
        err=uu+vv-2*uv
        t=b.ravel()
        grad=t[ix]-t[ix-1]
        sse=int(err.sum())
        band=err.reshape(34,60)
        others=((seq-b[roi].ravel())**2).sum(1)
        return dict(sse=sse,outer=int(err[outer].sum()),chart=int(err[roi].sum()),
            best=int(others.argmin()),bestSSE=int(others.min()),ssim=round(float(ssim),7),
            signed=int((np.sign(g)*grad).sum()),edgeErr=int(abs(grad-g).sum()),
            worstRow=int(band.sum(1).argmax()),worstCol=int(band.sum(0).argmax()),
            peak=int(err.max()),bad=int((err>64*2500).sum()))
    return calc

def measure(k,level,scalar=False):
    rows=list(map(json.loads,gzip.open(f'run{k}.jsonl.gz')))
    a=next(i for i,r in enumerate(rows) if r['kind']=='phase' and (994+r['variant'])==level)
    b=next(i for i in range(a,len(rows)) if rows[i]['kind']=='complete')
    fs=[f for r in rows[a:b] if r['kind']=='frames' for f in r['batch']]
    raw=Path(f'tap{k}-{level}.bin').read_bytes()
    packets=[]
    p=0
    for i,f in enumerate(fs):
        ns,n=struct.unpack_from('<qI',raw,p);p+=12
        if not i:zero=ns
        assert (ns-zero)//1000==f[4] and n==f[2],(i,n,f[2],(ns-zero)//1000,f[4])
        packets.append(raw[p:p+n]);p+=n
    assert p==len(raw)
    ref=references()
    mask=Path('text-edges.json')
    if not mask.exists():mask=Path('../hcodec-allp320/text-edges.json')
    calc=scores(ref,np.array(json.loads(mask.read_text())))
    import zlib
    # Also validate the entire pre-RTP stream including startup and late GOPs.
    full=subprocess.Popen([ff.get_ffmpeg_exe(),'-nostdin','-v','error','-xerror','-threads','4','-cpuflags','0','-f','h264','-i','pipe:0','-vf','extractplanes=y,crop=1920:16:0:0','-f','rawvideo','pipe:1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    y=full.communicate(b''.join(packets),timeout=90)[0]
    assert full.returncode==0 and len(y)==len(fs)*30720
    top=[]
    for j in range(0,len(y),30720):
        a=y[j:j+30720]
        top.append([zlib.crc32(a),max(a[:1920]),sum(a[:1920]),zlib.crc32(np.frombuffer(a,dtype='u1').reshape(-1,8)[:,::-1].tobytes())])
    Path(f'out{k}-{level}.json.gz').write_bytes(gzip.compress(json.dumps(top,separators=(',',':')).encode(),mtime=0))
    start=720
    end=3600
    assert len(packets)>=end
    import re
    assert fs[start][1] and all(bool(fs[j][1])==any(n[0]&31==5 for n in re.findall(b'\\x00\\x00\\x01(.)',packets[j],re.S)) for j in range(start,end))
    proc=subprocess.Popen([ff.get_ffmpeg_exe(),*(['-cpuflags','0'] if scalar else []),'-nostdin','-v','error','-xerror','-threads','4','-f','h264','-i','pipe:0','-vf','extractplanes=y','-pix_fmt','gray','-f','rawvideo','pipe:1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def writer():
        with proc.stdin as sink:sink.write(b''.join(packets[start:end]))
    t=threading.Thread(target=writer);t.start()
    out=[]
    for j in range(start,end):
        frame=np.frombuffer(proc.stdout.read(1080*1920),dtype='u1').reshape(1080,1920)
        out.append(dict(i=j,phase=list(ref).index(fs[j][3]),**calc(frame,fs[j][3])))
    t.join()
    assert not proc.stdout.read(1) and proc.wait()==0
    obj=dict(level=level,run=k,stream_sha256=hashlib.sha256(raw).hexdigest(),frames=len(fs),quality=out[:1440],pressure=out[1440:])
    Path(('scalar' if scalar else 'q')+f'{k}-{level}.json.gz').write_bytes(gzip.compress(json.dumps(obj,separators=(',',':')).encode(),mtime=0))
    print(k,level,len(fs),len(out),sum(r['sse']>84971520 for r in out),max(r['sse'] for r in out),flush=True)
if __name__=='__main__':
    for arg in sys.argv[1:]:
        if arg!='--scalar':measure(*map(int,arg.split('-')),scalar='--scalar' in sys.argv)
