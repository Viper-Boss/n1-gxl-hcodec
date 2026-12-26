"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import sys
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
previous=root.parent/'hcodec-me-sched'
tail=root.parent/'hcodec-tail320'
sys.path.insert(0,str(tail))
import verify as replay
import metrics
docs=root.parent
prior=docs/'hcodec-me'
base=docs/'hcodec-eio'
sweep=docs/'hcodec-qp-sweep'
adaptive=docs/'hcodec-adaptive-idr'
egress=docs/'hcodec-egress'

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
        apply(docs/'hcodec-me-sweep/threshold.patch')
        run('sha256sum','-c',docs/'hcodec-me-sweep/source.sha256',cwd=d)
        apply(egress/'capture-only.patch')
        run('git','apply','--reverse',egress/'capture-only.patch',cwd=d)
        apply(egress/'return.patch')
        run('sha256sum','-c',egress/'source.sha256',cwd=d)
        apply(previous/'me-high.patch')
        run('sha256sum','-c',previous/'source.sha256',cwd=d)
        apply(tail/'tail-kernel.patch')
        run('sha256sum','-c',tail/'source.sha256',cwd=d)
        apply(root/'allp320.patch')
        run('sha256sum','-c',root/'source.sha256',cwd=d)
        run('python3','-B',root/'test_gate.py',cwd=d)
        run('python3','-B',sweep/'test_p1.py',cwd=d)
        run('python3','-B',previous/'test_fields.py',cwd=d)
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
        apply(egress/'queue-only.patch')
        run('git','apply','--reverse',egress/'queue-only.patch',cwd=d)
        apply(egress/'egress-engine.patch')
        run('sha256sum','-c',egress/'engine.sha256',cwd=d)
        for p in (shared,docs/'hcodec-idr/gop',docs/'hcodec-forced',prior,base,adaptive,sweep,egress):
            for f in p.glob('*'):
                if f.suffix in ('.py','.html'):shutil.copyfile(f,d/f.name)
        shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',d/'run_aba.py')
        apply(previous/'worker.patch')
        apply(tail/'tail-engine.patch')
        run('sha256sum','-c',tail/'engine.sha256',cwd=d)
        apply(tail/'tail-lab.patch')
        shutil.copyfile(tail/'replay.py',d/'replay.py')
        apply(root/'scope-lab.patch')
        edges=(root/'text-edges.json').read_text().strip()
        check(len(json.loads(edges))==6302,"edge mask")
        viewer=d/'viewer.html'
        viewer.write_bytes(viewer.read_text().replace('@@TEXT_EDGES@@',edges).encode())
        before=dict(reversed(line.split()) for line in (tail/'manifest').read_text().splitlines())
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name not in ('trial.py','amvenc_avc.ko','viewer.html'):
                check(before[name]==digest,'unintended change '+name)
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

def describe(frames):
    check(frames and all(f[11] is not None and f[13] is not None for f in frames),'hardware pairing')
    a=metrics.frame_stats(frames)
    a['hardware']=replay.stats([f[11]/1e6 for f in frames])
    a['hw_p99_ms']=sorted(f[11] for f in frames)[(99*len(frames)+99)//100-1]/1e6
    a['qp_range']=[min(f[13] for f in frames),max(f[13] for f in frames)]
    a['qp51']=sum(f[13]==51 for f in frames)
    a['regular_bytes']=sum(f[2] for f in frames)
    return a

def text_stats(samples):
    for r in samples:
        check(len(r['text'])==5 and r['text'][:2]==[6302,531619],"text samples")
    n,ref,signed,error,flips=map(sum,zip(*(r['text'] for r in samples)))
    return dict(samples=len(samples),contrast=signed/ref,mae=error/n,flat_reversed=flips/n)

def arm(rows,scope):
    phase,end=rows[0],rows[-1]
    check(phase['tail']==0 and phase['level']=='0','tail defaults')
    for r in (phase,end):
        check([r[k] for k in ('extend','mask','mode','vm','depth','pause','pin','boost','policy','floor','transition','forced_cap','cap','protect')]==
               [scope,320,3,1,8,0,0,0,2,40,0,32,34,1],'treatment')
    workers=[r for r in rows if r['kind']=='worker']
    check([r['start'] for r in workers]==[1,0] and all(r['cpus']==[0,1,2,3] and r['nice']==r['policy']==0 for r in workers),'scheduling')
    frames=[x for r in rows if r['kind']=='frames' for x in r['batch']]
    markers=[r for r in rows if r['kind']=='setup']
    ordinary=[i for i,f in enumerate(frames) if i and not f[1] and not frames[i-1][1]]
    check(len(markers)==1 and markers[0]['ordinary']==len(ordinary) and markers[0]['writes']==scope*len(ordinary),'writes')
    out=metrics.arm(rows)
    check(out['capture']['retries']==replay.faults(rows),'retry counts')
    out.update(extend=scope,setup=markers[0],**replay.parts(rows,frames))
    out['split']=replay.split(rows,frames,0)
    common=[frames[i] for i in ordinary if 720<=i<=2075]
    out['ordinary']=describe(common)
    out['full']=describe([frames[i] for i in ordinary])
    out['by_decoder']={s:describe([f for f in common if f[0]==s]) for s in 'CV'}
    out['different_path']=describe([frames[i] for i in ordinary if 720<=i<=2075 and frames[i-1][0]!=frames[i][0]])
    out['same_path']=describe([frames[i] for i in ordinary if 720<=i<=2075 and frames[i-1][0]==frames[i][0]])
    check(len(common)==out['split']['regular_hw']['n'],'ordinary coverage')
    qs=[r for r in rows if r['kind']=='browser' and r.get('q') and r['skew']<=1]
    p30=[r for r in qs if r['index'] in range(750,2101,90)]
    check(len(qs)>0 and len(p30)>0,'quality')
    import math
    out['low_samples']=[dict(index=r['index'],path=frames[r['index']][0],qp=frames[r['index']][13],
               skew_ms=r['skew'],psnr=10*math.log10(65025*130560/r['q'][1]))
               for r in qs if 65025*130560 < 100*r['q'][1]]
    from collections import Counter
    def longest_outside_hw(f):
        return max(dict(entry=f[9],prep=f[10],irq_return=f[12],remaining=f[5]-sum(f[9:13])).items(),key=lambda x:x[1])[0]
    out['ordinary_late_largest']=dict(Counter(longest_outside_hw(f) for f in common if f[5]*60>10**9))
    out['text']=text_stats(qs)
    out['text_p30']=text_stats(p30)
    out['common_late']=sorted([dict(index=i,path=frames[i][0],qp=frames[i][13],hw=frames[i][11]/1e6,
            call=frames[i][5]/1e6,bytes=frames[i][2]) for i in ordinary if 720<=i<=2075],
            key=lambda x:x['call'],reverse=True)[:8]
    return out

def run_pair(k,order):
    raw=gzip.decompress((root/f'run{k}.jsonl.gz').read_bytes())
    rows=list(map(json.loads,raw.splitlines()))
    end=rows[-1]
    check(end['kind']=='restored' and end['stock'] and end['uvc30'] and end['onekvm_unchanged'],'restore')
    check(end['warnings']==3*end['accepted']==3*replay.faults(rows),'warnings')
    starts=[i for i,r in enumerate(rows) if r['kind']=='phase']
    ends=[i for i,r in enumerate(rows) if r['kind']=='complete']
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1] and sorted(order)==[0,1],'pair')
    arms=[arm(rows[a:b+1],s) for a,b,s in zip(starts,ends,order)]
    return dict(sha256=hashlib.sha256(raw).hexdigest(),arms=arms,restored=end)


def cohort(scope):
    common=[]
    all_p=[]
    group=[]
    for k,order in PAIRS.items():
        rows=replay_read(k)
        a=[i for i,r in enumerate(rows) if r['kind']=='phase'][order.index(scope)]
        b=next(i for i in range(a,len(rows)) if rows[i]['kind']=='complete')
        arm_rows=rows[a:b+1]
        fs=[f for r in arm_rows if r["kind"]=="frames" for f in r["batch"]]
        group.append([r for r in arm_rows if r['kind']=='browser' and r.get('q') and r['skew']<=1])
        for i,f in enumerate(fs):
            if i and not fs[i-1][1] and not f[1]:
                all_p.append(f)
                if 720<=i<=2075:common.append(f)
    samples=sum(group,[])
    p30=[r for r in samples if r['index'] in range(750,2101,90)]
    def score(q):
        import math
        single=[10*math.log10(65025*130560/r['q'][1]) for r in q]
        return dict(luma=metrics.quality(q),text=text_stats(q),median=statistics.median(single),
                    minimum=min(single),under20=sum(x<20 for x in single))
    return dict(window=describe(common),full=describe(all_p),quality=score(samples),p30=score(p30))

def replay_read(k):
    return list(map(json.loads,gzip.decompress((root/f'run{k}.jsonl.gz').read_bytes()).splitlines()))

def matched():
    from collections import defaultdict,Counter
    bins=[defaultdict(list),defaultdict(list)]
    for k in PAIRS:
     for r in replay_read(k):
      if r['kind']=='phase':fs=[];on=r['extend']
      if r['kind']=='frames':fs+=r['batch']
      if r['kind']=='complete':
       for i in range(720,2076):
        a,b=fs[i-1],fs[i]
        if a[1] or b[1] or b[13]!=51:continue
        bins[on][a[0],a[3],b[0],b[3]].append(b)
    keys=bins[0].keys() & bins[1].keys()
    w={k:min(len(bins[0][k]),len(bins[1][k])) for k in keys}
    def averages(g):
     return [sum(w[k]*statistics.mean(f[j] for f in g[k]) for k in keys)/sum(w.values())/(1e6 if j!=2 else 1) for j in [11,5,2]]
    return dict(groups=len(keys),weight=sum(w.values()),hw_ms_call_ms_bytes=[averages(g) for g in bins])

def summary():
    raw=gzip.decompress((tail/'scene.bin.gz').read_bytes())
    check(hashlib.sha256(raw).hexdigest()=='42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a','input hash')
    results={str(k):run_pair(k,order) for k,order in PAIRS.items()}
    if PAIRS:results["pooled"]={str(s):cohort(s) for s in (0,1)}
    if len(PAIRS)==2:results['matched_qp51']=matched()
    return json.dumps(replay.rounded(results),indent=2,allow_nan=False)+'\n'

PAIRS={0:[0,1],1:[1,0]}
if __name__=='__main__':
    import runpy
    chart=runpy.run_path(str(root/'chart.py'))['chart']
    sources()
    check(chart(json.loads(summary()))==(root/"allp.svg").read_text(),"chart drift")
    check(summary()==(root/'summary.json').read_text(),'summary drift')
    print('PASS kernel, counter, fixture, browser, timing, stability and restoration')
