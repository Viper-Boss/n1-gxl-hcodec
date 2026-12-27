"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import sys
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
old=root.parent/'hcodec-edge16'
prior_run=root.parent/'hcodec-ordinary-sweep'
baseline=root.parent/'hcodec-allp320'
previous=root.parent/'hcodec-me-sched'
tail=root.parent/'hcodec-tail320'
sys.path.insert(0,str(tail))
import verify as replay
look=root.parent/'hcodec-look'
sys.path.insert(0,str(look))
sys.path.insert(0,str(root))
import notify_metrics as metrics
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
    parent=root.parent/"hcodec-pressure"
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
        apply(baseline/'allp320.patch')
        run('sha256sum','-c',baseline/'source.sha256',cwd=d)
        apply(prior_run/'ordinary.patch')
        run('sha256sum','-c',prior_run/'source.sha256',cwd=d)
        apply(old/'reference.patch')
        apply(old/'qp50.patch')
        run('sha256sum','-c',old/'source.sha256',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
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
        apply(baseline/'scope-lab.patch')
        apply(prior_run/'lab.patch')
        apply(old/'lab.patch')
        apply(prior_run/'tap.patch')
        run('sha256sum','-c',prior_run/'engine.sha256',cwd=d)
        apply(old/'cpu.patch')
        run('sha256sum','-c',old/'engine.sha256',cwd=d)
        edges=(baseline/'text-edges.json').read_text().strip()
        check(len(json.loads(edges))==6302,"edge mask")
        viewer=d/'viewer.html'
        viewer.write_bytes(viewer.read_text().replace('@@TEXT_EDGES@@',edges).encode())
        before=dict(reversed(line.split()) for line in (prior_run/'manifest').read_text().splitlines())
        for line in (old/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name not in ('trial.py','amvenc_avc.ko','soak.py','hc_trace.py','n1-codec-engine-arm64','choice'):
                check(before[name]==digest,'unintended change '+name)
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        apply(old/'lean.patch')
        for line in (old/'lean.manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        rate=root.parent/'hcodec-rate'
        apply(rate/'budget.patch')
        run('sha256sum','-c',rate/'source.sha256',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
        run('git','apply','--reverse',old/'cpu.patch',cwd=d)
        apply(rate/'pool.patch')
        run('sha256sum','-c',rate/'engine.sha256',cwd=d)
        apply(rate/'lab.patch')
        for line in (rate/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        apply(rate/'filter.patch')
        run('sha256sum','-c',rate/'filter.sha256',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
        apply(rate/'filter-lab.patch')
        for line in (rate/'filter.manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        mb=root.parent/'hcodec-mb'
        apply(mb/'mb.patch')
        run('sha256sum','-c',mb/'source.sha256',cwd=d)
        run('python3','-B',mb/'test_mb.py',baseline/'text-edges.json',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
        apply(mb/'lab.patch')
        for line in (mb/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        apply(mb/'inter.patch')
        run('sha256sum','-c',mb/'inter.sha256',cwd=d)
        run('python3','-B',mb/'test_inter.py',baseline/'text-edges.json',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
        apply(mb/'inter-lab.patch')
        for line in (mb/'inter.manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        apply(mb/'reserve.patch')
        run('sha256sum','-c',mb/'reserve.sha256',cwd=d)
        run('python3','-B',mb/'test_inter.py',baseline/'text-edges.json',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
        apply(mb/'reserve-lab.patch')
        for line in (mb/'reserve.manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        apply(look/'look.patch')
        run('sha256sum','-c',look/'source.sha256',cwd=d)
        run('python3','-B',look/'test_look.py',cwd=d)
        run('python3','-B',prior_run/'test_gate.py',cwd=d)
        apply(look/'lab.patch')
        for line in (look/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        pace=root.parent/'hcodec-pace'
        apply(pace/'pace.patch')
        run('sha256sum','-c',pace/'pace.sha256',cwd=d)
        apply(pace/'lab.patch')
        for line in (pace/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        wake=root.parent/'hcodec-wake'
        apply(wake/'wake.patch')
        for line in (wake/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        run('python3','-B',wake/'test_wake.py',d,cwd=d)

        apply(wake/'unbound.patch')
        for line in (wake/'unbound.manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        cma=root.parent/'hcodec-cma'
        apply(cma/'kernel.patch')
        apply(cma/'lab.patch')
        for manifest in ('kernel.sha256','manifest'):
            for line in (cma/manifest).read_text().splitlines():
                digest,name=line.split()
                if name.endswith(('.py','.html','.c','.h')):
                    check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        run('python3','-B',cma/'test_cma.py',d,cwd=d)

        notify=root.parent/'hcodec-notify'
        apply(notify/'engine.patch')
        run('sha256sum','-c',notify/'engine.sha256',cwd=d)
        apply(notify/'kernel.patch')
        apply(notify/'lab.patch')
        for manifest in ('kernel.sha256','manifest'):
            for line in (notify/manifest).read_text().splitlines():
                digest,name=line.split()
                if name.endswith(('.py','.html','.c','.h')):
                    check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        run('python3','-B',notify/'test_notify.py',d,cwd=d)
        apply(notify/'wide.patch')
        hashes=lambda f:dict(reversed(row.split()) for row in (notify/f).read_text().splitlines())
        before,after=map(hashes,('manifest','wide.manifest'))
        check(before.keys()==after.keys() and {k for k in before if before[k]!=after[k]}=={'choice','hc_trace.py'},'unexpected binary change')
        check(hashlib.sha256((d/'hc_trace.py').read_bytes()).hexdigest()==after['hc_trace.py'],'widened timing')
        run('python3','-B',notify/'test_notify.py',d,'--wide',cwd=d)

        apply(parent/'engine.patch')
        run('sha256sum','-c',parent/'engine.sha256',cwd=d)
        apply(parent/'kernel.patch')
        apply(parent/'lab.patch')
        for manifest in ('kernel.sha256','manifest'):
            for line in (parent/manifest).read_text().splitlines():
                digest,name=line.split()
                if name.endswith(('.py','.html','.c','.h')):
                    check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        run('python3','-B',parent/'test_pressure.py',d,cwd=d)
        run('python3','-B',parent/'test_ring.py',d,cwd=d)
        if shutil.which('node'):
            run('python3','-B',parent/'test_viewer.py',d,cwd=d)
        else:
            print('SKIP viewer counter simulation (requires Node.js)')


        y=docs/'hcodec-yield'
        apply(y/'kernel.patch')
        apply(y/'engine.patch')
        apply(y/'lab.patch')
        for f in ('engine.sha256','kernel.sha256'):
            run('sha256sum','-c',y/f,cwd=d)
        for line in (y/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        run('python3','-B',y/'test_roles.py',d,cwd=d)
        run('python3','-B',parent/'test_pressure.py',d,cwd=d)

        apply(y/'adjacent.patch')
        parent_hashes={n:h for h,n in (x.split() for x in (y/'manifest').read_text().splitlines())}
        final_hashes={n:h for h,n in (x.split() for x in (y/'adjacent.manifest').read_text().splitlines())}
        check(parent_hashes.keys()==final_hashes.keys() and
              {n for n in parent_hashes if parent_hashes[n]!=final_hashes[n]}=={'choice','trial.py','hc_trace.py'},'repeat changes')
        for n in ('trial.py','hc_trace.py'):
            check(hashlib.sha256((d/n).read_bytes()).hexdigest()==final_hashes[n],n)
        run('python3','-B','test_trial.py',cwd=d)
        run('python3','-B',parent/'test_pressure.py',d,cwd=d)

        for f in ('kernel','engine','lab'):
            apply(docs/'hcodec-phase'/(f+'.patch'))
        for f in ('kernel','engine','lab'):
            apply(docs/'hcodec-event'/(f+'.patch'))
        apply(root/'kernel.patch')
        apply(root/'engine.patch')
        apply(root/'lab.patch')
        for f in ('engine.sha256','kernel.sha256'):
            run('sha256sum','-c',root/f,cwd=d)
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        run('python3','-B',root/'test_groups.py',d,cwd=d)
        run('python3','-B',parent/'test_pressure.py',d,cwd=d)

CATEGORIES=['hard','net','soft','work','kernel','own','user','idle']

def pressure(rows,fs,scope):
    from collections import Counter
    def batch(k):return [x for r in rows if r['kind']==k for x in r['batch']]
    flow={x[0]:x for x in batch('flow')}
    obs=batch('occupancy')
    check([r[0] for r in obs]==list(flow),'occupancy indices')
    late={i for i in flow if fs[i][5]>16670000}
    flags=Counter()
    matched=[]
    for x in obs:
        i,flag,elapsed,*times=x
        check(len(times)==8 and min(times)>=0,'CPU classes')
        status=flag&255
        check(status in (0,1,2,3,4),'state')
        if status!=1:
            flags[str(status)]+=1
            continue
        check(0<=flag>>8<4 and sum(times)==elapsed,'interrupt balance')
        w,on=flow[i][4:6]
        if w is None or on is None or abs(on-w-elapsed)>25000:
            flags["unpaired"]+=1
            continue
        matched.append(x)
    # An entire CPU classified as hard IRQ is a trace setup failure.
    for cpu in range(4):
        cpu_rows=[x for x in matched if x[1]>>8==cpu]
        check(len(cpu_rows)>10 and sum(x[3] for x in cpu_rows)<sum(x[2] for x in cpu_rows),
              'insufficient CPU coverage or stale IRQ state')
    def occupancy(part):
        us=[sum(v)/1e6 for v in zip(*(r[3:] for r in part))] if part else [0]*8
        total=sum(us)
        dominant=Counter(CATEGORIES[max(range(8),key=lambda i:x[3+i])] for x in part)
        return dict(n=len(part),wait_ms=total,ms=dict(zip(CATEGORIES,us)),
                    share={k:v/total if total else None for k,v in zip(CATEGORIES,us)},
                    dominant=dict(dominant),cpu=sorted(Counter(x[1]>>8 for x in part).items()),
                    worst=[dict(i=x[0],cpu=x[1]>>8,wait=x[2],ns=x[3:]) for x in sorted(part,key=lambda x:-x[2])[:5]])
    # A bound on the measured component, not the prediction of a new run.
    checks=[r for r in matched if r[0] in late]
    margin=[fs[x[0]][5]-16670000 for x in checks]
    bound=dict(no_wait=sum(d>x[2] for x,d in zip(checks,margin)),
               no_irq=sum(d>sum(x[3:6]) for x,d in zip(checks,margin)),
               no_task=sum(d>sum(x[6:10]) for x,d in zip(checks,margin)),
               worst_ms=max((fs[x[0]][5]-x[2] for x in checks),default=0)/1e6)
    tests=[r for r in rows if r["kind"]=="budget"]
    inj=[x["index"] for x in tests if x["injected"]]
    check(inj==(list(range(2160,3600,12)) if scope&1 else []),'injected requests')
    check(tests and all(r['guard']==int(bool(scope&4)) and (r['cooldown']==120 or 500<=r['cooldown']<=1500) for r in tests),'rate setting')
    check(all(r['cooldown']<=500 for r in tests) if not scope&4 else any(r['cooldown']>500 for r in tests),'guard active')
    # Recompute the post-decision gate including its Q8 EWMA, prior to observing this frame.
    applied={r['index'] for r in rows if r['kind']=='force' and r['applied']}
    ticks={r['index']:r for r in tests}
    count=p=key=0
    for i,f in enumerate(fs):
        count+=int(i in applied)
        if i in ticks:
            limit=500
            if count==1:limit=120
            elif scope&4 and count>=2 and key:
                reserve=337500*256-60*p
                limit=1500 if reserve<=0 else max(500,min(1500,((key-p)*1000+reserve-1)//reserve))
            check(ticks[i]['cooldown']==limit,'cooldown reconstruction')
        size=f[2]<<8
        if f[1]:key=(key*3+size)//4 if key else size
        else:p=(p*59+size)//60 if p else size
    b=[r for r in rows if r['kind']=='browser' and 'rendered' in r and r.get('connected') and r.get('framesDecoded',0)>0]
    check(b and all(x['buffer'] in ((12,32) if scope&2 else (0,)) for x in b),'playout setting')
    spans=[(v['rendered']-u['rendered'])*1000/(v['t']-u['t']) for u,v in zip(b,b[5:]) if v['t']>u['t'] and u['t']>0]
    def window(a,b):
        seconds=(fs[b][4]-fs[a][4])/1e6
        f=fs[a:b]
        return dict(keys=sum(x[1] for x in f),seconds=seconds,mbps=sum(x[2] for x in f)*8e-6/seconds,
                    key_mbps=sum(x[2] for x in f if x[1])*8e-6/seconds,late=sum(i in late for i in range(a,b)),
                    p=sum(not x[1] for x in f),peak=max(x[5] for x in f if not x[1])/1e6)
    return dict(bound=bound,all=occupancy(matched),late=occupancy([x for x in matched if x[0] in late]),
                slow=occupancy([x for x in matched if x[2]>500000]),unmatched=dict(flags),
                n=len(obs),injected=len(inj),max_cooldown=max(r['cooldown'] for r in tests),
                pre=window(720,2160),stress=window(2160,3600),min_five=min(spans),
                decoder=dict(Counter(str(x.get('decoder',0)) for x in b)),
                efficient=dict(Counter(str(x.get('efficient',-1)) for x in b)),
                buffer=dict(Counter(str(x['buffer']) for x in b)),pli=b[-1].get('pliCount'))

def flow(rows,frames,scope):
    samples=[v for r in rows if r['kind']=='flow' for v in r['batch']]
    check([v[0] for v in samples]==[i for i,f in enumerate(frames) if not f[1]],'every P return')
    slices=[r['ns'] for r in rows if r['kind']=='slice']
    check(slices==[1000000]*2,'slice readback')
    def stats(values):
        v=sorted(t/1e6 for t in values if t is not None)
        if not v:return dict(n=0)
        return dict(n=len(v),mean=statistics.mean(v),median=statistics.median(v),
                    p95=v[(len(v)*95-1)//100],p99=v[(len(v)*99-1)//100],peak=v[-1])
    def describe(data):
        def delta(i,j):
            return stats(r[j]-r[i] for r in data if r[j]!=None and r[i]!=None and r[j]>=r[i])
        return dict(n=len(data),irq_return=stats(frames[r[0]][12] for r in data),
               before_capture=sum(r[4]!=None and r[4]<0 for r in data),
               first_over_half=sum(r[5]!=None and r[5]>500000 for r in data),
               post_over_half=sum(r[5]!=None and r[2]-r[5]>500000 for r in data),
               exit_over_half=sum(r[6]!=None and r[2]-r[6]>500000 for r in data),
               complete=stats(r[1] for r in data),total=stats(r[2] for r in data),
               to_waking=stats(r[3] for r in data),enqueue=delta(3,4),to_cpu=stats(r[5] for r in data),run=delta(4,5),recheck=delta(5,6),
               exit=delta(6,2),after_run=delta(5,2),rescheduled=sum(r[7]>1 for r in data),
               runnable=sum(r[9]>0 for r in data),preempt=sum(r[10]>0 for r in data),
               runnable_ms=stats(r[11] for r in data if r[9]),off_ms=stats(r[12] for r in data if r[8]),
               absent=sum(r[13]==0 for r in data),repeat=sum(r[13]>1 for r in data),
               over_half=sum(r[5]!=None and r[4]!=None and r[5]-r[4]>500000 for r in data))
    for r in samples:
        check(len(r)==14 and 0<=r[10]<=r[9]<=r[8] and 0<=r[11]<=r[12] and
              0<r[2]<=frames[r[0]][5] and (r[6] is None)==(not r[13]),'poll timing')
    late=[r for r in samples if frames[r[0]][5]>16670000]
    return dict(slice_ns=slices[0],all=describe(samples),late=describe(late),
                first=describe([r for r in samples if frames[r[0]-1][1]]),
                no_first=describe([r for r in samples if not frames[r[0]-1][1]]))

def memory(rows,scope):
    from collections import Counter
    def one(kind):
        r=[x for x in rows if x['kind']==kind]
        check(len(r)==1,kind)
        return r[0]
    data=one("ledger")
    quit=one("exited")
    stop=data['stop_us']
    scale=data['page_kib']
    events=data['ranges']
    check(scale==4 and events and all(a is not None and b is not None and a<=b for _,a,b in events),"unbalanced CMA")
    sizes=Counter(n*scale for n,a,b in events)
    expected=17*1024
    check(sizes[expected]==1 and rows[-1]['cma']['ok']-rows[0]['cma']['ok']==len(events),"CMA totals")
    changes=sorted([(a,n*scale) for n,a,b in events]+[(b,-n*scale) for n,a,b in events])
    live=peak=0
    for t,n in changes:
        live+=n
        peak=max(live,peak)
    check(live==0,"CMA balance")
    low=min((x for x in rows if x['kind']=='cma'),key=lambda r:r['free_kib'])
    return dict(zero_samples=sum(x["free_kib"]==0 for x in rows if x["kind"]=="cma"),
                allocations=len(events),sizes=dict(sizes),peak_kib=peak,
        at_stop_kib=sum(n*scale for n,a,b in events if a<=stop<b),minimum_kib=low["free_kib"],
        low_s=low["t"],before_kib=rows[0]["cma"]["free_kib"],after_kib=rows[-1]["cma"]["free_kib"],
        exit_ms=quit["after_us"]/1000,at_exit_kib=quit["free_kib"],busy=data["busy"],
        release_ms=(max(b for n,a,b in events)-stop)/1000,
        workspace_release_ms=next((b-stop)/1000 for n,a,b in events if n*scale==expected))

def budget(rows,frames):
    from collections import Counter,defaultdict
    parts=defaultdict(dict)
    for x in rows:
        kind=x['kind']
        if kind in ('edge','tail','resume'):parts[x['index']][kind]=x
        elif kind=='extra':parts[x['index']]=x
    p={i for i,f in enumerate(frames) if not f[1]}
    check(len(p)==next(x['markers'] for x in rows if x['kind']=='coverage'),'all P markers')
    first={i for i in p if frames[i-1][1]}
    check(set(parts)==first|(p&set(range(721,3602,90)))|{i for i in p if frames[i][5]>16670000},'all first and over-budget P')
    keys={r['index']:r for r in rows if r['kind']=='force' and r['applied']}
    def label(i):
        if i not in first:return 'ordinary'
        if i==1:return 'startup'
        if i-1 not in keys:return 'periodic'
        return 'planned' if keys[i-1]['scheduled'] else 'optional'
    groups=defaultdict(list)
    for i in sorted(p):
        groups[label(i)].append(i)
    groups['all_first']=sorted(first)
    groups['all_p']=sorted(p)
    def detail(i):
        f=frames[i]
        edge,tail,resume=[parts[i][k] for k in ('edge','tail','resume')]
        k0,k1,k2,k3,k4=edge["kernel"]
        poll,ready,dq,cap,src,user,packet,queued,begin=edge["user"]
        a,b,wd,wc=tail["work"]
        c,d,dd,dc=tail["dq"]
        entry,prep,hw,ret=f[9:13]
        check(a<=b<=entry+2000 and dq<=c<=d<=cap and k0<=k1<=k2<=k3<=k4,'stage order')
        # Stop at the CAPTURE completion call, since poll can run before it returns.
        stages=dict(submit=a-begin,queue=b-a,dispatch=entry-b,prep=prep,hardware=hw,
                    irq_done=ret,finish=k0-sum(f[9:13]),copy=k1-k0,metadata=k2-k1,input_done=k3-k2,
                    ready=ready-k3,poll_tail=dq-ready,capture=cap-dq,input=src-cap,
                    packet=user-src,copy_user=packet-user,requeue=queued-packet,tail=begin+f[5]-queued)
        check(sum(stages.values())==f[5],'whole call')
        largest=max((v,k) for k,v in stages.items() if k!='hardware')[1]
        return dict(index=i,group=label(i),call=f[5]/1e6,largest=largest,
            stages={k:v/1e6 for k,v in stages.items()},dq_inside=(d-c)/1e6,valid=resume['valid'],
            delays={k:(resume[k][1]-resume[k][0])/1e6 for k in ('monitor','worker','user') if resume.get(k)})
    details=[detail(i) for i in sorted(parts)]
    def describe(indices):
        late=[i for i in indices if frames[i][5]>16670000]
        calls=sorted(frames[i][5] for i in indices)
        return dict(n=len(indices),p95=calls[(95*len(indices)-1)//100]/1e6,peak=max(calls)/1e6,
                    late=len(late),core_over=sum(frames[i][11]>16670000 for i in late),
                    exact60_over=sum(t*60>10**9 for t in calls),
                    largest=dict(Counter(x['largest'] for x in details if x['index'] in late)))
    late=[d for d in details if d['call']>16.67]
    ready=[d for d in late if d['largest']=='ready']
    return dict(groups={k:describe(ids) for k,ids in groups.items()},details=details,
                paired=sum(d['valid'] for d in late),matched=sum('user' in d['delays'] for d in ready),
                user_over_half=sum(d['delays'].get('user',0)>.5 for d in ready),
                user_above_excess=sum(d['delays'].get('user',0)>d['call']-16.67 for d in ready))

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

ROLES = ('cpu','vdec','engine','controller','python','ssh','external')
STAGES = ('irq','tasklet','monitor_wait','worker_wait','worker_tail','dq_enter','dq_inner',
          'dq_exit','dq_capture','dq_input','dq_off','user_wait','hw')

OTHER = ('runtime','services','monitoring','network','storage','unknown')
def submission(rows,fs):
    def batch(k):return [x for r in rows if r['kind']==k for x in r['batch']]
    flow={x[0]:x for x in batch('flow')}
    occ={x[0]:x for x in batch('occupancy')}
    parts={x[0]:x for x in batch('segments')}
    outputs={x[0]:x for x in batch('outputs')}
    raw=batch('submissions')
    check([x[0] for x in raw]==list(flow),'QBUF coverage')
    data=[]
    marks={r["index"]:(r["tail"] if r["kind"]=="extra" else r)["work"]
           for r in rows if r["kind"] in ("tail","extra")}
    for i,entry,vb,ready,m2m,dispatch,tail,exit,lead,*buckets in raw:
        f=fs[i]
        ioctl=entry+vb+ready+tail+exit
        start=entry+vb+ready+m2m+dispatch
        check(min(entry,vb,ready,m2m,dispatch,tail,exit)>=0 and ioctl==f[7] and start-ioctl==lead,'QBUF span')
        if i in marks:
            check(marks[i][:2]==[start-dispatch,start],'cross-check saved worker timestamps')
        check(len(buckets)==5,'scope fields')
        w,on=flow[i][4:6]
        o=occ[i]
        valid=o[1]&255==1 and w is not None and on is not None and abs(on-w-o[2])<=25000
        if valid:
            check(None not in buckets and min(buckets)>=0,'scope coverage')
            check(sum(buckets)+sum(parts[i][3:6])+sum(outputs[i][10:])==o[9],'scope sum')
        pre=f[9]-start if f[9] is not None else None
        check(pre is None or pre>=-1000,'worker before core')
        data.append((i,dict(entry=entry,vb=vb,ready=ready,m2m=m2m,dispatch=dispatch,
                  tail=tail,exit=exit,qbuf=ioctl,worker=start,pre=pre,lead=lead),buckets if valid else None))
    def stats(xs,key):
        v=sorted((r[key],i) for i,r,_ in xs if r[key] is not None)
        if not v:return dict(n=0)
        return dict(n=len(v),p95=v[(95*len(v)-1)//100][0]/1e6,max=v[-1][0]/1e6,frame=v[-1][1],
            peak_call=fs[v[-1][1]][5]/1e6,over=sum(x>500000 for x,i in v),
            late=sum(x>500000 and fs[i][5]>16670000 for x,i in v),
            remain=sum(fs[i][5]-x>16670000 for x,i in v))
    def summary(xs):
        scopes=[x for i,r,x in xs if x is not None]
        return dict(n=len(xs),paired=len(scopes),
            long_early=sum(r['qbuf']>500000 and r['lead']<0 for i,r,x in xs),
            slow_to_worker=sum(r['qbuf']>500000 and r['worker']>500000 for i,r,x in xs),
            early=sum(r['lead']<0 for i,r,x in xs),
            buckets=[sum(x[j] for x in scopes)/1e6 for j in range(5)],
            **{k:stats(xs,k) for k in data[0][1]})
    return dict(all=summary(data),late=summary([x for x in data if fs[x[0]][5]>16670000]))

def test_submission():
    def record(k,x):return dict(kind=k,batch=[x])
    raw=[1,100,200,50,40,30,90,200,-220,50,100,70,80,0]
    rows=[record("flow",[1,0,0,0,1000,1300]),record("occupancy",[1,1,300]+[0]*6+[300,0]),
          record("segments",[1]+[0]*5),record("outputs",[1]+[0]*14),record("submissions",raw)]
    fs=[[],[0,0,0,0,0,16670001,0,640,0,1076]]
    result=submission(rows,fs)
    check(result['all']['early']==1 and result['late']['paired']==1,'overlap fixture')
    for index in [1,4,8,9]:
        raw[index]+=1
        try:
            submission(rows,fs)
        except ValueError:
            pass
        else:
            raise AssertionError('accepted inconsistent submission')
        raw[index]-=1
    rows[1]['batch'][0][1]=4
    check(submission(rows,fs)['late']['paired']==0,'unmatched sample')

def handback(rows,fs):
    def batch(k):
        return [x for r in rows if r['kind']==k for x in r['batch']]
    flow={x[0]:x for x in batch('flow')}
    occ={x[0]:x for x in batch('occupancy')}
    scope={x[0]:x[11:13] for x in batch('submissions')}
    raw=batch('handbacks')
    check([r[0] for r in raw]==list(flow),'handoff coverage')
    samples=[]
    for i,source,enter,ready,marked,*services in raw:
        f=flow[i]
        complete,total,waking,wake,on,check_at=f[1:7]
        check(source<=0 and complete>=0 and ready==check_at,'VB2 origin or check')
        check(len(services)==5,'service fields')
        paired=(occ[i][1]&255)==1 and None not in (wake,on) and abs(on-wake-occ[i][2])<=25000
        if paired:
            check(None not in services and min(services)>=0 and sum(services)==sum(scope[i]),'host service time')
        if ready is not None:
            check(enter<=ready<=marked<=total,'driver return path')
        # OUTPUT can wake the thread early. Negative wake offsets are
        # intentional. Do not conflate the capture callback with its waiters.
        ordered=(None not in (waking,wake,on,enter) and source-1000<=waking<=wake<=on<=enter)
        spans=dict(output=-source,vb2=complete,full=total)
        if ready is not None:
            spans.update(recheck=ready-enter,probe=marked-ready,exit=total-marked)
        if ordered:
            spans.update(signal=waking,enqueue=wake-waking,runnable=on-wake,resume=enter-on)
            check(sum(spans[k] for k in ('signal','enqueue','runnable','resume','recheck','probe','exit'))==total,
                  'poll span conservation')
        samples.append((i,spans,services if paired else None,ordered,wake))
    def describe(group):
        def stats(k):
            a=sorted((v[k],i) for i,v,*_ in group if k in v)
            if not a:return dict(n=0)
            return dict(n=len(a),p95=a[(len(a)*95-1)//100][0]/1e6,
                        peak=a[-1][0]/1e6,index=a[-1][1],over=sum(t>500000 for t,i in a))
        paired=[s for i,v,s,ok,w in group if s is not None]
        from collections import Counter
        largest=Counter(max(('signal','enqueue','runnable','resume','recheck','probe','exit'),key=v.get)
                        for i,v,s,ok,w in group if ok)
        return dict(n=len(group),paired=len(paired),ordered=sum(ok for i,v,s,ok,w in group),
            early=sum(w is not None and w<0 for i,v,s,ok,w in group),
            service_ms=[sum(s[j] for s in paired)/1e6 for j in range(5)],largest=dict(largest),
            stages={k:stats(k) for k in ('output','vb2','full','signal','enqueue','runnable','resume','recheck','probe','exit')})
    return dict(mapped=rows[0]['services'],all=describe(samples),
        late=describe([s for s in samples if fs[s[0]][5]>16670000]),
        first=describe([s for s in samples if fs[s[0]-1][1]]))

def test_handback():
    def batch(kind,values):return dict(kind=kind,batch=[values])
    rows=[dict(kind="phase",services=5),batch('flow',[1,100,1200,-50,25,300,850]),
          batch('occupancy',[1,1,275]),batch('submissions',[1]+[0]*10+[100,80]),
          batch('handbacks',[1,-100,700,850,950,100,10,20,30,20])]
    fs=[[0,1],[0,0,0,0,0,16670001]]
    out=handback(rows,fs)['late']
    check(out['paired']==out['ordered']==1 and out['stages']['signal']['peak']==-0.00005,'early wake')
    last=rows[-1]['batch'][0]
    for j in (3,4,5):
        saved=last[j]
        last[j]+=1000
        try:handback(rows,fs)
        except ValueError:pass
        else:raise AssertionError('corrupt handoff')
        last[j]=saved
    rows[1]['batch'][0][4]=None
    out=handback(rows,fs)['late']
    check(out['paired']==out['ordered']==0 and out['stages']['full']['n']==1,'missing wake')

def output_segments(rows,fs):
    def batch(k):return [x for r in rows if r['kind']==k for x in r['batch']]
    flow={x[0]:x for x in batch('flow')}
    occ={x[0]:x for x in batch('occupancy')}
    parts={x[0]:x for x in batch('segments')}
    prev=dict(batch('adjacent'))
    raw=batch('outputs')
    check([x[0] for x in raw]==list(flow),'OUTPUT coverage')
    data=[]
    for x in raw:
        i,a,b,c,delay,nswitch,nout,off,inside,active,*groups=x
        check(len(groups)==5 and min(a,b,c,delay,nswitch,nout)>=0 and a+b+c==parts[i][15],'OUTPUT span')
        if off is not None:
            # Scheduler trace timestamps are quantized to microseconds.
            check(0<=inside<=b and 0<=active<=off<=a+b+c+2000,'off-CPU interval')
        w,on=flow[i][4:6]
        o=occ[i]
        split=None
        if (o[1]&255)==1 and w is not None and on is not None and abs(on-w-o[2])<=25000:
            check(None not in groups,'group coverage')
            split=groups+[o[9]-sum(parts[i][3:6])-sum(groups)]
            check(min(split)>=0,'external time')
        data.append((i,x,split))
    def stats(values):
        v=sorted(x/1e6 for x in values if x is not None)
        n=len(v)
        if not n:return {'n':0}
        return dict(n=n,p95=v[(95*n-1)//100],maximum=v[-1],over=sum(x>.5 for x in v))
    def summary(items):
        from collections import Counter
        grouped=[v for i,x,v in items if v is not None]
        return dict(n=len(items),paired=len(grouped),
            groups={name:sum(v[j] for v in grouped)/1e6 for j,name in enumerate(OTHER)},
            entry=stats(x[1] for i,x,g in items),callback=stats(x[2] for i,x,g in items),
            exit=stats(x[3] for i,x,g in items),run_delay=stats(x[4] for i,x,g in items),
            off=stats(x[7] for i,x,g in items),inside=stats(x[8] for i,x,g in items),
            runnable=stats(x[9] for i,x,g in items),
            switched=sum(x[6]>0 for i,x,g in items),inside_switch=sum(x[5]>0 for i,x,g in items),
            adjacent=dict(Counter(str(prev[i]) for i,x,g in items if g and sum(g)>0)))
    def peak(t):
        i,x,g=t
        return dict(i=i,call=fs[i][5]/1e6,ms=[v/1e6 if v is not None else None for v in x[1:5]+x[7:10]],
                    n=x[6],total=sum(x[1:4])/1e6,previous=prev[i],
                    groups=[v/1e6 for v in g] if g else None)
    late=[r for r in data if fs[r[0]][5]>16670000]
    slow=[r for r in data if sum(r[1][1:4])>500000]
    return dict(all=summary(data),late=summary(late),slow=summary(slow),
                slow_late=sum(fs[i][5]>16670000 for i,x,g in slow),
                peaks=[peak(t) for t in sorted(data,key=lambda v:-sum(v[1][1:4]))[:5]])

def segments(rows,fs,scope):
    scope=(0,2,3,19,33,35)[scope]
    def select(k):return [r for r in rows if r['kind']==k]
    def batch(k):return [x for r in select(k) for x in r['batch']]
    plans=select('cpuplan')
    jobs=select('cpustats')
    for group in (plans,jobs):
        check(sorted(r['worker'] for r in group)==[0,1],'software threads')
    check(all(p['mask']==scope and p['nice']==(3 if scope&2 else 0) for p in plans),'software policy')
    for p in jobs:
        check(p['jobs']>0 and 0<=p['hits']<=p['jobs'] and 0<=p['maximum']<=p['slept'],'worker totals')
        n=p['pauses']
        check(0<=p['protected_pauses']<=p['protected']<=p['hits'] and 0<=n<=p['hits'],'hit counts')
        check(bool(p['slept'])==bool(n) and (scope or n==0),'pause count')
        if scope&4:check(p['protected_pauses']==0,'guard respected')
        if scope&8:check(20*n<=p['requested']<=120*n,'adaptive bound')
        else:check(p['requested']==180*n,'fixed request')
        events=[p[key] for key in ('woken','expired','raced','interrupted')]
        check(min(events)>=0 and sum(events)==(n if scope&48 else 0),'event balance')
        check(scope&1 or not n,'unexpected deferral')
    if scope&1:check(sum(p['pauses'] for p in jobs)>0,'inactive candidate')
    flow={x[0]:x for x in batch('flow')}
    occ={x[0]:x for x in batch('occupancy')}
    parts=batch('segments')
    check([x[0] for x in parts]==list(flow),'all-P stages')
    labels=batch('adjacent')
    if labels:
        check([x[0] for x in labels]==list(flow) and all(0<=r[1]<=12 for r in labels),'previous task')
    previous=dict(labels)
    measurements=[]
    for row in parts:
        i,cpu,vdec,controller,py,ssh,tasklet,mw,mr,ww,wr,done,enter,inner,leave,src,off,off_ns=row
        check(min(enter,inner,leave,src,off)>=0,'DQ ordering')
        before,on=flow[i][4:6]
        x=occ[i]
        roles=None
        if (x[1]&255)==1 and before is not None and on is not None and abs(on-before-x[2])<=25000:
            check(None not in row[1:6],'role coverage')
            roles=[cpu,vdec,x[8]-cpu-vdec,controller,py,ssh,x[9]-controller-py-ssh]
            check(min(roles)>=0 and sum(roles)==x[8]+x[9],'conservation')
        def gap(a,b):
            return b-a if a is not None and b is not None and b>=a else None
        timings=[fs[i][12],tasklet,gap(mw,mr),gap(ww,wr),gap(wr,done),
                 enter,inner,leave,enter+inner+leave,src,off_ns,gap(before,on),fs[i][11]]
        measurements.append((i,roles,timings,off))
    def stats(values):
        vals=sorted(v/1e6 for v in values if v is not None)
        n=len(vals)
        if not n:return dict(n=0)
        return dict(n=n,p95=vals[(n*95-1)//100],p99=vals[(n*99-1)//100],
                    peak=vals[-1],over=sum(v>0.5 for v in vals))
    def summarize(part):
        pairs=[role for i,role,_,_ in part if role is not None]
        return dict(n=len(part),paired=len(pairs),
            off_calls=sum(count>0 for _,_,_,count in part),
            roles={name:sum(r[j] for r in pairs)/1e6 for j,name in enumerate(ROLES)},
            positive={name:sum(r[j]>0 for r in pairs) for j,name in enumerate(ROLES)},
            stages={name:stats(t[j] for _,_,t,_ in part) for j,name in enumerate(STAGES)})
    from collections import Counter
    ext=[(i,role[6]) for i,role,_,_ in measurements
         if role and role[6] and fs[i][5]>16670000 and i in previous]
    related=Counter(str(previous[i]) for i,_ in ext)
    def extreme(key):
        col=STAGES.index(key)
        candidates=[x for x in measurements if x[2][col] is not None]
        if not candidates:return None
        i,role,t,count=max(candidates,key=lambda x:x[2][col])
        return dict(index=i,call=fs[i][5]/1e6,late=fs[i][5]>16670000,
                    stage_ms={name:val/1e6 if val is not None else None for name,val in zip(STAGES,t)},
                    role_ms={name:value/1e6 for name,value in zip(ROLES,role)} if role else None,
                    previous=previous.get(i))
    return dict(peaks={key:extreme(key) for key in ('irq','dq_capture','dq_input','user_wait')},
                labels=len(labels),adjacent=dict(related),workers=sorted(jobs,key=lambda p:p['worker']),all=summarize(measurements),
                late=summarize([x for x in measurements if fs[x[0]][5]>16670000]))

def arm(rows,scope):
    phase,end=rows[0],rows[-1]
    check(phase['tail']==2 and phase['level']=='0','tail defaults')
    for r in (phase,end):
        check([r[k] for k in ('extend','mask','mode','vm','depth','pause','pin','boost','policy','floor','transition','forced_cap','cap','protect')]==
               [320,320,3,1,8,0,0,1,2,40,0,32,34,1] and r['fix']==1 and r['variant']==scope,'treatment')
    workers=[r for r in rows if r['kind']=='worker']
    check([r['start'] for r in workers]==[1,0] and all(r['cpus']==[0,1,2,3] and r['nice']==-5 and r['policy']==0 for r in workers),'scheduling')
    frames=[x for r in rows if r['kind']=='frames' for x in r['batch']]
    markers=[r for r in rows if r['kind']=='setup']
    ordinary=[i for i,f in enumerate(frames) if i and not f[1] and not frames[i-1][1]]
    check(len(markers)==1 and markers[0]['ordinary']==len(ordinary) and markers[0]['writes']==len(ordinary),'writes')
    # look_metrics interprets its variant as forecast / ramp flags.
    out=metrics.arm([dict(phase,variant=2),*rows[1:]])
    check(out['capture']['retries']==replay.faults(rows),'retry counts')
    out.update(extend=320,fix=1,variant=scope,setup=markers[0])

    pools=[r['sizes'] for r in rows if r['kind']=='pool']
    check(len(pools)==1 and pools[0][0]==3,'plane pool')
    n,*planes=pools[0]
    check(len(planes)==3 and min(planes)>0,'plane sizes')
    p=[f for f in frames if not f[1]]
    keys=[f for f in frames if f[1]]
    seconds=out['capture']['seconds']
    check(all(0<=f[13]<=50 for f in p),'QP cap')
    hits=end['hits']
    config=[r for r in rows if r['kind']=='config']
    check(not hits and len(config)==1,'old rate action')
    out['suppressed']=[r['index'] for r in rows if r['kind']=='force' and r['scheduled'] and not r['applied']]
    out['memory']=memory(rows,scope)
    out['flow']=flow(rows,frames,scope)
    out['pressure']=pressure(rows,frames,5)
    out['segments']=segments(rows,frames,scope)
    out['submission']=submission(rows,frames)
    out['handback']=handback(rows,frames)
    out['output']=output_segments(rows,frames)
    # Same encoded range for each treatment. Keep startup in the primary result.
    selected=[i for i in range(720,3600) if not frames[i][1]]
    first=[i for i in selected if frames[i-1][1]]
    def tally(indices):
        spans=[frames[i][5] for i in indices]
        return dict(n=len(spans),late=sum(v>16670000 for v in spans),
                    peak=max(spans)/1e6,p95=sorted(spans)[(len(spans)*95-1)//100]/1e6)
    out['aligned']=dict(all_p=tally(selected),first=tally(first),
                        ordinary=tally([i for i in selected if not frames[i-1][1]]))
    out['budget']=budget(rows,frames)
    out['config']=config[0]
    check(config[0]['tables']==len(p),'table setup')
    check(config[0]['skips']==0,'skip setup')
    out['rate']=dict(keys=len(keys),p=len(p),
        idr_mbps=sum(f[2] for f in keys)*8/seconds/1e6,p_mbps=sum(f[2] for f in p)*8/seconds/1e6,
        p_mean=statistics.mean(f[2] for f in p),key_mean=statistics.mean(f[2] for f in keys),
        p_budget=(375000*seconds-sum(f[2] for f in keys))/len(p),
        p50_count=sum(f[13]==50 for f in p),p_qp=statistics.mean(f[13] for f in p),
        slots=n,planes=planes,plane_pool_kib=n*sum((v+4095)//4096*4 for v in planes))
    # Attribute the pressure to encoded bytes, not WebRTC headers.
    buckets=[0]*int(seconds)
    for f in frames:
        i=f[4]//1000000
        if i<len(buckets):
            buckets[i]+=f[2]
    out['rate'].update(whole_seconds=len(buckets),seconds_over=sum(x>375000 for x in buckets),
        peak_mbps=max(buckets)*8e-6,p95_mbps=metrics.p95(buckets)*8e-6)
    key_seconds={f[4]//1000000 for f in keys}
    for label,flag in (('with_idr',True),('without_idr',False)):
        values=[b*8e-6 for i,b in enumerate(buckets) if (i in key_seconds)==flag]
        out['rate'][label]=dict(n=len(values),over=sum(x>3 for x in values),
                                mean=statistics.mean(values),peak=max(values))
    # Exact maximum sum in any half-open interval on encoded PTS.
    for width in [100000,1000000]:
        first=current=peak=0
        for i,f in enumerate(frames):
            current+=f[2]
            while f[4]-frames[first][4]>=width:
                current-=frames[first][2]
                first+=1
            peak=max(peak,current)
        out['rate'][f'rolling_{width//1000}ms_mbps']=8*peak/width
    paths=[r for r in rows if r['kind']=='browser' and 'path' in r and not r['scheduled']]
    pos=[]
    for f in frames:
        pos.append(0 if f[1] else pos[-1]+1)
    by_age={}
    for label,lo,hi in [('key_or_first_five',0,5),('later',6,len(frames))]:
        samples=[r for r in paths if lo<=pos[r['index']]<=hi]
        lag=[r['lag'] for r in samples if r.get('lag') is not None]
        if samples:
            by_age[label]=dict(n=len(samples),p95_ms=metrics.p95([r['path'] for r in samples]),
                lag_p95_ms=metrics.p95(lag) if lag else None)
    out['age']=by_age
    common=[frames[i] for i in ordinary if 720<=i<=2075]
    out['ordinary']=describe(common)
    out['full']=describe([frames[i] for i in ordinary])
    out['by_decoder']={s:describe([f for f in common if f[0]==s]) for s in 'CV'}
    out['different_path']=describe([frames[i] for i in ordinary if 720<=i<=2075 and frames[i-1][0]!=frames[i][0]])
    out['same_path']=describe([frames[i] for i in ordinary if 720<=i<=2075 and frames[i-1][0]==frames[i][0]])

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
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1] and len(set(order))==2,'pair')
    arms=[arm(rows[a:b+1],s) for a,b,s in zip(starts,ends,order)]
    for obj,i,j in zip(arms,starts,ends):
        part=rows[i:j+1]
        check(bool(obj['segments']['labels'])==True,'repeat coverage')
        code=994+obj["variant"]
        fs=[f for r in part if r["kind"]=="frames" for f in r["batch"]]
        check(bool(part[0].get("lean"))==True,"measurement mode")


        obj["quality16"]=quality(k,code,part,fs)
        obj["blocks"]=block_stats(k,code,fs,obj["quality16"]["stream"])
        decoded=json.loads(gzip.decompress((root/f'out{k}-{code}.json.gz').read_bytes()))
        ranges=[]
        for idx,r in enumerate(decoded):
            if r[1]<=200:continue
            if not ranges or idx!=ranges[-1][1]+1:ranges.append([idx,idx])
            else:ranges[-1][1]=idx
        obj['ranges']=ranges
        check(not obj['quality16']['qp51'],'cap')
    return dict(sha256=hashlib.sha256(raw).hexdigest(),arms=arms,restored=end)


def block_stats(k,code,fs,digest):
    data=json.loads(gzip.decompress((root/f'map{k}-{code}.json.gz').read_bytes()))
    m=data['rows']
    check(data['stream']==digest and [r['i'] for r in m]==[i for i in range(720,2160) if not fs[i][1]],'mapping')
    check(all(r['size']==fs[r['i']][2] and 0<=r['qmin']<=r['qmax']<=51 for r in m),'block QP or size')
    def measure(rows,key,count):
        cells=[r[key] for r in rows]
        check(all(n==count and 0<=skip<=n-intra and 0<=i4<=intra and 0<=qp<=51*n
                  for n,skip,intra,qp,i4 in cells),'cells')
        n,skip,intra,qp,i4=map(sum,zip(*cells))
        return dict(n=n,skip=skip/n,intra=intra/n,i4=i4/n,qp=qp/n,other=(n-skip-intra)/n)
    out=dict(count=len(m),low=sum(r['low'] for r in m),above=sum(r['above'] for r in m),minimum=min(r['qmin'] for r in m),variable=sum(r['qmin']!=r['qmax'] for r in m),peak=max(r['qmax'] for r in m))
    for key,n in dict(all=8160,static=7491,text=363,flat=7128,moving=549,roi=2560,rest=5120).items():
        out[key]=measure(m,key,n)
    for name,t in [('cross',True),('same',False)]:
        part=[r for r in m if not fs[r['i']-1][1] and (fs[r['i']][0]!=fs[r['i']-1][0])==t]
        out[name]=dict(frames=len(part),mean_bytes=statistics.mean(r['size'] for r in part),
                       **measure(part,'static',7491))
    return out

def quality(k,code,rows,fs):
    import math
    def read(name):
        return json.loads(gzip.decompress((root/f'{name}{k}-{code}.json.gz').read_bytes()))
    obj=read("scalar")
    q=obj['quality']
    burst=obj['pressure']
    check([r['i'] for r in burst]==list(range(2160,3600)) and
          all(sizes[r['phase']]==fs[r['i']][3] for r in burst),'stress phases')
    def luma(t):
        return dict(n=len(t),contrast=statistics.mean(r['signed'] for r in t)/531619,
                    below=sum(r['signed']<.85*531619 for r in t),
                    psnr=10*math.log10(65025*130560/statistics.mean(r['sse'] for r in t)),
                    ssim=statistics.mean(r['ssim'] for r in t))
    dec=read("out")
    hw,sw,end=read('chrome')
    check((obj['run'],obj['level'],obj['frames'])==(k,code,len(fs)),"arm pairing")
    check(len(dec)==len(fs) and hw['rows']==sw['rows'] and end=={'done':True},"Chrome preferences")
    check([r[0] for r in hw['rows']]==list(range(1440)) and [r['i'] for r in q]==list(range(720,2160)),"windows")
    check(fs[720][1], 'window needs a key picture')
    age=[]
    for i in range(720,2160):
        age.append(0 if fs[i][1] else age[-1]+1)
    def db(s):return 10*math.log10(65025*130560/s)
    web=hw['rows']
    check(all(sizes[r['phase']]==fs[r['i']][3] for r in q),"phase")
    def scores(a):
        mean=statistics.mean
        return dict(n=len(a),psnr=db(mean(r[1] for r in a)),minimum=min(db(r[1]) for r in a),
            median=statistics.median(db(r[1]) for r in a),low=sum(db(r[1])<20 for r in a),
            ssim=mean(q[r[0]]['ssim'] for r in a),contrast=mean(r[4] for r in a)/531619,
            bright=sum(r[3]>200 for r in a))
    samples=[r for r in rows if r.get("q") and r["skew"]<=1 and 720<=r["index"]<2160]
    delta=[abs(db(r['q'][1])-db(web[r["index"]-720][1])) for r in samples]
    mb=read("mb")
    onsets=[i for i,v in enumerate(dec) if v[1]>200 and (i==0 or fs[i][1] or dec[i-1][1]<=200)]
    check([r['i'] for r in mb]==onsets,'onset list')
    return dict(all=scores(web),pre_scalar=luma(q),stress_scalar=luma(burst),
        stress_p=luma([r for r in burst if not fs[r['i']][1]]),
        stress_key=luma([r for r in burst if fs[r['i']][1]]),p1_60=scores([r for r in web if 1<=age[r[0]]<=60]),
        live_samples=len(delta),live_max_db=max(delta),positions=[scores([r for r in web if age[r[0]]==j]) for j in range(61)],
        scalar_low_diff=sum((db(r[1])<20)!=(db(t['sse'])<20) for r,t in zip(web,q)),
        stream=obj['stream_sha256'],mb=mb,onsets=onsets,
        decoded_white=sum(v[1]>200 for v in dec),
        web_flag_diff=sum((r[3]>200)!=(dec[720+r[0]][1]>200) for r in web),
        qp51=sum(f[13]==51 for f in fs if not f[1]))

def summary():
    import struct
    raw=gzip.decompress((tail/'scene.bin.gz').read_bytes())
    check(hashlib.sha256(raw).hexdigest()=='42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a','input hash')
    global sizes
    sizes=[]
    while raw:
        n,=struct.unpack_from('<I',raw)
        sizes.append(n)
        raw=raw[n+4:]
    results={str(k):run_pair(k,order) for k,order in PAIRS.items()}
    return json.dumps(replay.rounded(results),indent=2,allow_nan=False)+'\n'


PAIRS={0:[0,1],1:[2,3],2:[4,5]}
if __name__=='__main__':
    import runpy
    sources()
    test_submission()
    test_handback()
    draw=runpy.run_path(str(root/'chart.py'))['chart']
    check(draw(json.loads(summary()))==(root/'handback.svg').read_text(),'chart drift')
    run('sha256sum','-c','records.sha256')
    check(summary()==(root/'summary.json').read_text(),'summary drift')
    print('PASS kernel, controller, budget, pools, decoded stream, playback and restoration')
