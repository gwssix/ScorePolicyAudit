"""Rebuild ordered score columns only from supplied data. Does not fetch or export row-level material."""
import io,csv,json,hashlib,sys,zipfile,math,struct,importlib.util
from pathlib import Path
from decimal import Decimal
from fractions import Fraction
if not __debug__:raise RuntimeError('Use unoptimized Python')
HERE=Path(__file__).resolve().parent
ABIDE=('SVM','GNN','RF','LR','PHENO','SP','GSP')
COLUMNS=('svm','gnn','rf','lr','pheno','fusion_svm+pheno','fusion_gnn+svm+pheno')
def digest(b):return hashlib.sha256(b).hexdigest()
def rd(p):return json.loads(p.read_bytes())
def fields(b):return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
def tbl(p):return fields(p.read_bytes())
def enc(items):
    items=list(items)
    b=io.StringIO();w=csv.DictWriter(b,fieldnames=list(items[0]),lineterminator='\n')
    w.writeheader();w.writerows(items);return b.getvalue().encode()
def putfile(p,x):
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open('xb')as f:f.write(x if isinstance(x,bytes)else (json.dumps(x,ensure_ascii=False,allow_nan=False,indent=2)+'\n').encode())
def frozen(p,expected):
    data=p.read_bytes()
    if digest(data)!=expected:raise ValueError('input digest mismatch')
    return data
def readexp13(path):
    frozen(path,'76125acf7b587e5dac0da311788b8686c7229d760430025ad959813c5cd8c251')
    spec=importlib.util.spec_from_file_location('recover13',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module
def order(z):
    tab=z/'output/tables'
    for key in ('sources','models'):frozen(tab/(key+'.csv'),PLAN[key])
    src=tbl(tab/'sources.csv');models=tbl(tab/'models.csv')
    assert len(src)==len({x['unit']for x in src})==30 and len(models)==173
    assert list(map(int,(v['did']for v in src)))==sorted(int(v['did'])for v in src)
    return src,models
def columns(z,deposit,which):
    if which=='ABIDE':
        with zipfile.ZipFile(io.BytesIO(frozen(deposit,PLAN['deposit'])))as handle:
            b=handle.read('predictions/oof_strict.csv')
        assert digest(b)=='53222a6baecd99d9e4f9fb0500100d88a9e27ad98ddb1068e06fe3d7100e5113'
        x=fields(b);y=tuple(int(u['label'])for u in x)
        assert len(x)==len(set(u['subject_id']for u in x))==871 and sum(y)==403 and set(y)=={0,1}
        assert len({u['site'] for u in x})==17
        for i,(family,source)in enumerate(zip(ABIDE,COLUMNS)):
            yield dict(did=which,source='ABIDE-I',family=family,origin='decimal export',unit='participant',task='strict-OOF',event='1',
                       model=family,fold='pooled-17-LOSO',version='public-archive',first=i==0),y,tuple(r[source]for r in x)
        return
    sources,models=order(z)
    src,=[v for v in sources if v['did']==which]
    chosen=[m for m in models if m['did']==which]
    rec=readexp13(z/'output/code/recover.py')
    store=z/'local'
    # Re-check official split and labels, source payloads and model order, rather than inferring from equal lengths.
    panel=rec.recover_one(src,chosen,rec.make_reader(store,False))
    assert panel==frozen(store/'panels'/(which+'.csv'),src['panel_sha256'])
    records=fields(panel);y=tuple(int(b['y'])for b in records)
    keys=[int(b['row_id'])for b in records]
    assert len(y)==len(set(keys))==int(src['test_n']) and sum(y)==int(src['P'])and sorted(keys)==keys and set(y)=={0,1}
    assert list(records[0])[2:]==[v['family']for v in chosen]
    for i,m in enumerate(chosen):
        family=m['family'];vals=[float.fromhex(r[family])for r in records]
        assert rec.seq(x.hex()for x in vals)==m['vector_sha256'] and m['model_key_sha256']==src['test_keys_sha256']
        if src['source']=='OpenML-CC18':
            arff=frozen(store/'files/runs'/(m['public_id']+'.arff'),m['payload_sha256'])
            cols,lines=rec.table(arff);field=int(m['index0'])
            assert cols[field]==m['column']=='confidence.'+src['event']
            col=list(map(str.lower,cols));a,b,c=map(col.index,['repeat','fold','row_id'])
            raw={}
            for t in lines:
                if rec.integer(t[a])or rec.integer(t[b]):continue
                ix=rec.integer(t[c]);assert ix not in raw
                raw[ix]=t[field].strip()
            assert sorted(raw)==keys
            text=tuple(raw[key]for key in keys)
            assert all(float(Decimal(a)).hex()==v.hex() for a,v in zip(text,vals,strict=True))
            origin='original ARFF decimal'
        else:
            assert m['transform']=='none'and src['source']=='TabRepo'
            text=tuple(repr(v)for v in vals)
            assert all(struct.unpack('<f',struct.pack('<f',float(s)))[0].hex()==v.hex() for s,v in zip(text,vals,strict=True))
            origin='binary32 widened exactly, shortest binary64 repr'
        yield dict(did=which,source=src['source'],family=family,origin=origin,unit='original-test-row',task=m['task'],event=src['event'],
                   model=m['public_id'],fold='repeat0-test0',version=src['dataset_version'],first=i==0),y,text
def index(z,deposit):
    full=[];src,mods=order(z)
    for item in [v['did']for v in src]+['ABIDE']:
        for desc,y,text in columns(z,deposit,item):
            assert len(y)==len(text)and all(Decimal(v).is_finite()and 0<=Decimal(v)<=1 for v in text)
            full.append(dict(did=item,source=desc['source'],family=desc['family'],origin=desc['origin'],n=len(y),P=sum(y),
                selected_probability=int(desc['first'] and item in PLAN['prob_groups'])))
    assert len(full)==180 and sum(x['selected_probability'] for x in full)==4
    return full
PLAN=rd(HERE/'settings16.json')
if __name__=='__main__':
    z,dep,dest=map(Path,sys.argv[1:])
    it=index(z,dep);putfile(dest,enc(it));print(len(it),'columns checked. No raw rows saved.')
