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
import look_metrics as metrics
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

        apply(root/'wake.patch')
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)

        run('python3','-B',root/'test_wake.py',d,cwd=d)

        apply(root/'unbound.patch')
        for line in (root/'unbound.manifest').read_text().splitlines():
            digest,name=line.split()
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

def diagnostics(rows,frames,scope):
    def batch(kind):return [x for r in rows if r['kind']==kind for x in r['batch']]
    stats=replay.stats
    ids=list(range(720,3601,90))
    edges=[r for r in rows if r['kind']=='edge']
    check([r['index'] for r in edges]==[j+1 for j in ids],'full P1 coverage')
    detail=[]
    for e in edges:
        i=e['index']
        f=frames[i]
        k0,k1,k2,k3,k4=e['kernel']
        poll,ready,dq,cap,src,user,packet,queued,begin=e['user']
        end=begin+f[5]
        check(0<k0<=k1<=k2<=k3<=k4 and poll<ready<=dq<=cap<=src<=user<=packet<=queued<=end+2000,'edges')
        # Non-overlapping partition of the timed call. A poll may finish
        # before the workqueue's post-completion timestamp on another CPU.
        done=sum(f[9:13])
        stage=dict(submit=f[9]-begin,prepare=f[10],hardware=f[11],irq=f[12],
                   to_copy=k0-done,kcopy=k1-k0,metadata=k2-k1,complete_poll=ready-k2,
                   poll_tail=dq-ready,capture=cap-dq,input=src-cap,setup=user-src,
                   ucopy=packet-user,requeue=queued-packet,return_tail=end-queued)
        check(sum(stage.values())==f[5],'P1 partition')
        detail.append(dict(i=i,call=f[5]/1e6,**{k:v/1e6 for k,v in stage.items()}))
    sender={x[0]:x for x in batch('sender') if len(x)==12}
    stamp=batch('packets')
    check([x[0] for x in stamp]==list(sender),'packet alignment')
    stream=[]
    for i,flag,*data in stamp:
        x=sender[i]
        check(len(data)==2*x[10] and flag==int(bool(scope&2 and frames[i][1] and x[9]>=48)),'spread')
        at=x[1]+sum(x[4:7])
        check(not data or data[-2]==x[7],'last write')
        for dt,n in zip(data[::2],data[1::2]):
            check(12<n<=1162 and 0<=dt<=x[7] and (not stream or at+dt>=stream[-1][0]),'RTP order')
            stream.append((at+dt,n))
    peaks={}
    for width in (5,10,20,50,100,1000):
        pos=current=peak=0
        for at,n in stream:
            current+=n
            while at-stream[pos][0]>=1000*width:
                current-=stream[pos][1]
                pos+=1
            peak=max(peak,current)
        peaks[str(width)]=peak*8/(1000*width)
    b=[r for r in rows if r['kind']=='browser' and r.get('pictures') and 'framesDecoded' in r]
    check(all(r['buffer']==(25 if scope&4 else 0) for r in b),'buffer setting')
    series=[]
    for x,y in zip(b,b[1:]):
        dt=(y['t']-x['t'])/1000
        def diff(k):return y[k]-x[k]
        check(.4<dt<5 and diff('callbacks')+diff('missed')==diff('rendered'),'browser clock')
        series.append(dict(t=y['t']/1000,dt=dt,rx=diff('framesReceived')/dt,
                      decode=diff('framesDecoded')/dt,view=diff('rendered')/dt,
                      gap=diff('gapTwenty'),gap40=diff('gapForty'),missed=diff('missed')))
    def tx(group,key):return stats([sender[i][key]/1000 for i in group])
    return dict(stages={k:stats([r[k] for r in detail]) for k in stage},
                late=[r for r in detail if r['call']>1000/60],detail=detail,
                peaks=peaks,packets=len(stream),idr_write=tx(ids,7),
                idr_pack=tx(ids,6),p1_wait=tx([i+1 for i in ids],4),
                fps=[r['view'] for r in series],below58=sum(r['view']<58 for r in series),
                min5=min(sum(r['view']*r['dt'] for r in series[j:j+5])/sum(r['dt'] for r in series[j:j+5])
                         for j in range(len(series)-4)),
                gaps=sum(r['gap'] for r in series),gaps40=sum(r['gap40'] for r in series),
                max_gap=b[-1]['largest'],windows=series)

def resume_stats(rows,frames):
    events=[r for r in rows if r['kind']=='resume']
    check([r['index'] for r in events]==list(range(721,3602,90)), 'anchor coverage')
    details=[]
    edge={r['index']:r for r in rows if r['kind']=='edge'}
    for r in events:
        i=r['index']
        f=frames[i]
        item=dict(index=i,call=f[5]/1e6,hw=f[11]/1e6,irq_return=f[12]/1e6)
        details.append(item)
        if not r['valid']: continue
        check(r['done']==f[12] and r['irq_cpu'] in range(4),'ISR pair')
        item.update(irq_cpu=r['irq_cpu'],irq_poll=r['poll']/1e6)
        if r['tasklet'] is not None:item['tasklet']=r['tasklet']/1e6
        for role in ('monitor','worker','user'):
            if not r[role]:continue
            wake,on,cpu,prio=r[role]
            stop=r['poll'] if role=='user' else r['done']
            check(0<=wake<=on<=stop+1000 and cpu in range(4),'invalid schedule')
            item.update({role+'_cpu':cpu,role+'_prio':prio,role+'_wake':wake/1e6,
                         role+'_on':on/1e6,role+'_delay':(on-wake)/1e6})
        if 'user_on' in item:
            e=edge[i]
            item['after_first']=item['irq_poll']-item['user_on']
            item['switches']=len(e['switch'])
            if e['switch']:
                item['after_last']=(e['user'][1]-e['switch'][-1])/1e6
        if 'worker_on' in item:
            item['return']=item['irq_return']-item['worker_on']
        if 'worker_on' in item and 'monitor_on' in item:
            item['handoff']=item['worker_wake']-item['monitor_on']
    out=dict(details=details)
    for key in ('tasklet','monitor_wake','monitor_delay','monitor_on','handoff','worker_wake',
                'worker_delay','worker_on','return','user_wake','user_delay','user_on','after_first','after_last','irq_poll'):
        values=[r[key] for r in details if key in r]
        if values:out[key]=replay.stats(values)
    return out

def arm(rows,scope):
    phase,end=rows[0],rows[-1]
    check(phase['tail']==(scope&2) and phase['level']=='0','tail defaults')
    for r in (phase,end):
        check([r[k] for k in ('extend','mask','mode','vm','depth','pause','pin','boost','policy','floor','transition','forced_cap','cap','protect')]==
               [320,320,3,1,8,0,(scope>>2)&1,scope&1,2,40,0,32,34,1] and r['fix']==1 and r['variant']==scope,'treatment')
    workers=[r for r in rows if r['kind']=='worker']
    check([r['start'] for r in workers]==[1,0] and all(r['cpus']==([1] if scope&4 else [0,1,2,3]) and r['nice']==(-5 if scope&1 else 0) and r['policy']==0 for r in workers),'scheduling')
    frames=[x for r in rows if r['kind']=='frames' for x in r['batch']]
    markers=[r for r in rows if r['kind']=='setup']
    ordinary=[i for i,f in enumerate(frames) if i and not f[1] and not frames[i-1][1]]
    check(len(markers)==1 and markers[0]['ordinary']==len(ordinary) and markers[0]['writes']==len(ordinary),'writes')
    # look_metrics interprets its variant as forecast / ramp flags.
    out=metrics.arm([dict(phase,variant=2),*rows[1:]])
    out["pace"]=diagnostics(rows,frames,0)
    out["resume"]=resume_stats(rows,frames)
    for x in out["resume"]["details"]:
        if 'worker_prio' in x:check(x['worker_prio']==(100 if scope&2 else 120),'worker priority')
        if 'user_prio' in x:check(x['user_prio']==(115 if scope&1 else 120),'user priority')
        if scope&4 and 'user_cpu' in x:check(x['user_cpu']==1,'user pin')
    # Keep the old 16-cycle return profile for comparison alongside all 33.
    early=[r for r in rows if r["kind"]!="edge" or r["index"]<2072]
    check(out['capture']['retries']==replay.faults(rows),'retry counts')
    out.update(extend=320,fix=1,variant=scope,setup=markers[0],**replay.parts(early,frames))
    out['split']=replay.split(rows,frames,phase['tail'])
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
    scheduled=list(range(720,3601,90))
    check(all(frames[j][1] for j in scheduled),'IDR anchors')
    path=[]
    for j in range(0,61):
        group=[frames[i+j] for i in scheduled]
        if j:check(all(not f[1] for f in group),'interrupted cycle')
        path.append(dict(age=j,qp=statistics.mean(f[13] for f in group),
                         mean_bytes=statistics.mean(f[2] for f in group),
                         call=replay.stats([f[5]/1e6 for f in group])))
    out['curve']=path
    p1=[dict(i=i+1,qp=frames[i+1][13],source=frames[i+1][0],
             call=frames[i+1][5]/1e6,core=frames[i+1][11]/1e6,
             other=(frames[i+1][5]-frames[i+1][11])/1e6) for i in scheduled]
    out['p1_calls']=p1
    forced={r['index'] for r in rows if r['kind']=='force' and r['applied']}
    # Include the unplanned receiver request and periodic/startup I pictures.
    all_first=[dict(index=j+1,planned=j in scheduled,forced=j in forced,
                    qp=f[13],call=f[5]/1e6,hardware=f[11]/1e6 if f[11]!=None else None)
               for j,f in enumerate(frames[1:]) if frames[j][1] and not f[1]]
    check(sum(x['planned'] for x in all_first)==33,'P1 total')
    out['all_first']=all_first
    out['p1_core']=replay.stats([f['core'] for f in p1])
    out['p1_other']=replay.stats([f['other'] for f in p1])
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
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1] and len(set(order))==2,'pair')
    arms=[arm(rows[a:b+1],s) for a,b,s in zip(starts,ends,order)]
    for obj,i,j in zip(arms,starts,ends):
        part=rows[i:j+1]
        code=920+obj["variant"]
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
        part=[r for r in m if r['i']%90>1 and (fs[r['i']][0]!=fs[r['i']-1][0])==t]
        out[name]=dict(frames=len(part),mean_bytes=statistics.mean(r['size'] for r in part),
                       **measure(part,'static',7491))
    return out

def quality(k,code,rows,fs):
    import math
    def read(name):
        return json.loads(gzip.decompress((root/f'{name}{k}-{code}.json.gz').read_bytes()))
    obj=read("scalar")
    q=obj['quality']
    dec=read("out")
    hw,sw,end=read('chrome')
    check((obj['run'],obj['level'],obj['frames'])==(k,code,len(fs)),"arm pairing")
    check(len(dec)==len(fs) and hw['rows']==sw['rows'] and end=={'done':True},"Chrome preferences")
    check([r[0] for r in hw['rows']]==list(range(1440)) and [r['i'] for r in q]==list(range(720,2160)),"windows")
    check([i for i in range(720,2160) if fs[i][1]]==list(range(720,2160,90)),"key schedule")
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
    return dict(all=scores(web),p1_60=scores([r for r in web if 1<=r[0]%90<=60]),
        live_samples=len(delta),live_max_db=max(delta),positions=[scores(web[j::90]) for j in range(61)],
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


PAIRS={0:[0,2],1:[1,4],2:[7,0],3:[3,2]}
if __name__=='__main__':
    import runpy
    sources()
    draw=runpy.run_path(str(root/'chart.py'))['chart']
    check(draw(json.loads(summary()))==(root/'wake.svg').read_text(),'chart drift')
    run('sha256sum','-c','records.sha256')
    check(summary()==(root/'summary.json').read_text(),'summary drift')
    print('PASS kernel, controller, budget, pools, decoded stream, playback and restoration')
