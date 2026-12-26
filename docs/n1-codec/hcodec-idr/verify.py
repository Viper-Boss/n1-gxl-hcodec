"""Rebuild statistics, validate rollback and apply both Rust overlays offline."""
from pathlib import Path
import gzip, hashlib, importlib.util, json, shutil, subprocess, tarfile, tempfile

here=Path(__file__).resolve().parent
docs=here.parent
lab=docs/'vdec-pscale-live/lab'

def run(*args,cwd=here):
    subprocess.run(args,cwd=cwd,check=True)

def extract(archive,prefix,target):
    with tarfile.open(docs/archive) as t:
        for m in t:
            name=m.name.removeprefix('./')
            if not m.isfile() or not name.startswith(prefix+'/'):continue
            path=target/name[len(prefix)+1:]
            if not path.resolve().is_relative_to(target):raise ValueError(name)
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(t.extractfile(m).read())

def check(data,sub):
    src=here/sub
    spec=importlib.util.spec_from_file_location('metrics_'+sub,src/'metrics.py')
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    raw=gzip.decompress((src/'live.jsonl.gz').read_bytes())
    rows=list(map(json.loads,raw.splitlines()))
    result=mod.summarize(rows)
    if sub=='accept':
        incomplete=gzip.decompress((src/'interrupted.jsonl.gz').read_bytes())
        if hashlib.sha256(incomplete).hexdigest()!='000367a98ccf0286e193b718387f03351af9f0fdcf30a4a35aaf31ed890f2753':
            raise ValueError('interrupted data drift')
        rejected=list(map(json.loads,incomplete.splitlines()))
        try:mod.summarize(rejected)
        except ValueError:pass
        else:raise ValueError('interrupted run passed')
        if rejected[-1]['warnings']!=1 or not all(rejected[-1][k] for k in ('stock','uvc30','onekvm_unchanged')):
            raise ValueError('interrupted rollback')
    if json.dumps(result,indent=2,allow_nan=False)+'\n'!=(src/'summary.json').read_text():
        raise ValueError('summary drift')
    for damaged in (rows[:-1],[{**r,'cap':1} if r['kind']=='phase' else r for r in rows],
                    [r for r in rows if r['kind']!='complete'],
                    [{**r,'uvc_frames':0} if r['kind']=='end' else r for r in rows]):
        try:mod.summarize(damaged)
        except ValueError:continue
        raise ValueError('accepted invalid trial')
    for p in (lab,src):
        for f in p.glob('*'):
            if f.suffix in ('.py','.html','.c'):shutil.copyfile(f,data/f.name)
    shutil.copyfile(docs/'vdec-pscale-aba/run_aba.py',data/'run_aba.py')
    for line in (src/'manifest').read_text().splitlines():
        digest,name=line.split()
        if name.endswith(('.py','.html')) and hashlib.sha256((data/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('input mismatch '+name)
    run('python3','-B','test_trial.py',cwd=data)
    print(sub,hashlib.sha256(raw).hexdigest())

if __name__=='__main__':
    run('sh','check_patch.sh')
    for sub in ('idr','gop','accept'):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            extract('n1-codec-source.tar.gz','engine',root/'engine')
            if sub!='accept':
                extract('hcodec-adaptive-bench.tar.gz','soak',root)
                shutil.copyfile(lab/'parallel.rs',root/'engine/src/parallel.rs')
            if sub!='idr':
                patch=here/('engine-refresh.patch' if sub=='accept' else 'lab-refresh.patch')
                run('git','apply','--check',str(patch),cwd=root)
                run('git','apply',str(patch),cwd=root)
            check(root,sub)
