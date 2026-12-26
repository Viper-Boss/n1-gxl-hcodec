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
        apply(root/'progress.patch')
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
    check(counts['raw']==counts['hits'][-1] and bool(counts['raw'])==bool(phase['mask']&32),'probe missing')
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
    ok=[x for x in keys if x[0] not in retries]
    return dict(sha256=sha,mask=phase['mask'],profile=inside(rows,list(range(9,270,9)),False) if phase['mask']&32 else None,qp=q,transition=transition,startup_retry=0 in retries,
                retried=29-len(ok),retry_cpu=sum(x[1]=='C' and x[0] in retries for x in keys),
                idr=stat(keys),direct=stat(ok) if ok else None,p1=stat(p1),p2=stat(s[11::9]),
                changed=len(changed),p1_qp=statistics.mean(x[-1][0] for x in p1),
                p1_to_p5_ms=statistics.mean(sum(x[4] for x in s[i+1:i+6]) for i in range(9,270,9))/1e6)

def detail(rows,indices):
    segments=[]
    end_rows=[]
    missed=total=tail=0
    worst_gap=0
    zero_vlc=zero_dblk=zero_me=agree=0
    for i in indices:
        r=rows[i]
        hw=r['hw']
        # The worker can wake a little after the interrupt.
        pts=[p for p in r['samples'] if p[0]<hw]
        tail+=len(r['samples'])-len(pts)
        check(pts and all(a[0]<b[0] for a,b in zip(pts,pts[1:])),'time order')
        worst_gap=max(worst_gap,max(b[0]-a[0] for a,b in zip(pts,pts[1:])))
        total+=len(pts)
        zero_vlc+=sum(p[1]==0 for p in pts)
        zero_dblk+=sum(p[2]==0 for p in pts)
        zero_me+=sum(p[5]==0 for p in pts)
        agree+=sum(abs((p[3]&255)-(p[4]&255))<=1 for p in pts)
        # Infer x,y from the 120 x 68 MB grid. Ignore a whole broken
        # trajectory rather than sorting or interpolating a reset away.
        ys=[p[3]&255 for p in pts]
        if any((p[3]>>8)>=120 for p in pts) or ys!=sorted(ys) or ys[0]>=17 or not 51<=ys[-1]<68:
            missed+=1
            continue
        edge=[next(p[0] for p in pts if p[3]&255>=y) for y in (17,34,51)]
        bounds=[r['setup'][2],*edge,hw]
        check(bounds==sorted(bounds),'row order')
        segments.append([b-a for a,b in zip(bounds,bounds[1:])])
        if ys[-1]==67:
            end_rows.append(hw-next(p[0] for p in pts if p[3]&255==67))
    avg=statistics.mean
    check(len(segments)>0,'no valid progress')
    return dict(n=len(indices),valid=len(segments),excluded=missed,pre_irq_samples=total,
                post_irq_excluded=tail,largest_gap_ms=worst_gap/1e6,
                zero_vlc=zero_vlc,zero_dblk=zero_dblk,zero_me=zero_me,ie_within_row=agree,
                hw_ms=avg(rows[i]['hw'] for i in indices)/1e6,
                setup_us=[avg(rows[i]['setup'][j] for i in indices)/1e3 for j in range(3)],
                swap_us=avg(rows[i]['swap'] for i in indices)/1e3,
                bands_ms=[avg(z)/1e6 for z in zip(*segments)],
                row67_n=len(end_rows),row67_ms=avg(end_rows)/1e6 if end_rows else None)

def inside(raw,keys,live):
    events={r['index']:r for r in raw if r['kind']=='inside'}
    for t in events.values():
        prot,ref,issue=t['setup']
        check(0<=prot+ref<=issue<t['hw'] and t['swap']>=0,'setup timing')
        check(0<len(t['samples'])<=100 and all(len(p)==7 for p in t['samples']),'sample shape')
    check(len(events)==sum(x['kind']=='inside' for x in raw),'duplicate trace')
    if not live:
        check(set(events)=={i for i in range(270) if i%9<3},'missing synthetic trace')
    else:
        frames=[f for r in raw if r['kind']=='frames' for f in r['batch']]
        for i,t in events.items():
            if frames[i][11] is not None:check(frames[i][11]==t['hw'],'IRQ drift')
    return {name:detail(events,[i+j for i in keys]) for name,j in
            [('IDR',0),('P1',1),('P2',2)]+([('P30',30)] if live else [])}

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
            check(r['policy']==2 and (r['floor'],r['transition'],r['mask'])==((44,0,32) if p==444 else (40,0,p-400)),'wrong policy')
        arm=metrics.arm(rows[a:b+1],missing=(956,) if k==12 and p==400 else ())
        check(arm['capture']['retries']==faults(rows[a:b+1]),'retry accounting')
        arm['capture']['streamoff']=[r['after_us'] for r in rows[a:b+1] if r['kind']=='streamoff']
        check(len(arm['capture']['streamoff'])<=1 and (not arm['capture']['streamoff'] or not arm['capture']['gaps']),'unclean exit')
        if rows[a]['mask']&32:
            arm['profile']=inside(rows[a:b+1],list(range(720,3601,90)),True)
        else:
            check(not any(x["kind"]=="inside" for x in rows[a:b+1]),"unexpected markers")
            arm['profile']=None
        arms.append(arm)
    return dict(sha256=sha,arms=arms)

def rounded(x):
    if isinstance(x,float):return round(x,5)
    if isinstance(x,dict):return {k:rounded(v) for k,v in x.items()}
    if isinstance(x,list):return list(map(rounded,x))
    return x


FIXED={2:432,3:400,4:433,5:434,6:440,7:448,8:432}
LIVE={9:[432,444],10:[432,440],11:[432,434],12:[408,400]}
EXCLUDED={0:"Earlier four-probe limit excluded sampling marker",1:"Instrumentation check confirmed zero marker hits"}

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
    check(chart(json.loads(summary()),LIVE)==(root/"progress.svg").read_text(),"chart drift")
    print("PASS fixed stress, camera arms, retries, QP replay, recovery and summary")
