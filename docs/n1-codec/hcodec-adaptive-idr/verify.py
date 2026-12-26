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
            run('git','apply',root/'pilot-retry.patch',cwd=q)
            run('sha256sum','-c',root/'pilot-adaptive.sha256',cwd=q)
        apply(root/'retry.patch')
        run('sha256sum','-c',root/'adaptive.sha256',cwd=d)
        run('python3','-B',root/'test_retry.py',cwd=d)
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
            run('git','apply','--check',root/p,cwd=d)
        apply(root/'engine.patch')
        run('sha256sum','-c',root/'engine.sha256',cwd=d)
        for p in (shared,docs/'hcodec-idr/gop',docs/'hcodec-forced',prior,base,root):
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

def fixed(k,policy,count):
    rows,sha=read(k)
    progress=rows[1]
    check(rows[0]['scene']==55 and rows[0]['policy']==policy and progress['frames']==count
          and progress['code']==int(count!=270) and rows[-1]['failed']==0,'unexpected stress result')
    attempts=[x for x in rows if x['kind']=='gxl_retry']
    result=dict(sha256=sha,policy=policy,frames=count,faults=faults(rows),retried=len(attempts),
                stopped=count!=270,warnings=rows[-1]['warnings'])
    if count==270:
        samples=rows[2]['samples']
        keys=samples[2::2]
        p1=samples[3::2]
        check([a[0] for a in keys]==list(range(9,270,9)) and len(p1)==len(keys),'key count')
        # The fixed trace ends at QBUF + whole-call duration. If that
        # window reaches P1, only accept a tail equal to P1's first QP.
        expected=[44] if policy&1 else [32,44]
        result["overlap"]=sum(len(a[5])>len(expected) for a in keys)
        check(all(a[2]==1 and b[2]==0 and b[0]==a[0]+1 and a[5] in (expected,expected+b[5][:1])
                  for a,b in zip(keys,p1)),'key or retry trace')
        check([x['seq'] for x in attempts]==(([0] if samples[0][-1]==[38,44] else [])+([a[0] for a in keys] if policy==2 else []))
              and len(attempts)==result['faults'] and result['warnings']==3*len(attempts),'unmatched retry')
        result.update(idr=stat(keys),p1=stat(p1))
    else:
        check(result['faults']==1 and not attempts,'missing fault')
        if k!=2:
            check(rows[-2]['kind']=='gxl_request' and rows[-2]['forced'] and rows[-2]['seq']==count,'request')
    return result

def live(k,policies):
    rows,sha=read(k)
    starts=[j for j,r in enumerate(rows) if r['kind']=='phase']
    ends=[j for j,r in enumerate(rows) if r['kind']=='complete']
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1],'incomplete pair')
    check(rows[-1]['warnings']==3*rows[-1]['accepted']==3*faults(rows),'unexpected warning')
    arms=[]
    for a,b,p in zip(starts,ends,policies):
        check(rows[a]['policy']==rows[b]['policy']==p,'wrong policy')
        arm=metrics.arm(rows[a:b+1],feedback=(k!=7))
        check(arm['capture']['retries']==faults(rows[a:b+1]),'retry accounting')
        arms.append(arm)
    return dict(sha256=sha,arms=arms)

def rounded(x):
    if isinstance(x,float):return round(x,5)
    if isinstance(x,dict):return {k:rounded(v) for k,v in x.items()}
    if isinstance(x,list):return list(map(rounded,x))
    return x
def counterfactual():
    """Replay v3 failed-arm decisions only. No new encode outcomes."""
    rows,_=read(7)
    rows=rows[max(i for i,r in enumerate(rows) if r['kind']=='phase'):]
    frames=[f for r in rows if r['kind']=='frames' for f in r['batch']]
    actual={r['seq'] for r in rows if r['kind']=='gxl_retry'}
    anchor=left=0
    flagged=[]
    learn=[]
    for r in rows:
        if r['kind']!='force' or not r['applied']:continue
        i=r['index']
        size=frames[i][3]
        check(size<300*1024,'unexpected high input')
        if abs(size-anchor)>anchor//200:left=0
        if left:
            left-=1
            flagged.append(i)
        elif frames[i][8]>=120000000:
            learn.append(i)
            anchor,left=size,8
    return dict(learn=learn,flagged=flagged,overlap=sorted(actual.intersection(flagged)),
                also_flagged=sorted(set(flagged)-actual))


def summary():
    tests={0:(0,9),1:(1,18),2:(2,9),3:(2,270),4:(3,270),5:(0,9),6:(1,270),8:(2,270),9:(3,270)}
    results={f'run{k}':fixed(k,p,n) for k,(p,n) in tests.items()}
    for k in (7,10):
        results[f'run{k}']=live(k,[2,3])
    results['offline_run7']=counterfactual()
    return json.dumps(rounded(results),indent=2,allow_nan=False)+'\n'

if __name__=='__main__':
    sources()
    check(summary()==(root/'summary.json').read_text(),"data or summary drift")
    print('PASS source reconstruction, retry gate, fixed inputs, live trials, rollback and summary')
