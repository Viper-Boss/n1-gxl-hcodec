"""Offline verification and summary. All hardware traces are numeric."""
from pathlib import Path
import gzip,hashlib,json,shutil,subprocess,tempfile,tarfile,statistics
import metrics

root=Path(__file__).resolve().parent
docs=root.parent
prior=docs/'hcodec-me'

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
        apply(root/'diagnostic.patch')
        run('sha256sum','-c',root/'diagnostic.sha256',cwd=d)
        apply(root/'forced-floor.patch')
        run('sha256sum','-c',root/'candidate.sha256',cwd=d)
        run('python3','-B',root/'test_floor.py',d/'venc-h264/venc_v4l2.c')
        path='engine/src/source_switch.rs'
        (d/path).parent.mkdir(parents=True)
        with tarfile.open(docs/'hcodec-adaptive-bench.tar.gz') as tf:
            for n in (path,'hc_trace.py'):
                m=next(f for f in tf if f.name.removeprefix('./')=='soak/'+n)
                (d/n).write_bytes(tf.extractfile(m).read())
        apply(prior/'fixed-engine.patch')
        apply(root/'stress.patch')
        shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',d/'run_aba.py')
        shutil.copyfile(prior/'soak.py',d/'soak.py')
        for prefix,test in [('compare','test_trial.py'),('reverse','test_reverse.py'),('confirm','test_confirm.py')]:
            shutil.copyfile(root/(prefix+'-trial.py'),d/'trial.py')
            shutil.copyfile(root/test,d/test)
            run('python3','-B',test,cwd=d)
        for p in ('diag','candidate','compare'):
            h=(root/(p+'-manifest')).read_text().split()[0]
            check(hashlib.sha256((root/(p+'-trial.py')).read_bytes()).hexdigest()==h,p)
        check((root/'compare-trial.py').read_text().replace('floor=44 if i else 0','floor=0 if i else 44')==
              (root/'reverse-trial.py').read_text(),'arm order')
        check(hashlib.sha256((root/'stress.py').read_bytes()).hexdigest()==
              (root/'stress.manifest').read_text().split()[0],'stress wrapper')

def read(n):
    rows=list(map(json.loads,gzip.open(root/(n+'.jsonl.gz'))))
    r=rows[-1]
    check(r['kind']=='restored' and all(r[k] for k in ('stock','uvc30','onekvm_unchanged')),n+' rollback')
    check(r.get('failed',r.get('cma',{}).get('failed'))==0,n+' CMA')
    return rows

def faults(rows,seq,bytes_,qp):
    req=[r for r in rows if r['kind']=='gxl_request']
    f=[r for r in rows if r['kind']=='gxl_fault']
    check(len(req)==1 and req[0]['seq']==seq and req[0]['forced']==req[0]['idr']==1
          and req[0]['qp']==qp and req[0]['capture']==1048576,'request')
    check([a['sample'] for a in f]==[0,1] and rows[-1]['warnings']==5,'snapshots')
    for a in f:
        check((a['cmd'],a['sw'],a['hw'],a['wait'],a['limit_ms'],a['qp'])==(3,3,5,0,120,qp),'timeout')
        check(a['bytes']==bytes_ and 0<bytes_<a['capacity']==1048576 and a['output']==0,'bytes')
        check(a['gate']==32767 and a['mask']==1 and a['irq']==0,'clock and mailbox')
    check(f[0]['us']<f[1]['us'] and f[0]['mb']==f[1]['mb'],'progress')
    return dict(seq=seq,qp=qp,bytes=bytes_,mb=hex(f[0]['mb']),us=[a['us'] for a in f])

def fixed():
    failures={}
    for name,seq,size,qp in [('fixed-diagnostic',9,74354,32),('run2',9,74354,32),
                            ('run3',9,130615,38),('run4',0,63236,38),('run5',9,74922,32),
                            ('run7',0,63236,38),('run9',9,74354,32),('live-interrupted',810,55975,32),
                            ('live-comparison',1260,46377,32)]:
        rows=read(name)
        failures[name]=faults(rows,seq,size,qp)
        if name.startswith('live'):
            check(any(x['kind']=='force' and x['index']==seq and x['scheduled'] and not x['applied'] for x in rows),'live failure')
        else:
            check(rows[0]['scene']==55 and rows[1]['frames']==seq and rows[1]['code']==1,'synthetic stop')
    excluded=read('run6')
    check(excluded[1]['frames']==270 and len(excluded)==3,'incomplete trace')
    r=read('run8')
    check(r[0]['floor']==44 and r[0]['slices']==0 and r[1]['frames']==270 and r[1]['code']==0 and r[-1]['warnings']==0,'fixed run')
    keys=r[2]['samples']
    check([a[0] for a in keys]==list(range(9,270,9)) and all(a[1]=='VC'[a[0]%2] and a[2]==44 and 0<a[5]<=a[4] for a in keys),'forced sample')
    return dict(failures=failures,verified=len(keys),mean_ms=statistics.mean(a[4] for a in keys)/1e6,
                max_ms=max(a[4] for a in keys)/1e6)

def live(name,floors):
    rows=read(name)
    starts=[i for i,r in enumerate(rows) if r['kind']=='phase']
    check([rows[i].get('floor',0) for i in starts]==floors,'floor order')
    if name=='live-comparison':
        # Validate the failed second arm independently and retain only the complete first arm here.
        faults(rows[starts[1]:],1260,46377,32)
        rows=rows[:starts[1]]
        starts=starts[:1]
    else:check(rows[-1]['warnings']==0,'warning')
    arms=[rows[i:j] for i,j in zip(starts,starts[1:]+[len(rows)])]
    result=[]
    sample=[{r["index"]:r for r in a if r["kind"]=="browser" and r.get("q") and r["skew"]<=1} for a in arms]
    both=set.intersection(*(set(group) for group in sample))
    for a,group in zip(arms,sample):
        p=a[0]
        check((p['mode'],p['level'],p['mask'],p['protect'],p['forced_cap'],p['cap'],p['interval'])==
              (3,'0',0,1,32,34,4),'settings')
        check(len([r for r in a if r['kind']=='complete'])==1,'interrupted')
        r=metrics.arm(a)
        c=r['capture']
        b=r['browser']
        e=r['encoding']
        result.append(dict(floor=p.get('floor',0),forced=c['forced'],encoded=c['encoded'],
            errors=c['encode_errors'],jpeg=c['jpeg_bytes'],encoded_mbps=c['encoded_mbps'],drop_pct=c['drop_pct'],
            fps=b['presented'],rx=b['mbps'],latency=b['p50_ms'],p95=b['p95_ms'],freeze=b['freezeCount'],
            drops=b['framesDropped'],cma_min=r['cma']['min_mib'],cpu=r['host']['system_pct'],
            positions={k:{v:e[k][v] for v in ('qp','mean_ms','max_ms','above','h264')} for k in ('scheduledIDR','P1','P2')},
            quality={k:metrics.quality([group[i] for i in sorted(both) if i%90==j])
                     for j,k in [(0,'IDR'),(1,'P1'),(2,'P2'),(30,'P30')]}))
    return result

def overloaded():
    # These arms cannot be used for scheduled quality or P1 comparisons.
    rows=read('live-confirm')
    starts=[i for i,r in enumerate(rows) if r['kind']=='phase']
    check(len(starts)==2 and rows[-1]['warnings']==0,'repeat')
    results=[]
    for i,j in zip(starts,starts[1:]+[len(rows)]):
        a=rows[i:j]
        def g(k):return [r for r in a if r['kind']==k]
        check(len(g('complete'))==1 and a[0]['floor']==44 and g('complete')[0]['floor']==44,'guard')
        check(all(x['failed']==0 for x in g('cma')),'allocation')
        fs=[x for r in g('frames') for x in r['batch']]
        count=g('codec')[-1]
        check(len(fs)==count['h264_frames'] and sum(x[2] for x in fs)==count['h264_bytes'],'frames')
        signals=g('force')
        hits=[r['index'] for r in signals if r['applied']]
        missing=[r['index'] for r in signals if r['scheduled'] and not r['applied']]
        check([r['index'] for r in signals if r['scheduled']]==list(range(720,3601,90)),'schedule')
        check(len(hits)==len(set(hits))==g('refresh')[0]['forced'] and missing,'forced count')
        check(all(fs[k][1]==1 and fs[k][13]==44 for k in hits) and not count['encode_errors'],'forced QP')
        b=[r for r in g('browser') if r.get('framesDecoded')]
        last=b[-1]
        dt=(last['t']-b[0]['t'])/1000
        check(dt>50 and all(x['connected'] and x['h264'] for x in b),'viewer')
        end=g('end')[0]
        sec=end['uvc_span_ns']/1e9
        results.append(dict(encoded=len(fs),errors=count['encode_errors'],requested=g('refresh')[0]['requested'],
            forced=len(hits),missed_schedule=missing,queue_drops=count['rtp_queue_drops'],gaps=end['sequence_gaps'],
            jpeg=count['input_bytes']/end['uvc_frames'],encoded_mbps=count['h264_bytes']*8/sec/1e6,
            fps=(last['rendered']-b[0]['rendered'])/dt,freezes=last['freezeCount'],lost=last['packetsLost'],
            cma_min=min(r['free_kib'] for r in g('cma'))/1024))
    return results

def summary():
    for line in (root/'records.sha256').read_text().splitlines():
        h,n=line.split()
        check(hashlib.sha256(gzip.decompress((root/(n+'.gz')).read_bytes())).hexdigest()==h,n)
    return metrics.rounded(dict(synthetic=fixed(),diagnostic=live('live-diagnostic',[0,0]),
                                 comparison=live('live-comparison',[44,0]),confirm=overloaded()))

if __name__=='__main__':
    sources()
    computed=json.dumps(summary(),indent=2,allow_nan=False)+'\n'
    check(computed==(root/'summary.json').read_text(),'summary mismatch')
    print('PASS: hashes, rollback, timeouts, synthetic controls and live comparison')
