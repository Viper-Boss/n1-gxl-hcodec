"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import sys
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
baseline=root.parent/'hcodec-allp320'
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
        apply(baseline/'allp320.patch')
        run('sha256sum','-c',baseline/'source.sha256',cwd=d)
        apply(root/'ordinary.patch')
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
        apply(baseline/'scope-lab.patch')
        apply(root/'lab.patch')
        apply(root/'tap.patch')
        run('sha256sum','-c',root/'engine.sha256',cwd=d)
        edges=(baseline/'text-edges.json').read_text().strip()
        check(len(json.loads(edges))==6302,"edge mask")
        viewer=d/'viewer.html'
        viewer.write_bytes(viewer.read_text().replace('@@TEXT_EDGES@@',edges).encode())
        before=dict(reversed(line.split()) for line in (baseline/'manifest').read_text().splitlines())
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name not in ('trial.py','amvenc_avc.ko','soak.py','n1-codec-engine-arm64'):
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
    check(len(markers)==1 and markers[0]['ordinary']==len(ordinary) and markers[0]['writes']==len(ordinary),'writes')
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
    check(len(starts)==len(ends)==2 and starts[0]<ends[0]<starts[1]<ends[1] and len(set(order))==2,'pair')
    arms=[arm(rows[a:b+1],s) for a,b,s in zip(starts,ends,order)]
    for obj,i,j in zip(arms,starts,ends):
        obj["continuous"]=continuous(k,obj['extend'],rows[i:j+1])
    return dict(sha256=hashlib.sha256(raw).hexdigest(),arms=arms,restored=end)


def continuous(k,level,rows):
    import math,struct
    fs=[f for r in rows if r["kind"]=="frames" for f in r["batch"]]
    raw=gzip.decompress((root/f'q{k}-{level}.json.gz').read_bytes())
    obj=json.loads(raw)
    check((obj["level"],obj["run"],obj["frames"])==(level,k,len(fs)),"quality pairing")
    q=obj["quality"]
    check([r["i"] for r in q]==list(range(720,2160)),"coverage")
    check([j for j in range(720,2160) if fs[j][1]]==list(range(720,2160,90)),"key overlap")
    check(all(sizes[r["phase"]]==fs[r["i"]][3] for r in q),"phase")
    def db(sse,n=130560):return 10*math.log10(65025*n/sse)
    def score(group):
        mean=statistics.mean
        return dict(n=len(group),psnr=db(mean(r["sse"] for r in group)),
            median=statistics.median(db(r["sse"]) for r in group),minimum=min(db(r["sse"]) for r in group),
            low=sum(db(r["sse"])<20 for r in group),ssim=mean(r["ssim"] for r in group),
            contrast=mean(r["signed"] for r in group)/531619,
            edge_mae=mean(r["edgeErr"] for r in group)/6302,
            qp=mean(fs[r["i"]][13] for r in group),
            hw_ms=mean(fs[r["i"]][11] for r in group)/1e6,call_ms=mean(fs[r["i"]][5] for r in group)/1e6)
    samples=[r for r in rows if r.get("q") and r["skew"]<=1 and 720<=r["index"]<2160]
    delta=[abs(db(r['q'][1])-db(q[r["index"]-720]["sse"])) for r in samples]
    def diag(prefix):
        data=gzip.decompress((root/f'{prefix}{k}-{level}.json.gz').read_bytes())
        return json.loads(data),hashlib.sha256(data).hexdigest()
    (hw,sw,done),chash=diag('chrome')
    check(hw['hw']=='prefer-hardware' and sw['hw']=='prefer-software' and hw['rows']==sw['rows'] and done=={'done':True},"WebCodecs preferences")
    web=hw['rows']
    check([r[0] for r in web]==list(range(1440)),'browser coverage')
    mv,mhash=diag("mv")
    check(len(mv)==len(web) and all(r[0]+720==m['i'] and r[2:4]==[m['top'],m['peakY']] for r,m in zip(web,mv)),"second decoder")
    def stats(w):
        post=[x for x in w if db(x[1])<20]
        return dict(n=len(w),low=len(post),white=sum(x[3]>200 for x in w),
            pooled=db(statistics.mean(x[1] for x in w)),median=statistics.median(db(x[1]) for x in w),
            minimum=min(db(x[1]) for x in w),contrast=statistics.mean(x[4] for x in w)/531619,
            top_min=min((x[2]/x[1] for x in post),default=None),
            worst_body=min(db(x[1]-x[2],126720) for x in w),
            body=db(statistics.mean(x[1]-x[2] for x in w),126720))
    events=[]
    for j in range(0,1440,90):
        bright=[i for i in range(j,j+90) if web[i][3]>200]
        if not bright:continue
        t=bright[0]
        a=fs[720+t]
        events.append(dict(index=t+720,position=t%90,source=a[0],prev=fs[719+t][0],phase=q[t]['phase'],qp=a[13],
            onset=mv[t]['new'],white=len(bright),last=bright[-1]%90,low=stats(web[j:j+90])['low']))
    live=[abs(db(r['q'][1])-db(web[r['index']-720][1])) for r in samples]
    wc=dict(sha256=chash,mv_sha256=mhash,live_max=max(live),live_median=statistics.median(live),
            ffmpeg_different=sum(a['sse']!=b[1] for a,b in zip(q,web)),events=events,
            all=stats(web),p1_60=stats([r for r in web if 1<=r[0]%90<=60]),
            position=[stats(web[j::90]) for j in range(90)])
    scalar,shash=diag("scalar")
    sq=scalar['quality']
    check(scalar["stream_sha256"]==obj["stream_sha256"] and len(sq)==len(q) and
          all(v['i']==r[0]+720 and (db(v['sse'])<20)==(db(r[1])<20) for v,r in zip(sq,web)),"scalar low scores")
    blocks,bhash=diag("mb")
    check([m['i'] for m in blocks]==[e['index'] for e in events],"onset alignment")
    for m,e in zip(blocks,events):
        check(m['count']==m['intra']==e['onset'][0]>0 and m['skip']==0 and
              e['onset'][1:]==[0,0] and e['white']==90-e['position'] and e['position']>0,"onset labels")
    wc.update(blocks=blocks,blocks_sha256=bhash,scalar_sha256=shash,
              scalar_ssim=statistics.mean(v['ssim'] for v in sq if 1<=v['i']%90<=60),
              scalar_max_db=max(abs(db(v["sse"])-db(r[1])) for v,r in zip(sq,web)))
    return dict(chrome=wc,sha256=hashlib.sha256(raw).hexdigest(),matched=len(delta),max_diff=max(delta),
                median_diff=statistics.median(delta),p1_60=score([r for r in q if 1<=r["i"]%90<=60]),
                position=[score(q[j::90]) for j in range(90)])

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

PAIRS=dict(enumerate([[320,192],[256,224],[288,320]]))
if __name__=='__main__':
    import runpy
    sources()
    draw=runpy.run_path(str(root/'chart.py'))['chart']
    check(draw(json.loads(summary()))==(root/'sweep.svg').read_text(),'chart drift')
    check(summary()==(root/'summary.json').read_text(),'summary drift')
    print('PASS kernel, counter, fixture, browser, timing, stability and restoration')
