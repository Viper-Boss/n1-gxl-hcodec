"""Reconstruct the A/B runner and check numeric output offline."""
from pathlib import Path
import gzip, hashlib, json, shutil, subprocess, tempfile
import metrics

here=Path(__file__).resolve().parent
docs=here.parent
old=docs/'hcodec-forced'

def run(*args,cwd=here):
    subprocess.run(args,cwd=cwd,check=True)

def verify_sources():
    # Prior checker validates driver helper, Rust source and the shared files.
    run('python3','-B','-c','from verify import check_sources; check_sources()',cwd=old)
    with tempfile.TemporaryDirectory() as root:
        dst=Path(root)/'docs/n1-codec/hcodec-forced'
        dst.mkdir(parents=True)
        for name in ('trial.py','soak.py','test_trial.py'):
            shutil.copyfile(old/name,dst/name)
        patch=str(here/'force32-lab.patch')
        run('git','apply','--check',patch,cwd=root)
        run('git','apply',patch,cwd=root)
        def hashes(where):
            return {k:h for h,k in (l.split() for l in (where/'manifest').read_text().splitlines())}
        before,after=hashes(old),hashes(here)
        if before.keys()!=after.keys():raise ValueError("manifest drift")
        for name,value in after.items():
            expected=hashlib.sha256((dst/name).read_bytes()).hexdigest() if name in ('trial.py','soak.py') else before[name]
            if expected!=value:raise ValueError(name)
        shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',dst/'run_aba.py')
        import tarfile
        with tarfile.open(docs/'hcodec-adaptive-bench.tar.gz') as tf:
            f=next(m for m in tf if m.name.removeprefix('./')=='soak/hc_trace.py')
            (dst/'hc_trace.py').write_bytes(tf.extractfile(f).read())
        run('python3','-B','test_trial.py',cwd=dst)

def verify_data():
    raw=gzip.decompress((here/'live.jsonl.gz').read_bytes())
    rows=list(map(json.loads,raw.splitlines()))
    s=metrics.summarize(rows)
    if json.dumps(s,indent=2,allow_nan=False)+'\n'!=(here/'summary.json').read_text():
        raise ValueError('summary drift')
    for bad in (rows[:-1],
                [{**r,'forced_cap':32} if r['kind']=='phase' else r for r in rows],
                [r for r in rows if r['kind']!='force' or r['index']!=720],
                [r for r in rows if r['kind']!='cma'],
                [{**r,'failed':r['failed']+1} if r['kind']=='cma' else r for r in rows],
                [{**r,'warnings':1} if r['kind']=='restored' else r for r in rows]):
        try:metrics.summarize(bad)
        except ValueError:continue
        raise ValueError("damaged trial accepted")
    print('Data checks passed',hashlib.sha256(raw).hexdigest())

if __name__=='__main__':
    verify_sources()
    verify_data()
