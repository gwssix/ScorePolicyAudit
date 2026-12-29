"""Pure standard-library transport for synthetic, locally generated examples."""
from pathlib import Path
import csv, io, sys, json, hashlib, tempfile, zipfile, math, os, shutil
WHEEL='d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d'
VERSION='1.0.0'
EVENTS=('introduced_fn','resolved_fn','introduced_fp','resolved_fp')
def require(x,why):
    if not x:raise ValueError(why)
def dump(o):
    return (json.dumps(o,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode()
def sha(x):return hashlib.sha256(x if isinstance(x,bytes)else x.read_bytes()).hexdigest()
def write(p,b):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb')as f:f.write(b)
def table(columns,rows):
    buf=io.StringIO(newline='')
    w=csv.writer(buf,lineterminator='\n');w.writerow(columns);w.writerows(rows)
    return buf.getvalue().encode()
def export(p,rr):
    rr=list(rr);require(rr,'empty table');keys=list(rr[0])
    require(all(set(row)==set(keys)for row in rr),'uneven table')
    write(p,table(keys,([row[k]for k in keys] for row in rr)))
def parse(b):return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
def get(p):return json.loads(p.read_bytes())
def room(p):
    require(shutil.disk_usage(p).free>10*2**30,'disk reserve')
def install(wheel,folder):
    require(sha(wheel)==WHEEL,'wheel checksum')
    require(sys.version_info[:3]==(3,11,9)and not sys.flags.optimize,'use unoptimized CPython 3.11.9')
    root=folder.resolve()
    root.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(wheel) as f:
        members=sorted((n,sha(f.read(n))) for n in f.namelist() if n.startswith('scorepolicyaudit/') and
                       (n.endswith('.py') or (n.startswith('scorepolicyaudit/schemas/') and n.endswith('.json'))))
        require(len(members)==30 and sha(json.dumps(members,separators=(',',':')).encode())=='93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081','wheel sources')
        for n in f.namelist():
            if not n.startswith('scorepolicyaudit/')or n.endswith('/'):continue
            p=(root/n).resolve()
            example=n in {f'scorepolicyaudit/samples/{k}/{name}.csv' for k in ('alpha','beta') for name in ('scores','labels')}
            require(p.is_relative_to(root) and (p.suffix in ('.py','.json') or example),'wheel path')
            z=f.read(n);write(p,z);require(sha(z)==sha(p),'extraction')
    return root
def load(root):
    require('scorepolicyaudit' not in sys.modules,'fresh interpreter')
    sys.path.insert(0,str(root))
    import scorepolicyaudit as spa
    from scorepolicyaudit._record import source_fingerprint
    require(spa.__version__==VERSION and Path(spa.__file__).resolve().parents[1]==root.resolve(),'package origin')
    require(source_fingerprint()=='93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081','installed implementation')
    return spa
def fixture(n,seed):
    return [(f'{k:05d}',(37*k+11*seed+7)%101,(53*k+19*seed+3)%101,int((23*k+17*seed)%47<22))for k in range(n)]
def meta(model,seed='fixed',precision='binary64',unit='widget'):
    return dict(task='synthetic-binary',cohort='synthetic',positive_definition='label=1',unit=unit,
               window='fixed',split='test',model=model,checkpoint='fixed',fold='one',seed=seed,
               precision=precision,scale='probability',transform='identity')
def scorefile(v):
    return table(['observation_id','score'],((k,f'{s//100}.{s%100:02d}') for k,s,y in v))
def register(api,folder,rows,header):
    write(folder/'scores.csv',scorefile(rows))
    write(folder/'labels.csv',table(['observation_id','y_true'],((k,y) for k,s,y in rows)))
    api.register(folder,dict(header))
def evaluate(api,folder,out,cutoff=50):
    rows=api.apply(api.load_scores(folder),api.freeze(cutoff=f'{cutoff/100:.2f}',reason='fixed audit test'))
    return api.evaluate(rows,api.load_labels(folder),out=out).path
def altered_metric(buf):
    rr=parse(buf)
    m,=[r for r in rr if r['metric']=='fp']
    for k in ('numerator','value'):m[k]=str(int(float(m[k]))+1)
    return table(list(rr[0]),[list(r.values())for r in rr])
def runtime_dir(root):
    root.mkdir(parents=True,exist_ok=True)
    tempfile.tempdir=str(root.resolve())
    return root.resolve()
