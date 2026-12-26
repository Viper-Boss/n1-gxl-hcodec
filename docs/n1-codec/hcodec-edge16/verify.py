"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import sys
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
prior_run=root.parent/'hcodec-ordinary-sweep'
baseline=root.parent/'hcodec-allp320'
previous=root.parent/'hcodec-me-sched'
tail=root.parent/'hcodec-tail320'
sys.path.insert(0,str(tail))
import verify as replay
sys.path.insert(0,str(root))
import edge_metrics as metrics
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
        apply(root/'reference.patch')
        apply(root/'qp50.patch')
        run('sha256sum','-c',root/'source.sha256',cwd=d)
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
        apply(root/'lab.patch')
        apply(prior_run/'tap.patch')
        run('sha256sum','-c',prior_run/'engine.sha256',cwd=d)
        apply(root/'cpu.patch')
        run('sha256sum','-c',root/'engine.sha256',cwd=d)
        edges=(baseline/'text-edges.json').read_text().strip()
        check(len(json.loads(edges))==6302,"edge mask")
        viewer=d/'viewer.html'
        viewer.write_bytes(viewer.read_text().replace('@@TEXT_EDGES@@',edges).encode())
        before=dict(reversed(line.split()) for line in (prior_run/'manifest').read_text().splitlines())
        for line in (root/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name not in ('trial.py','amvenc_avc.ko','soak.py','hc_trace.py','n1-codec-engine-arm64','choice'):
                check(before[name]==digest,'unintended change '+name)
            if name.endswith(('.py','.html')):
                check(hashlib.sha256((d/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
        run('python3','-B','test_trial.py',cwd=d)
        apply(root/'lean.patch')
        for line in (root/'lean.manifest').read_text().splitlines():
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

def arm(rows,scope):
    phase,end=rows[0],rows[-1]
    check(phase['tail']==0 and phase['level']=='0','tail defaults')
    for r in (phase,end):
        check([r[k] for k in ('extend','mask','mode','vm','depth','pause','pin','boost','policy','floor','transition','forced_cap','cap','protect')]==
               [320,320,3,1,8,0,0,0,2,40,0,32,34,1] and r['fix']==scope,'treatment')
    workers=[r for r in rows if r['kind']=='worker']
    check([r['start'] for r in workers]==[1,0] and all(r['cpus']==[0,1,2,3] and r['nice']==r['policy']==0 for r in workers),'scheduling')
    frames=[x for r in rows if r['kind']=='frames' for x in r['batch']]
    markers=[r for r in rows if r['kind']=='setup']
    ordinary=[i for i,f in enumerate(frames) if i and not f[1] and not frames[i-1][1]]
    check(len(markers)==1 and markers[0]['ordinary']==len(ordinary) and markers[0]['writes']==len(ordinary),'writes')
    out=metrics.arm(rows)
    check(out['capture']['retries']==replay.faults(rows),'retry counts')
    out.update(extend=320,fix=scope,setup=markers[0],**replay.parts(rows,frames))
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
        part=rows[i:j+1]
        code=510-10*obj["fix"]
        fs=[f for r in part if r["kind"]=="frames" for f in r["batch"]]
        check(bool(part[0].get("lean"))==bool(k),"measurement mode")
        if not k:obj["stages"]=diagnose(k,code,part,fs)
        obj["quality16"]=quality(k,code,part,fs)
        decoded=json.loads(gzip.decompress((root/f'out{k}-{code}.json.gz').read_bytes()))
        ranges=[]
        for idx,r in enumerate(decoded):
            if r[1]<=200:continue
            if not ranges or idx!=ranges[-1][1]+1:ranges.append([idx,idx])
            else:ranges[-1][1]=idx
        obj['ranges']=ranges
        check(all(fs[j][0]=='C' and fs[j][13]==51 for j,_ in ranges),'onset path')
        check(all(t['count']==t['intra'] and t['skip']==0 for t in obj['quality16']['mb']),'MB labels')
        check(not obj['fix'] or (not ranges and not obj['quality16']['qp51']),'candidate')
        if not k:
            st=obj['stages']
            check(st['sw_mismatch']==st['ref_mismatch']==st['recon_white']==0,'surface checks')
            check(not obj['fix'] or st['reversed_match']==len(fs),'candidate recon')
    return dict(sha256=hashlib.sha256(raw).hexdigest(),arms=arms,restored=end)


def diagnose(k,code,rows,fs):
    import math,statistics
    from collections import Counter
    def read(name):
        return json.loads(gzip.decompress((root/f'{name}{k}-{code}.json.gz').read_bytes()))
    def batch(kind):
        return [x for r in rows if r["kind"]==kind for x in r['batch']]
    sf=batch('surface')
    cpu=batch('software')
    dec=read('out')
    check(len(sf)==len(fs)==len(dec),'surfaces')
    check([i for i,f in enumerate(fs) if f[0]=='C']==[r[0] for r in cpu],"CPU alignment")
    check(all(0<v[5]<=489600 and 0<v[4]<=255 for v in sf),'recon luma')
    cpu_by={r[0]:r for r in cpu}
    refs=[i for i in range(1,len(fs)) if not fs[i][1]]
    badref=[i for i in refs if sf[i][:3]!=sf[i-1][3:]]
    def flag(i):return dec[i][1]>200
    ons=[i for i in range(len(fs)) if flag(i) and (not i or not flag(i-1) or fs[i][1])]
    events=[]
    for i in ons:
        last=i
        while last+1<len(fs) and not fs[last+1][1] and flag(last+1):last+=1
        events.append(dict(index=i,prev=fs[i-1][0],source=fs[i][0],qp=fs[i][13],
          last=last,slot=cpu_by.get(i,[None,None])[1],cpu=cpu_by.get(i,[])[2:],
          reference=sf[i][:3],recon=sf[i][3:],output=dec[i][:3]))
    bad=[i for i,r in enumerate(sf) if r[3]!=dec[i][3]]
    starts=[i for i in bad if i==0 or i-1 not in bad or fs[i][1]]
    divergences=[dict(index=i,source=fs[i][0],qp=fs[i][13],peak=dec[i][1]) for i in starts]
    return dict(divergences=divergences,count=len(sf),cpu=len(cpu),sw_mismatch=sum(c[2:5]!=c[5:] for c in cpu),
        sw_peaks=dict(Counter(str(c[3]) for c in cpu)),sw_white=sum(c[3]>200 for c in cpu),
        sw_crc_count=len(set(c[2] for c in cpu)),ref_count=len(refs),ref_mismatch=len(badref),
        recon_peak=max(v[4] for v in sf),recon_white=sum(v[4]>200 for v in sf),
        out_white=sum(flag(i) for i in range(len(fs))),raw_match=sum(v[3]==a[0] for v,a in zip(sf,dec)),
        reversed_match=sum(v[3]==a[3] for v,a in zip(sf,dec)),line_match=sum(v[4:]==a[1:3] for v,a in zip(sf,dec)),
        first_row_diff=max(abs(v[5]-a[2]) for v,a in zip(sf,dec)),events=events,
        max_p_qp=max(fs[i][13] for i in refs))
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


PAIRS={0:[0,1],1:[1,0]}
if __name__=='__main__':
    import runpy
    sources()
    draw=runpy.run_path(str(root/'chart.py'))['chart']
    check(draw(json.loads(summary()))==(root/'edge.svg').read_text(),'chart drift')
    run('sha256sum','-c','records.sha256')
    check(summary()==(root/'summary.json').read_text(),'summary drift')
    print('PASS kernel, controller, CPU, reference, decoded stream, playback and restoration')
