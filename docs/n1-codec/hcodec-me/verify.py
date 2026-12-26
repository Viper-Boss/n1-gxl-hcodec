"""Reproduce results without live video, root, network or firmware."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile
import metrics

here=Path(__file__).resolve().parent
docs=here.parent

def run(*args,cwd=here):
    subprocess.run(args,cwd=cwd,check=True)

def sources():
    run('sh','check_patch.sh')
    run('python3','-B','-c','from verify import check_sources; check_sources()',cwd=docs/'hcodec-forced')
    def manifest(folder):
        return {n:h for h,n in (line.split() for line in (folder/'manifest').read_text().splitlines())}
    old=manifest(docs/'hcodec-force32')
    updated=manifest(here)
    if old.keys()!=updated.keys() or {n for n in old if old[n]!=updated[n]}!={'trial.py','amvenc_avc.ko'}:
        raise ValueError("unexpected change to test inputs")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        shared=docs/'vdec-pscale-live/lab'
        shutil.copyfile(shared/'smoke.py',root/'smoke.py')
        shutil.copyfile(docs/'hcodec-idr/gop/viewer.html',root/'viewer.html')
        shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',root/'run_aba.py')
        with tarfile.open(docs/'hcodec-adaptive-bench.tar.gz') as tf:
            f=next(m for m in tf if m.name.removeprefix('./')=='soak/hc_trace.py')
            (root/'hc_trace.py').write_bytes(tf.extractfile(f).read())
        for name in ('trial.py','soak.py','test_trial.py','fixed.py','test_fixed.py'):
            shutil.copyfile(here/name,root/name)
        for n,digest in updated.items():
            if n.endswith(('.py','.html')) and hashlib.sha256((root/n).read_bytes()).hexdigest()!=digest:
                raise ValueError(n)
        run('python3','-B','test_trial.py',cwd=root)
        run('python3','-B','test_fixed.py',cwd=root)

def verify(name,mask):
    raw=gzip.decompress((here/(name+'.jsonl.gz')).read_bytes())
    rows=list(map(json.loads,raw.splitlines()))
    result=metrics.summarize(rows)
    if result['candidate']['capture']['mask']!=mask:raise ValueError(name)
    if json.dumps(result,indent=2,allow_nan=False)+'\n'!=(here/(name+'.json')).read_text():
        raise ValueError(name+' summary drift')
    for bad in (rows[:-1],
                [{**r,'mask':0} if r['kind']=='phase' else r for r in rows],
                [{**r,'count':0} if r['kind']=='setup' else r for r in rows],
                [r for r in rows if r['kind']!='force' or r['index']!=720],
                [{**r,'failed':r['failed']+1} if r['kind']=='cma' else r for r in rows],
                [{**r,'warnings':1} if r['kind']=='restored' else r for r in rows]):
        try:metrics.summarize(bad)
        except ValueError:continue
        raise ValueError("damaged results accepted")
    print(name,hashlib.sha256(raw).hexdigest())

def controls():
    import statistics
    for file,n in [('interrupted',1),('skip-interrupted',2),('joint-interrupted',2)]:
        rows=list(map(json.loads,gzip.open(here/(file+'.jsonl.gz'))))
        r=rows[-1]
        if r['kind']!='restored' or r['warnings']!=n or not all(r[k] for k in ('stock','uvc30','onekvm_unchanged')):
            raise ValueError(file)
        if n==2 and not any(x['kind']=='force' and x['index']==(2070 if file.startswith('skip') else 1620) and not x['applied'] for x in rows):
            raise ValueError('missed IDR absent')
        try:metrics.summarize(rows)
        except ValueError:continue
        raise ValueError('interrupted pair accepted')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        path='engine/src/source_switch.rs'
        (root/path).parent.mkdir(parents=True)
        with tarfile.open(docs/'hcodec-adaptive-bench.tar.gz') as tf:
            src=next(m for m in tf if m.name.removeprefix('./')=='soak/'+path)
            (root/path).write_bytes(tf.extractfile(src).read())
        run('git','apply',str(here/'fixed-engine.patch'),cwd=root)
        if b'take(234)' not in (root/path).read_bytes():raise ValueError('synthetic patch')
    if hashlib.sha256((here/'fixed.py').read_bytes()).hexdigest()!=(here/'fixed.manifest').read_text().split()[0]:
        raise ValueError('synthetic wrapper')
    *arms,r=list(map(json.loads,gzip.open(here/'fixed.jsonl.gz')))
    if r['kind']!='restored' or r['warnings'] or r['failed'] or not all(r[k] for k in ('stock','uvc30','onekvm_unchanged')):
        raise ValueError('fixed rollback')
    if [x['mask'] for x in arms]!=[0,1,2,4,7,0] or arms[0]['stream_sha256']!=arms[-1]['stream_sha256']:
        raise ValueError('control drift')
    for a in arms:
        w=a['windows']
        if len(w)!=12 or any(len(g)!=3 or g[0][0]!=32 for g in w):raise ValueError('windows')
        q,size,total,hw=zip(*(x[1] for x in w))
        if q!=tuple(g[1][0] for g in arms[0]['windows']):raise ValueError('P1 QP drift')
        print('fixed',a['mask'],a['stream_bytes'],statistics.mean(size),statistics.mean(total)/1e6,
              statistics.median(hw)/1e6,min(total)/1e6,sum(t*60>1e9 for t in total))

if __name__=='__main__':
    for line in (here/'records.sha256').read_text().splitlines():
        digest,file=line.split()
        if hashlib.sha256(gzip.decompress((here/(file+'.gz')).read_bytes())).hexdigest()!=digest:
            raise ValueError(file)
    sources()
    controls()
    for name,mask in [('me',1),('mb',2),('skip',4),('joint',7)]:
        verify(name,mask)
