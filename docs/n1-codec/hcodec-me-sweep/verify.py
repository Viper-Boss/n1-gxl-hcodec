"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import sys
sys.dont_write_bytecode=True
import metrics

root=Path(__file__).resolve().parent
docs=root.parent
prior=docs/'hcodec-me'
base=docs/'hcodec-eio'
sweep=docs/'hcodec-qp-sweep'
adaptive=docs/'hcodec-adaptive-idr'

def check(cond,why):
    if not cond:raise ValueError(why)

def run(*args,cwd=root):
    subprocess.run(args,cwd=cwd,check=True)

def sources():
    run('sh','check_patch.sh',cwd=prior)
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        (d/'venc-h264').mkdir()
        for line in (prior/'source.sha256').read_text().splitlines():
            _,n=line.split()
            src=(docs.parent.parent if n.startswith('venc-h264') else prior)/n
            (d/n).write_bytes(src.read_bytes().replace(b'\r\n',b'\n'))
        def apply(p):
            patch=d/'overlay.patch'
            patch.write_bytes(p.read_bytes().replace(b'\r\n',b'\n'))
            p=patch
            run('git','apply','--check',p,cwd=d)
            run('git','apply',p,cwd=d)
        for p in (docs/'n1-gxl-h264-planar-input-experimental.patch',
                  docs/'hcodec-idr/hcodec-idr-control.patch',
                  docs/'hcodec-forced/forced-idr.patch',prior/'p1-me-mb-skip.patch'):
            apply(p)
        apply(base/'diagnostic.patch')
        run('sha256sum','-c',base/'diagnostic.sha256',cwd=d)
        apply(base/'forced-floor.patch')
        run('sha256sum','-c',base/'candidate.sha256',cwd=d)
        run('python3','-B',base/'test_floor.py',d/'venc-h264/venc_v4l2.c')
        with tempfile.TemporaryDirectory() as tmp:
            q=Path(tmp)
            shutil.copytree(d/'venc-h264',q/'venc-h264')
            shutil.copyfile(d/'build.sh',q/'build.sh')
            run('git','apply',adaptive/'pilot-retry.patch',cwd=q)
            run('sha256sum','-c',adaptive/'pilot-adaptive.sha256',cwd=q)
        apply(adaptive/'retry.patch')
        run('sha256sum','-c',adaptive/'adaptive.sha256',cwd=d)
        run('python3','-B',adaptive/'test_retry.py',cwd=d)
        apply(sweep/'p1.patch')
        run('sha256sum','-c',sweep/'source.sha256',cwd=d)
        apply(docs/'hcodec-inside/progress.patch')
        run('sha256sum','-c',docs/'hcodec-inside/source.sha256',cwd=d)
        apply(root/'threshold.patch')
        run('sha256sum','-c',root/'source.sha256',cwd=d)
        run('python3','-B',sweep/'test_p1.py',cwd=d)
        run('python3','-B',root/'test_fields.py',cwd=d)
        for archive,prefix,target in (('n1-codec-source.tar.gz','engine',d/'engine'),
                                      ('hcodec-adaptive-bench.tar.gz','soak',d)):
            with tarfile.open(docs/archive) as t:
                for m in t:
                    name=m.name.removeprefix('./')
                    if not m.isfile() or not name.startswith(prefix+'/'):continue
                    path=target/name[len(prefix)+1:]
                    check(path.resolve().is_relative_to(target),"archive path")
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes(t.extractfile(m).read())
        shared=docs/'vdec-pscale-live/lab'
        shutil.copyfile(shared/'parallel.rs',d/'engine/src/parallel.rs')
        for patch in (docs/'hcodec-idr/lab-refresh.patch',docs/'hcodec-forced/schedule.patch',
                      prior/'fixed-engine.patch',base/'stress.patch'):
            apply(patch)
        for p in ['v2-engine.patch','v3-engine.patch']:
            run('git','apply','--check',adaptive/p,cwd=d)
        apply(adaptive/'engine.patch')
        run('sha256sum','-c',adaptive/'engine.sha256',cwd=d)
        for p in (shared,docs/'hcodec-idr/gop',docs/'hcodec-forced',prior,base,adaptive,sweep,root):
            for f in p.glob('*'):
                if f.suffix in ('.py','.html'):shutil.copyfile(f,d/f.name)
        shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',d/'run_aba.py')
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

def read(k):
    raw=gzip.decompress((root/f'run{k}.jsonl.gz').read_bytes())
    rows=list(map(json.loads,raw.splitlines()))
    end=rows[-1]
    check(end['kind']=='restored' and end['stock'] and end['uvc30'] and end['onekvm_unchanged'],'restore')
    return rows,hashlib.sha256(raw).hexdigest()

def faults(rows):
    pairs=[x for x in rows if x['kind']=='gxl_fault']
    check(len(pairs)%2==0,'missing fault sample')
    for a,b in zip(pairs[::2],pairs[1::2]):
        check(a['sample']==0 and b['sample']==1 and a['bytes']==b['bytes'],'movement')
        for v in (a,b):
            check((v['cmd'],v['wait'],v['sw'],v['hw'],v['output'])==(3,0,3,5,0)
                  and 0<v['bytes']<v['capacity']==1048576,'unexpected failure')
    return len(pairs)//2

def stat(group):
    ts=[a[4]/1e6 for a in group]
    return dict(n=len(ts),mean_ms=statistics.mean(ts),peak_ms=max(ts),
                late=sum(t>1000/60 for t in ts),mean_bytes=statistics.mean(a[3] for a in group))

def fixed(k,code):
    rows,sha=read(k)
    phase=rows[0]
    q,transition=40,0
    check(phase["mask"]==code-400,"fixed mask")
    check((phase['floor'],phase['transition'])==(q,transition) and phase['policy']==2,'fixed settings')
    check(rows[1]['frames']==270 and rows[1]['code']==0 and rows[-1]['failed']==0,'incomplete')
    counts=next(x for x in rows if x['kind']=='counts')
    check(counts['raw']==counts['hits'][-1]==0 and phase['mask'] in (64,80,96,128,160),'probe missing')
    s=next(x['samples'] for x in rows if x['kind']=='keys')
    check(len(s)==270,'fixed count')
    retries={r['seq']:[r['first'],r['qp']] for r in rows if r['kind']=='gxl_retry'}
    check(len(retries)==faults(rows) and rows[-1]['warnings']==3*len(retries),'fixed faults')
    for i,(index,origin,key,size,ns,probes) in enumerate(s):
        check(index==i and origin=='VC'[i%2] and key==int(i%9==0) and ns>0 and size>0,'cadence')
        if key:
            first=q if i else 38
            check(probes==([first,44] if i in retries else [first]),'IDR QP')
            if i in retries:check(first<44 and probes==retries[i],'wrong retry')
        else:check(len(probes)==1 and i not in retries,'P probe')
    frames=[[x[1],x[2],x[3]]+[None]*10+[x[-1][-1]] for x in s]
    changed=metrics.replay(frames,240,list(range(9,270,9)),transition)
    keys=s[9::9]
    p1=s[10::9]
    hw=next(x['p1_hw_ns'] for x in rows if x['kind']=='keys')
    check(len(hw)==30 and all(0<h<=a[4] for h,a in zip(hw,s[1::9])),'fixed P1 timing')
    hw=hw[1:]
    ok=[x for x in keys if x[0] not in retries]
    return dict(sha256=sha,mask=phase['mask'],hw_ms=statistics.mean(hw)/1e6,hw_late=sum(t*60>1e9 for t in hw),hw_peak_ms=max(hw)/1e6,qp=q,transition=transition,startup_retry=0 in retries,
                retried=29-len(ok),retry_cpu=sum(x[1]=='C' and x[0] in retries for x in keys),
                idr=stat(keys),direct=stat(ok) if ok else None,p1=stat(p1),p2=stat(s[11::9]),
                changed=len(changed),p1_qp=statistics.mean(x[-1][0] for x in p1),
                p1_to_p5_ms=statistics.mean(sum(x[4] for x in s[i+1:i+6]) for i in range(9,270,9))/1e6)

def live(k,policies):
    rows,sha=read(k)
    starts=[j for j,r in enumerate(rows) if r['kind']=='phase']
    ends=[j for j,r in enumerate(rows) if r['kind']=='complete']
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1],'incomplete pair')
    stops=[r for r in rows if r['kind']=='streamoff']
    check(len(stops)==rows[-1]['streamoff'] and all(0<=r['after_us']<=min(250000,r['exit_us']) for r in stops),'UVC window')
    check(rows[-1]['warnings']-len(stops)==3*rows[-1]['accepted']==3*faults(rows),'unexpected warning')
    arms=[]
    for a,b,p in zip(starts,ends,policies):
        for r in (rows[a],rows[b]):
            check(r['policy']==2 and (r['floor'],r['transition'],r['mask'])==(40,0,p-400),'wrong policy')
        arm=metrics.arm(rows[a:b+1])
        check(arm['capture']['retries']==faults(rows[a:b+1]),'retry accounting')
        arm['capture']['streamoff']=[r['after_us'] for r in rows[a:b+1] if r['kind']=='streamoff']
        check(len(arm['capture']['streamoff'])<=1 and (not arm['capture']['streamoff'] or not arm['capture']['gaps']),'unclean exit')
        check(not any(x["kind"]=="inside" for x in rows[a:b+1]),"unexpected markers")
        frames=[f for row in rows[a:b+1] if row["kind"]=="frames" for f in row["batch"]]
        p1=[frames[i+1] for i in range(720,3601,90)]
        check(len(p1)==33 and all(not f[1] and f[11] for f in p1),"P1 trace")
        arm['p1_qp16']={name:metrics.frame_stats([f for f in p1 if f[13]==16 and f[0] in name])
                        for name in ('C','V','CV')}
        arm['p1_hw_peak_ms']=max(f[11] for f in p1)/1e6
        arm['p1_hw_p95_ms']=metrics.p95([f[11] for f in p1])/1e6
        arms.append(arm)
    return dict(sha256=sha,arms=arms)

def rounded(x):
    if isinstance(x,float):return round(x,5)
    if isinstance(x,dict):return {k:rounded(v) for k,v in x.items()}
    if isinstance(x,list):return list(map(rounded,x))
    return x


FIXED={0:464,1:480,2:496,3:528,4:560}
LIVE={5:[464,480],6:[496,528],7:[560,464]}
EXCLUDED={}

def incomplete(k,reason):
    rows,sha=read(k)
    return dict(sha256=sha,excluded=reason,complete=[x['floor'] for x in rows if x['kind']=='complete'],
                warnings=rows[-1]['warnings'],recoveries=rows[-1].get('accepted',0))

def summary():
    dataset={f'run{k}':fixed(k,code) for k,code in FIXED.items()}
    for k,pair in LIVE.items():
        dataset[f'run{k}']=live(k,pair)
    for k,reason in EXCLUDED.items():
        dataset[f'run{k}']=incomplete(k,reason)
    return json.dumps(rounded(dataset),indent=2,allow_nan=False)+'\n'

if __name__=='__main__':
    from chart import chart
    sources()
    check(summary()==(root/'summary.json').read_text(),"summary mismatch")
    check(chart(json.loads(summary()),LIVE)==(root/"threshold.svg").read_text(),"chart drift")
    print("PASS fixed stress, camera arms, retries, QP replay, recovery and summary")
