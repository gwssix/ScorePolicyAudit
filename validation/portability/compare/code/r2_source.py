"""Materialize only the selected existing public panels. No network or fitting."""
from pathlib import Path
from itertools import permutations
import csv, itertools, io, json, hashlib, math, sys
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
import r2_common
if not __debug__: raise RuntimeError('Assertions required')
def h(value):return hashlib.sha256(value if isinstance(value,bytes)else value.read_bytes()).hexdigest()
def data(p):return json.loads(p.read_bytes())
def table(p):return list(csv.DictReader(io.StringIO(p.read_text(encoding='utf-8-sig'))))
def seq(arr):return h(json.dumps(list(arr),separators=(',',':'),ensure_ascii=False).encode())
def encode(v):return (json.dumps(v,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))+'\n').encode()
def emit(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb')as f:f.write(obj if isinstance(obj,bytes)else encode(obj))
def pinned(root):
    cfg=data(ROOT/'checks/r2_plan.json')
    for f,checksum in cfg['public_aggregate_pins'].items():
        assert h(root/'output/tables'/f)==checksum
    return cfg
def source(root,did,cfg):
    td=root/'output/tables'
    meta,=[r for r in table(td/'sources.csv')if r['did']==did]
    models={r['family']:r for r in table(td/'models.csv')if r['did']==did}
    assert len(models)==int(meta['models'])and set(cfg['fixed_models'])<=set(models)
    path=root/'local/panels'/f'{did}.csv'
    assert h(path)==meta['panel_sha256']
    panel=table(path)
    assert list(panel[0])==['row_id','y']+list(models)
    keys=[r['row_id']for r in panel];labels=[int(r['y'])for r in panel]
    assert len(set(keys))==int(meta['test_n'])==len(panel)and set(labels)=={0,1} and sum(labels)==int(meta['P'])
    assert seq(map(int,keys))==meta['test_keys_sha256']
    for family,model in models.items():
        assert seq(float.fromhex(z[family]).hex()for z in panel)==model['vector_sha256']
        assert all(0<=float.fromhex(z[family])<=1 for z in panel)
    specs={}
    for family,model in models.items():
        t=meta['task']
        specs[family]=dict(task='binary-openml-'+t,cohort='openml-'+did+'-version-'+meta['dataset_version'],
          positive_definition='source-class-'+meta['event'],unit=cfg['unit'],window='as-recorded',
          split='external',model=meta['source']+'-'+t+'-'+model['public_id'],checkpoint='as-archived-with-configuration',
          fold='repeat0-test0',seed='not-harmonized-between-configurations',precision='binary64',scale='probability',
          transform='published-probability-aligned-to-task-event')
    assert len({d['model']for d in specs.values()})==len(models)
    return path,panel,specs
def prepare(folder,path,panel,specs,cfg,with_alternate=True):
    # Transform the alternative layout only in a private ephemeral folder.
    target=list(cfg['fixed_models']);out={}
    for family in specs:
        dest=folder/family;dest.mkdir(parents=True)
        r2_common.convert(path,['row_id','y',family],dest)
        out['original',family]=dest
    if with_alternate:
        alt=folder/'alternate.csv'
        with alt.open('x',encoding='utf-8',newline='')as f:
            w=csv.writer(f);w.writerow(['candidate','outcome','reference','key'])
            for r in panel:w.writerow([r[target[1]],r['y'],r[target[0]],r['row_id']])
        for family,field in zip(target,['reference','candidate'],strict=True):
            dest=folder/('alt_'+family);dest.mkdir()
            r2_common.convert(alt,['key','outcome',field],dest)
            assert all(h(dest/f)==h(out['original',family]/f)for f in ('scores.csv','labels.csv'))
            out['remapped',family]=dest
    for (kind,fam),d in out.items():
        x=table(d/'scores.csv');y=table(d/'labels.csv')
        assert all(u['observation_id']==v['observation_id']==w['row_id']and v['y_true']==w['y']and
            float(u['score']).hex()==float.fromhex(w[fam]).hex()for u,v,w in zip(x,y,panel,strict=True))
    return out
def trials(specs,cfg):
    def task(name,l,r,c1,c2,allow,guard=0,fault='none',layout='original'):
        return dict(name=name,l=l,r=r,c1=c1,c2=c2,allow=list(allow),guard=guard,fault=fault,layout=layout)
    sc=('model','scores')
    for l,r in permutations(specs,2):
        for c in cfg['cutoffs']:yield task('model',l,r,c,c,sc)
    for m in specs:yield task('cutoff',m,m,'0.50','0.70',['cutoff'])
    first,second=cfg['fixed_models']
    yield task('schema',first,second,'0.50','0.50',sc,layout='remapped')
    for guard in (0,1):
        yield task('mixed',first,second,'0.50','0.70',sc+('cutoff',),guard,'mixed')
        yield task('shared_unit',first,second,'0.50','0.50',sc,guard,'unit')
    yield task('valid_model',first,second,'0.50','0.50',sc,1)
    yield task('valid_cutoff',first,first,'0.50','0.70',['cutoff'],1)
def request(case,specs,cfg):
    meta=[dict(specs[case[k]]) for k in ['l','r']]
    if case['fault']=='unit':
        for d in meta:d['unit']=cfg['changed_unit']
    return dict(meta=meta,cutoffs=[case['c1'],case['c2']],allow=case['allow'])
def copy_inputs(base,left,right,spec):
    emit(base/'spec.json',spec)
    for idx,source in enumerate((left,right)):
        for f in ['scores.csv','labels.csv']:emit(base/str(idx)/f,(source/f).read_bytes())
def diff_fields(before,after,prefix=''):
    if isinstance(before,dict)and isinstance(after,dict):
        assert before.keys()==after.keys()
        return [name for k in sorted(before)for name in diff_fields(before[k],after[k],prefix+k+'.')]
    if isinstance(before,list)and isinstance(after,list)and len(before)==len(after):
        return [name for i,(a,b)in enumerate(zip(before,after,strict=True))for name in diff_fields(a,b,prefix+str(i)+'.')]
    return []if before==after else [prefix.rstrip('.')]
