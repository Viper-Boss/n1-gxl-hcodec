"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import sys
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
previous=root.parent/'hcodec-me-sched'
sys.path.insert(0,str(root))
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
        apply(root/'tail-kernel.patch')
        run('sha256sum','-c',root/'source.sha256',cwd=d)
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
        apply(root/'tail-engine.patch')
        run('sha256sum','-c',root/'engine.sha256',cwd=d)
        apply(root/'tail-lab.patch')
        shutil.copyfile(root/'replay.py',d/'replay.py')
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        pilot=dict(reversed(line.split()) for line in (root/'pilot.manifest').read_text().splitlines())
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name in ('trial.py','soak.py'):
                source=(d/name).read_text().replace('count>=16','count>=33').replace('range(721,2072,90)','range(721,3602,90)')
                source=source.replace('==2071:check_worker','==3601:check_worker').replace('<= last_key <= 2070','<= last_key <= 3600')
                digest=hashlib.sha256(source.encode()).hexdigest()
            check(digest==pilot[name],"pilot artifact "+name)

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

def live(k,policies):
    rows,sha=read(k)
    starts=[j for j,r in enumerate(rows) if r['kind']=='phase']
    ends=[j for j,r in enumerate(rows) if r['kind']=='complete']
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1],'incomplete pair')
    stops=[r for r in rows if r['kind']=='streamoff']
    check(len(stops)==rows[-1]['streamoff'] and all(0<=r['after_us']<=min(250000,r['exit_us']) for r in stops),'UVC window')
    check(rows[-1]['warnings']-len(stops)==3*rows[-1]['accepted']==3*faults(rows),'unexpected warning')
    check(len(starts)==len(policies),"arm count")
    check(len(policies)==2 and 0 in policies and max(policies) in (1,2,4,7),"control")
    arms=[]
    for a,b,p in zip(starts,ends,policies):
        me,pin,boost=320,0,0
        check(rows[a]['tail']==p,"treatment")
        for r in (rows[a],rows[b]):
            check(r['policy']==2 and (r['floor'],r['transition'],r['mask'])==(40,0,me),'wrong policy')
            check((r["vm"],r["depth"],r["pause"])==(1,8,0) and (r['pin'],r['boost'])==(pin,boost),"settings")
        reads=[r for r in rows[a:b+1] if r['kind']=='worker']
        check([r['start'] for r in reads]==[1,0] and all(r['policy']==0 and
              r['cpus']==([1] if pin else [0,1,2,3]) and r['nice']==(-5 if boost else 0) for r in reads),"worker readback")
        arm=metrics.arm(rows[a:b+1])
        check(arm['capture']['retries']==faults(rows[a:b+1]),'retry accounting')
        arm['capture']['streamoff']=[r['after_us'] for r in rows[a:b+1] if r['kind']=='streamoff']
        check(len(arm['capture']['streamoff'])<=1 and (not arm['capture']['streamoff'] or not arm['capture']['gaps']),'unclean exit')
        check(not any(x["kind"]=="inside" for x in rows[a:b+1]),"unexpected markers")
        frames=[f for row in rows[a:b+1] if row["kind"]=="frames" for f in row["batch"]]
        p1=[frames[i+1] for i in range(720,2071,90)]
        check(len(p1)==16 and all(not f[1] and f[11] for f in p1),"P1 trace")
        arm['p1_qp16']={name:metrics.frame_stats([f for f in p1 if f[13]==16 and f[0] in name])
                        for name in ('C','V','CV')}
        arm['p1_hw_peak_ms']=max(f[11] for f in p1)/1e6
        arm['p1_hw_p95_ms']=metrics.p95([f[11] for f in p1])/1e6
        arm.update(parts(rows[a:b+1],frames))
        c=arm['coverage']
        check(sum(c['cpu'])==c['switch'] and (not pin or c['cpu'][1]==c['switch']),"CPU mismatch")
        arm['worker']=dict(reads[0])
        arm['worker']['changes']=c['changes']
        arm['worker']['change_pct']=100*c['changes']/max(1,c['switch']-1)
        arm['p1_wake_pairs']=arm['edge']['wake_to_run']['n']
        details=[]
        for r in rows[a:b+1]:
            if r['kind']!='edge':continue
            i=r['index']
            f=frames[i]
            late=f[5]*60>1e9
            wake=r['wake']
            switch=next((x for x in r['switch'] if wake and x>=wake[0]),None)
            w=(switch-wake[0])/1e6 if switch is not None else None
            details.append(dict(i=i,src=f[0],jpeg=f[3],qp=f[13],call=f[5]/1e6,late=late,
                     entry=f[9]/1e6,prep=f[10]/1e6,hw=f[11]/1e6,irq_return=f[12]/1e6,
                     outside_core=(f[5]-sum(f[9:13]))/1e6,wake=w))
        arm['source_counts']={origin:sum(x['src']==origin for x in details) for origin in ('C','V')}
        arm['worst_call']=max(details,key=lambda x:x["call"])
        arm['late_detail']=[x for x in details if x['late']]
        arm['irq_return']=stats([x['irq_return'] for x in details])
        arm['jpeg_kib']=stats([x['jpeg']/1024 for x in details])
        arm['p1_hw_only']=sum(x['hw']>1000/60 for x in details)
        arm['split']=split(rows[a:b+1],frames,p)
        arms.append(arm)
    return dict(sha256=sha,arms=arms)

def rounded(x):
    if isinstance(x,float):return round(x,5)
    if isinstance(x,dict):return {k:rounded(v) for k,v in x.items()}
    if isinstance(x,list):return list(map(rounded,x))
    return x

def stats(xs):
    if not xs:return None
    return dict(n=len(xs),mean=statistics.mean(xs),p50=statistics.median(xs),
                p95=metrics.p95(xs),peak=max(xs))

def parts(rows,frames):
    phase=rows[0]
    edge=[r for r in rows if r["kind"]=="edge"]
    check([r["index"] for r in edge]==list(range(721,2072,90)),"missing P1")
    values={}
    def put(key,value):
        values.setdefault(key,[]).append(value/1e6)
    for r in edge:
        f=frames[r['index']]
        k0,k1,k2,k3,k4=r["kernel"]
        poll,ready,dq,cap,src,user,packet,queued,begin=r["user"]
        end=begin+f[5]
        core=sum(f[9:13])
        check(0<k0<=k1<=k2<=k3<=k4 and poll<ready<=dq<=cap<=src<=user<=packet<=queued and
              r['polls']>0 and begin<=0 and core<=k0+1500,"clock alignment")
        fields=dict(before_q=-begin,after_core=k0-core,kcopy=k1-k0,metadata=k2-k1,
                    input_done=k3-k2,capture_done=k4-k3,after_done=ready-k4,
                    poll_tail=dq-ready,capture_dq=cap-dq,input_dq=src-cap,
                    packet_setup=user-src,ucopy=packet-user,requeue=queued-packet,
                    tail=end-queued)
        check(sum(fields.values())==f[5]-core,"accounting")
        for name,t in fields.items():put(name,t)
        put('residual',f[5]-core)
        put('both_copies',k1-k0+packet-user)
        put('return_to_poll',ready-k2)
        if r["wake"] and r["switch"]:
            wake=r["wake"][0]
            switch=next((v for v in r["switch"] if v>=wake),None)
            if switch is not None:
                put("wake_to_run",switch-wake)
                put("run_to_poll",ready-switch)
                put("wake_from_dst",wake-k3)
    net=[p for r in rows if r["kind"]=="sender" for p in r["batch"]]
    coverage=next(r for r in rows if r["kind"]=="coverage")
    check(coverage["push"]==len(net) and coverage["count"]==len(frames),"sender count")
    check(all(len(x) in (4,12) and x[3] in (0,1,2) and 0<=x[2]<=phase['depth'] for x in net),"sender records")
    check(all(x[0]<y[0] and x[1]<y[1] for x,y in zip(net,net[1:])),"send order")
    check([x[0] for x in net]==list(range(len(frames))),"push indices")
    check(sum(x[3]!=0 for x in net)==[r for r in rows if r['kind']=='codec'][-1]['rtp_queue_drops'],"queue reconciliation")
    sent=[x for x in net if len(x)==12]
    check(sent and all(x[3]==0 and min(x[4:])>=0 and x[9]>=x[10] for x in sent),"send timing")
    def us(series,j):return stats([x[j]/1000 for x in series])
    p1=[x for x in sent if x[0] in range(721,2072,90)]
    holds=[x for x in sent if x[11]]
    check([x[0] for x in holds]==([990,1890,2790] if phase['pause'] else []),"hold placement")
    incidents=[]
    for j,x in enumerate(net):
        if x[3]!=1:continue
        nxt=next((y for y in net[j+1:] if y[3]==0),None)
        check(nxt and frames[nxt[0]][1] and x[2]==phase['depth'],"queue recovery")
        prior=max(y[0] for y in net[:j] if frames[y[0]][1])
        at=x[1]
        preceding=[y for y in sent if y[0]<x[0] and at-y[1]<400000]
        def slowest(j):
            y=max(preceding,key=lambda y:y[j])
            return [y[0],y[j]/1000]
        incidents.append(dict(index=x[0],prev_key=prior,after_key_ms=(at-net[prior][1])/1000,
            resumed=nxt[0] if nxt else None,skips=nxt[0]-x[0] if nxt else None,
            gap_ms=(nxt[1]-at)/1000 if nxt else None,
            prepack=slowest(5),pack=slowest(6),write=slowest(7),one_write=slowest(8)))
    return dict(vm=phase['vm'],depth=phase['depth'],pause=phase['pause'],
        edge={k:stats(v) for k,v in values.items()},coverage=coverage,
        sender=dict(n=len(sent),full=sum(x[3]==1 for x in net),skip=sum(x[3]==2 for x in net),
            failed=sum(x[9]!=x[10] for x in sent),peak_queued=max(x[2] for x in net),
            queue_ms=us(sent,4),hold_ms=us(holds,5),holds=[x[0] for x in holds],
            pack_ms=us(sent,6),write_ms=us(sent,7),slow_write_ms=us(sent,8),
            p1_pack_ms=us(p1,6),p1_write_ms=us(p1,7),incidents=incidents))

SIZES=(305095,306527,307251,307025,307405,306165,305053,303371,303077,302213,302963,303719)
def split(rows,frames,p):
    def batch(name):return [x for r in rows if r["kind"]==name for x in r["batch"]]
    def by_index(name):return {r["index"]:r for r in rows if r["kind"]==name}
    check(all(f[3] in SIZES for f in frames),"unexpected input")
    end=next(r for r in rows if r["kind"]=="end")
    count=end['uvc_frames']
    last=[r for r in rows if r["kind"]=="codec"][-1]
    check(last["input_bytes"]==sum(SIZES)*(count//12)+sum(SIZES[:count%12]),"loop bytes")
    check(59.9 < (count-1)*1e9/end['uvc_span_ns'] < 60.1,"cadence")
    tail,edge=by_index('tail'),by_index('edge')
    check(list(tail)==list(edge),"paired work and dequeue")
    sent={x[0]:x for x in batch("sender") if len(x)==12}
    hist={x[0]:x for x in batch("bins")}
    check(set(sent)==set(hist),"RTP bins")
    for i,(idx,cpu,n0,n1,n2,n3,limit) in hist.items():
        check(sum([n0,n1,n2,n3])==sent[i][10] and limit==(1350 if p&4 else 1150),"payload")
    details=[]
    for i,t in tail.items():
        f=frames[i]
        a,b,wd,wc=t['work']
        c,d,dd,dc=t['dq']
        start,end=edge[i]['user'][2:4]
        check(0<=a<=b<=f[9]+2000 and start<=c<=d<=end,"work or dequeue markers")
        check(i in sent,"missing P1 send")
        off=sum(y-x for x,y in zip(t['off'],t['on']) if x<=y)
        x=sent[i]
        m=edge[i]['user']
        w=edge[i]['wake']
        sw=next((v for v in edge[i]['switch'] if w and v>=w[0]),None)
        wake=(sw-w[0])/1e6 if sw is not None else None
        details.append(dict(index=i,pre_submit=-m[8]/1e6,wake=wake,polls=edge[i]["polls"],scene=SIZES.index(f[3]),ref_scene=SIZES.index(frames[i-1][3]),source=f[0],qp=f[13],call=f[5]/1e6,
            hw=f[11]/1e6,irq=f[12]/1e6,dispatch=(b-a)/1e6,worker_wait=wd/1e6,worker_switch=wc,
            dq=(end-start)/1e6,pre=(c-start)/1e6,inner=(d-c)/1e6,post=(end-d)/1e6,
            dq_wait=dd/1e6,dq_switch=dc,off_ms=off/1e6,off_pairs=len(t['off'])==len(t['on']),
            packet_count=x[9],write=x[7]/1000,cpu=hist[i][1]/1000,slow=x[8]/1000))
    keys='pre_submit dispatch worker_wait worker_switch dq pre inner post dq_wait dq_switch off_ms packet_count write cpu slow'.split()
    regular=[f for j,f in enumerate(frames) if 720<=j<=2075 and not f[1] and not frames[j-1][1]]
    check(all(f[11] for f in regular),"missing ordinary commands")
    irq=stats([f[11]/1e6 for f in regular])
    calls=stats([f[5]/1e6 for f in regular])
    key=[x for i,x in sent.items() if i in range(720,2071,90)]
    check(len(key)==16,"missing refresh")
    def tx(s):
        return dict(write=stats([x[7]/1000 for x in s]),cpu=stats([hist[x[0]][1]/1000 for x in s]),
            packets=stats([x[9] for x in s]),slow=stats([x[8]/1000 for x in s]),
            pack=stats([x[6]/1000 for x in s]),bytes=stats([frames[x[0]][2] for x in s]))
    return dict(info=details,regular_hw=irq,regular_calls=calls,regular_on=sum(f[5]*60<=10**9 for f in regular),
                regular_qp=statistics.mean(f[13] for f in regular),refresh_tx=tx(key),all_tx=tx(list(sent.values())),**{k:stats([r[k] for r in details]) for k in keys},
                packets=[sum(x[j] for x in hist.values()) for j in range(2,6)],
                p1_packets=[sum(hist[i][j] for i in tail) for j in range(2,6)],
                slowest=max(x[8] for x in sent.values())/1000,
                p1_bytes=sum(frames[i][2] for i in tail),
                p1_total=sum(sent[i][9] for i in tail))

PAIRS={1:[0,1],2:[2,0],3:[0,4],4:[7,0]}

def summary():
    raw=gzip.decompress((root/'scene.bin.gz').read_bytes())
    check(hashlib.sha256(raw).hexdigest()=='42e492391a598e6be069c64f0cc13ef2202dcf238866f896bd18bbcd9274811a','fixture hash')
    for size in SIZES:
        check(int.from_bytes(raw[:4],'little')==size and raw[4:6]==bytes.fromhex('ffd8') and raw[size+2:size+4]==bytes.fromhex('ffd9'),'JPEG framing')
        raw=raw[4+size:]
    check(not raw,'unexpected image')
    results={str(k): live(k,pair) for k,pair in PAIRS.items()}
    rows,sha=read(0)
    check(sha=='8798586abe105b07a24de7122147629b5ed2eb0d363b6c757b671de70d50c355' and not rows[-1]['warnings'],'pilot')
    fs=[f for r in rows if r['kind']=='frames' for f in r['batch']]
    check(len(fs)==2410 and sum(r['kind']=='edge' for r in rows)==19 and not any(r['kind']=='complete' for r in rows),'pilot cutoff')
    results['pilot']=dict(sha256=sha,encoded=len(fs),completed=False,reason='below original 33 markers',restored=rows[-1])
    return json.dumps(rounded(results),indent=2,allow_nan=False)+'\n'

if __name__=='__main__':
    from chart import chart
    sources()
    check(chart(json.loads(summary()),PAIRS)==(root/'tail.svg').read_text(),'chart drift')
    check(summary()==(root/'summary.json').read_text(),'summary drift')
    print('PASS tail markers, replay, RTP, scheduling, counters, rollback and summary')
