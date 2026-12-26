"""FFmpeg macroblock labels and QPs, aggregated only. Synthetic 1080p fixture."""
import gzip,json,struct,io,sys,subprocess,hashlib,re
from pathlib import Path
import numpy as np
from PIL import Image
import imageio_ffmpeg as ff

def masks():
    scene=Path('scene.bin').read_bytes()
    assert hashlib.sha256(scene).hexdigest()=='42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a'
    ref=[]
    while scene:
        n,=struct.unpack_from('<I',scene)
        im=Image.open(io.BytesIO(scene[4:4+n]))
        im.draft('L',im.size)
        ref.append(np.asarray(im))
        scene=scene[n+4:]
    assert len(ref)==12
    static=np.zeros((68,120),bool)
    static[:67]=(np.ptp(np.stack(ref),axis=0)[:1072].reshape(67,16,120,16).max(axis=(1,3))==0)
    glyph=np.zeros_like(static)
    for i,g in json.loads(Path('text-edges.json').read_text()):
        glyph[i//64//60*2,i//64%60*2]=True
    y,x=np.indices(static.shape)
    roi=(y//8%3!=1)&(y<64)&((x<32)|((x>=80)&(x<112)))
    return dict(static=static,text=static&glyph,flat=static&~glyph,moving=(~static)&(y<67),
                roi=roi,rest=(~roi)&(y<64),all=np.ones_like(static))

def scan(k,code,folder=Path('.'),start=720,end=2160):
    raw=(folder/f'tap{k}-{code}.bin').read_bytes()
    p=0;stream=[]
    while p<len(raw):
        ns,n=struct.unpack_from('<qI',raw,p)
        assert 0<n<=1048576 and p+12+n<=len(raw)
        stream.append(raw[p+12:p+12+n])
        p+=12+n
    masks_by_name=masks()
    results=[]
    import re
    keys=[j for j in range(start,end) if any(n[0]&31==5 for n in re.findall(b'\\x00\\x00\\x01(.)',stream[j],re.S))]
    assert keys and keys[0]==start
    for a,stop in zip(keys,keys[1:]+[end]):
        cmd=[ff.get_ffmpeg_exe(),'-nostdin','-nostats','-xerror','-debug','mb_type+qp','-threads','1',
             '-f','h264','-i','pipe:0','-f','null','-']
        # FFmpeg workers may interleave their own debug output. Never accept
        # a missing, torn or out-of-order row. Retry just this GOP if needed.
        for attempt in range(6):
            r=subprocess.run(cmd,input=b''.join(stream[a:stop]),capture_output=True,check=True,timeout=30)
            lines=r.stderr.splitlines()
            frames=[i for i,line in enumerate(lines) if b'New frame, type:' in line]
            if not frames:continue
            ctx=lines[frames[-1]].split(b']')[0]+b']'
            frames=[j for j in frames if lines[j].startswith(ctx)]
            if len(frames)!=stop-a:continue
            maps=[]
            for j,row_end in zip(frames,frames[1:]+[len(lines)]):
                parts=[line[len(ctx):] for line in lines[j+1:row_end]
                       if line.startswith(ctx) and len(line)==len(ctx)+606 and line[len(ctx):len(ctx)+6]!=b'      ']
                if len(parts)!=68 or any(row[:6]!=b' %4d '%(16*y) for y,row in enumerate(parts)):
                    break
                maps.append([line[6:] for line in parts])
            if len(maps)==len(frames):break
        else:raise ValueError(f'incomplete FFmpeg debug rows at {a}')
        for offset,j in enumerate(frames):
            assert lines[j].endswith(b'I' if offset==0 else b'P')
            if not offset:continue
            parts=maps[offset]
            assert len(parts)==68 and all(len(l)==600 for l in parts),(len(parts[0]),parts[0][:25],parts[-1][:25])
            data=np.frombuffer(b''.join(parts),dtype='u1').reshape(68,120,5)
            q=(np.where(data[:,:,0]==32,48,data[:,:,0]).astype('i4')-48)*10+(data[:,:,1].astype('i4')-48)
            assert q.min()>=0 and q.max()<=51,(q.min(),q.max())
            t=data[:,:,2]
            skip=t==83
            intra=(t==105)|(t==73)
            assert np.isin(t,[83,105,73,62,80,68]).all(),np.unique(t)
            row=dict(i=a+offset,size=len(stream[a+offset]),qmin=int(q.min()),qmax=int(q.max()),low=int((q<10).sum()),above=int((q>50).sum()))
            for key,m in masks_by_name.items():
                row[key]=[int(m.sum()),int((skip&m).sum()),int((intra&m).sum()),int(q[m].sum()),int((m&(t==105)).sum())]
            results.append(row)
    out=dict(stream=hashlib.sha256(raw).hexdigest(),rows=results)
    print(k,code,len(results),[(z, np.mean([x[z][1]/x[z][0] for x in results]).round(4),np.mean([x[z][3]/x[z][0] for x in results]).round(2)) for z in ['static','text','all']],flush=True)
    if end==2160:Path(f'map{k}-{code}.json.gz').write_bytes(gzip.compress(json.dumps(out,separators=(',',':')).encode(),mtime=0))

if __name__=='__main__':
    for arg in sys.argv[1:]:scan(*map(int,arg.split('-')))
