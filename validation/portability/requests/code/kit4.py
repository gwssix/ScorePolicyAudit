"""Adapters for the four storage routes. Only synthetic records can enter these functions."""
import sys,json,io,csv,math,time,random,os,hashlib,tempfile,statistics
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
def read(p):return json.loads(p.read_bytes())
cfg=read(ROOT/'checks/protocol.json')
def init(earlier,origin):
    global ports,X,M,P,D,F,common,holdmods,sdk
    assert sys.version_info[:3]==(3,12,10) and __debug__
    def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    pins=read(ROOT/'checks/source_pins.json')
    assert all(h(earlier/'code'/k)==v for k,v in pins.items())
    assert all(h(origin/k)==v for k,v in read(ROOT/'checks/baseline.json')['source'].items())
    sys.path.insert(0,str(earlier/'code'))
    import ports,transport as X,files14 as F,r3_delivery as D,r3_extract as P,r3_receiver as M,r3_envelope as common
    ports.activate('B2',origin);ports.activate('B6',origin)
    import r2_pandas,r2_spa
    sdk=ports.spa
    from scorepolicyaudit._record import source_fingerprint
    assert source_fingerprint()=='93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081'
    assert sdk.__version__=='1.0.0' and ports.faults.pd.__version__=='3.0.3'
    M.ports=ports;M.restore=X.restore;M.direct=X.direct;M.evidence_mismatch=common.evidence_mismatch;M.EVENTS=F.EVENTS
    holdmods=dict(B2=r2_pandas,B6=r2_spa)
def save_exclusive(path,o):
    with path.open('x',encoding='utf8',newline='\n')as f:json.dump(o,f,allow_nan=False,sort_keys=True,separators=(',',':'))
def clock(fn,*args):
    t=time.perf_counter_ns();u=time.process_time_ns()
    result=fn(*args)
    cpu=time.process_time_ns()-u;wall=time.perf_counter_ns()-t
    return result,wall,cpu
def schedule(turn,back=False):
    p=cfg['arms'][:];random.Random(cfg['perm_seed']).shuffle(p)
    # Four-period Williams order; within each period all methods receive the same inputs.
    order=[p[(x+turn)%4]for x in (0,1,3,2)]
    return order[::-1]if back else order
def inputs(seq,j=1,unit='widget'):
    a=[(k,x,y)for k,x,b,y in seq];b=[(k,v,y)for k,x,v,y in seq]
    return X.new_inputs([a,b],[F.meta('base',unit=unit),F.meta('alt'+str(j),unit=unit)],[50,50],['model','scores'])
def persist(arm,src):
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp);X.restore(p,src)
        ports.store(arm[:2],p,*X.direct(p))
        doc=X.packet(p)
    assert 'stop.json'not in doc
    payload={k:v for k,v in doc.items()if not k.startswith(('0/','1/'))}
    raw={k:v for k,v in doc.items() if k.startswith(('0/','1/'))}
    sidecar={str(j):raw[f'{j}/scores.csv']for j in [0,1]}if arm=='B2+'else {}
    receipt=None
    if arm.endswith('+'):
        receipt=dict(pins=common.inventory(payload),unit='widget',sidecar={k:F.sha(X.decode(v)) for k,v in sidecar.items()})
    return dict(files=payload,extra=sidecar,pins=receipt),raw
def volume(doc):
    count=len(doc['files'])+len(doc['extra'])+int(bool(doc['pins']))
    space=X.size(doc['files'])+X.size(doc['extra'])+(len(F.dump(doc['pins']))if doc['pins']else 0)
    return count,space
def inspect(arm,doc,raw=None):
    assert (doc['pins']is not None)==arm.endswith('+')
    if doc['pins']is not None and doc['pins']['sidecar']!={k:F.sha(X.decode(v)) for k,v in doc['extra'].items()}:
        return ports.response('blocked','prior','sidecar_mismatch')
    return M.inspect_delivery(arm[:2],{**doc['files'],**(raw or {})},doc['pins'])
def usable(answer):
    return answer['status']=='accepted'and answer['replay']not in ('failed','partial')
def baseline_reply(arm,doc):
    r=inspect(arm,doc)
    if not usable(r):return None
    assert r['replay']=='not_checked'
    return r['events'],r['totals']
def add(arm,src):
    doc,raw=persist(arm,src)
    r=inspect(arm,doc,raw)
    assert usable(r)and r['replay']=='passed'
    return (r['events'],r['totals']),doc
def rejoin(arm,a,b):
    if not all(usable(inspect(arm,q)) for q in (a,b)):return None
    if arm.startswith('B2'):
        d,y=P.snapshots({'one':a['files'],'two':b['files']},'base')
        return P.combine(d,y,'one','two',ports.evidence)
    with tempfile.TemporaryDirectory()as td:
        dirs=[]
        for idx,q in enumerate([a,b]):
            d=Path(td)/str(idx)
            X.restore(d,q['files'])
            dirs.append(next((d/'saved1').glob('*/record.json')).parent)
        u=sdk.compare(*dirs,allow_changes=('model','scores'))
        return [sorted(u[s]) for s in F.EVENTS]
def score_input(arm,doc,source=None):
    if arm=='B2'and not source:return None
    if not usable(inspect(arm,doc)):return None
    files=doc['files']
    if arm.startswith('B2'):
        data=json.loads(X.decode(files['pair.json']))
        contents=X.decode(source['1/scores.csv']if arm=='B2'else doc['extra']['1'])
        assert F.sha(contents)==data['baseline'][1][0]
        labels=F.table(['observation_id','y_true'],((k,int(y))for k,a,b,y in data['decisions']))
    else:
        seq=F.parse(X.decode(files[D.artifact(files,1,'rows.csv')]))
        contents=F.table(['observation_id','score'],((q['observation_id'],q['score'])for q in seq))
        labels=F.table(['observation_id','y_true'],((q['observation_id'],q['y_true'])for q in seq))
    return contents,labels,json.loads(X.decode(files['spec.json']))['meta'][1]
def query(arm,doc,source,name,arg):
    inputs=score_input(arm,doc,source)
    if inputs is None:return None
    scores,labels,meta=inputs
    with tempfile.TemporaryDirectory()as tmp:
        d=Path(tmp);F.write(d/'scores.csv',scores);F.write(d/'labels.csv',labels)
        if name=='cut':
            c=f'{arg/100:.2f}'
            if arm.startswith('B2'):
                rows=ports.faults.side(d,c,True)
                return sorted(rows.loc[rows.decision,'observation_id'].tolist())
            sdk.register(d,meta)
            sc=sdk.load_scores(d)
            row=sdk.apply(sc,sdk.freeze(cutoff=c,reason='R4 fixed change'))
            return sorted(k for k,v in zip(sc.ids,row.decisions,strict=True)if v)
        return holdmods[arm[:2]].residual(d,meta,'0.50',name.title(),arg)
def archive_backup(doc):
    return F.dump(doc)
def recover(arm,kind,payload):
    if kind=='neither':return None,None
    if kind=='backup':
        doc=json.loads(payload)
        return inspect(arm,doc),doc
    if kind=='rebuild':
        doc,raw=persist(arm,json.loads(payload))
        return inspect(arm,doc,raw),doc
    raise ValueError(kind)