"""Count top-row H.264 macroblock labels at first brightening in each affected GOP."""
from pathlib import Path
import gzip,struct,sys,subprocess,json,re
import numpy as np
import imageio_ffmpeg as ff

def probe(k,x):
    rows=json.load(gzip.open(f'out{k}-{x}.json.gz'))
    log=list(map(json.loads,gzip.open(f'run{k}.jsonl.gz')))
    start=next(i for i,r in enumerate(log) if r["kind"]=="phase" and 600+r["variant"]==x)
    end=next(i for i,r in enumerate(log) if i>start and r["kind"]=="complete")
    frames=[v for r in log[start:end] if r['kind']=='frames' for v in r['batch']]
    assert len(rows)==len(frames)
    b=Path(f'tap{k}-{x}.bin').read_bytes()
    p=0;stream=[]
    for j in range(len(rows)):
        ns,n=struct.unpack_from('<qI',b,p);p+=12
        assert 0<n<=1048576 and p+n<=len(b)
        stream.append(b[p:p+n])
        p+=n
    out=[]
    for a in [i for i,f in enumerate(frames) if f[1]]:
        limit=next((i for i in range(a+1,len(rows)) if frames[i][1]),len(rows))
        j=next((i for i in range(a,limit) if rows[i][1]>200),None)
        if j is None:continue
        cmd=[ff.get_ffmpeg_exe(),'-threads','1','-cpuflags','0','-f','h264','-i','pipe:0',
             '-vf','extractplanes=y,crop=1920:8:0:0','-f','rawvideo','pipe:1']
        r=subprocess.run(cmd,input=b''.join(stream[a:j+1]),capture_output=True,check=True)
        cmd=[ff.get_ffmpeg_exe(),'-debug','mb_type','-threads','1','-f','h264','-i','pipe:0','-f','null','-']
        debug=subprocess.run(cmd,input=b''.join(stream[a:j+1]),capture_output=True,check=True,timeout=30)
        lines=debug.stderr.decode(errors='replace').splitlines()
        select=[i for i,l in enumerate(lines) if 'New frame, type:' in l]
        # Ignore the initial stream-analysis decoder. Keep the playback context.
        ctx=lines[select[-1]].split("]")[0]
        select=[i for i in select if lines[i].startswith(ctx+"]")]
        assert len(select)==j-a+1 and len(r.stdout)==(j-a+1)*1920*8,(len(select),j-a+1)
        mb=re.split(r'\]\s+0 ',lines[select[-1]+2])[-1][::3]
        assert len(mb)==120
        y=np.frombuffer(r.stdout,dtype='u1').reshape(-1,8,1920)[-1,0]
        cells=np.where(y.reshape(-1,16).mean(1)>80)[0]
        record=dict(i=j,first=int(cells[0]) if len(cells) else -1,count=len(cells),
                    i4=sum(mb[c]=="i" for c in cells),intra=sum(mb[c] in 'iI' for c in cells),skip=sum(mb[c]=='S' for c in cells))
        out.append(record)
    print(k,x,out,flush=True)
    Path(f'mb{k}-{x}.json.gz').write_bytes(gzip.compress(json.dumps(out,separators=(',',':')).encode(),mtime=0))
if __name__=='__main__':
    for arg in sys.argv[1:]:probe(*map(int,arg.split('-')))