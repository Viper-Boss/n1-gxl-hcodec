"""Offline verification only. Never opens a camera or contacts a host."""
from pathlib import Path
import gzip, hashlib, json, shutil, subprocess, tempfile
import metrics
import importlib.util

here=Path(__file__).resolve().parent
docs=here.parent
prev=docs/'hcodec-idr'
spec=importlib.util.spec_from_file_location("previous",prev/'verify.py')
previous=importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)

def run(*args,cwd=here):
    subprocess.run(args,cwd=cwd,check=True)

def check_data():
    raw=gzip.decompress((here/'live.jsonl.gz').read_bytes())
    rows=list(map(json.loads,raw.splitlines()))
    result=metrics.summarize(rows)
    if json.dumps(result,indent=2,allow_nan=False)+'\n'!=(here/'summary.json').read_text():
        raise ValueError("summary drift")
    for damaged in (rows[:-1],
                    [{**r,'forced_cap':0} if r['kind']=='phase' else r for r in rows],
                    [r for r in rows if r['kind']!='complete'],
                    [r for r in rows if r['kind']!='force' or r['index']!=900],
                    [{**r,'applied':0} if r['kind']=='force' else r for r in rows],
                    [{**r,'warnings':1} if r['kind']=='restored' else r for r in rows]):
        try:metrics.summarize(damaged)
        except ValueError:continue
        raise ValueError("accepted damaged trial")
    print("Data checks passed",hashlib.sha256(raw).hexdigest())

def check_sources():
    run('sh','check_patch.sh')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        previous.extract('n1-codec-source.tar.gz','engine',root/'engine')
        previous.extract('hcodec-adaptive-bench.tar.gz','soak',root)
        shared=docs/'vdec-pscale-live/lab'
        shutil.copyfile(shared/'parallel.rs',root/'engine/src/parallel.rs')
        for patch in (prev/'lab-refresh.patch',here/'schedule.patch'):
            run('git','apply','--check',str(patch),cwd=root)
            run('git','apply',str(patch),cwd=root)
        for p in (shared,prev/'gop',here):
            for f in p.glob('*'):
                if f.suffix in ('.py','.html'):shutil.copyfile(f,root/f.name)
        shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',root/'run_aba.py')
        for line in (here/'manifest').read_text().splitlines():
            digest,name=line.split()
            if name.endswith(('.py','.html')) and hashlib.sha256((root/name).read_bytes()).hexdigest()!=digest:
                raise ValueError('input mismatch '+name)
        run('sha256sum','-c',str(here/'engine.sha256'),cwd=root)
        run('python3','-B','test_trial.py',cwd=root)

if __name__=='__main__':
    check_sources()
    check_data()
