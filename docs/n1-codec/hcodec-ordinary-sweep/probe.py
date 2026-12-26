import sys,struct,io,json,gzip
from pathlib import Path
sys.path.insert(0,'analysis-deps')
import av,numpy as np
from PIL import Image

def probe(k,x,detail=False):
    b=Path(f'tap{k}-{x}.bin').read_bytes()
    start=0
    stream=[]
    for j in range(2160):
        ns,n=struct.unpack_from('<qI',b,start)
        start+=12
        if j>=720:stream.append(b[start:start+n])
        start+=n
    container=av.open(io.BytesIO(b''.join(stream)),format='h264')
    container.streams.video[0].codec_context.options={'flags2':'+export_mvs'}
    seq=json.load(gzip.open(f'q{k}-{x}.json.gz'))['quality']
    ref=Image.open(io.BytesIO((Path('scene.bin').read_bytes() if Path('scene.bin').exists() else gzip.decompress(Path('../hcodec-tail320/scene.bin.gz').read_bytes()))[4:313000]))
    ref.draft('L',ref.size)
    ref=np.array(ref,dtype=np.int32)[:64]
    data=[]
    for j,frame in enumerate(container.decode(video=0)):
        i=j+720
        q=seq[j]
        p=frame.planes[0]
        a=np.frombuffer(p,dtype='u1',count=p.line_size*64).reshape(64,-1)[:,:1920]
        err=(a-ref)**2
        side=frame.side_data.get("MOTION_VECTORS")
        mv=side.to_ndarray() if side is not None else []
        if len(mv):mv=mv[mv['dst_y']<32]
        if detail and i in (1378,1379,1380,1382,1383):
            print(i,[(y,round(float(err[y].mean())),int(a[y].max()),int(a[y].min())) for y in [0,1,4,7,8,12,15,16,24,31,32,48]])
            print('bright x tiles',np.where(a[0].reshape(120,16).mean(1)>80)[0][:40])
            print('mv',[(int(v['dst_x']),int(v['dst_y']),int(v['motion_x']),int(v['motion_y'])) for v in mv if v['motion_y'] or v['motion_x']][:22])
        if detail and i>1383:return
        cells=a[0].reshape(120,16).mean(1)>80
        vec=np.zeros(120,dtype='i4')
        if len(mv):
            topmv=mv[(mv["dst_y"]-mv["h"]//2)==0]
            cols=topmv["dst_x"].astype('i4')//16
            vec[cols]=1
            vec[cols[(topmv['motion_x']!=0)|(topmv['motion_y']!=0)]]=2
        if j%90==0:prev=np.zeros(120,dtype='bool')
        begins=cells & ~prev
        stays=cells & prev
        prev=cells
        top=int(err[:8:1, :].reshape(8,60,32)[:,:,:8].sum())
        data.append(dict(i=i,top=top,peakY=int(a[0].max()),bottom=int(err[32:40].reshape(8,60,32)[:,:,:8].sum()),mv=len(mv),bright=int(cells.sum()),new=np.bincount(vec[begins],minlength=3).tolist(),held=np.bincount(vec[stays],minlength=3).tolist()))
    print(k,x,len(data))
    Path(f'mv{k}-{x}.json.gz').write_bytes(gzip.compress(json.dumps(data,separators=(',',':')).encode(),mtime=0))
if __name__=='__main__':
    for arg in sys.argv[1:]:probe(*map(int,arg.split('-')))