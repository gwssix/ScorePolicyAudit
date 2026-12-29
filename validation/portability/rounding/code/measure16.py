"""Replay a single task, either from the pinned wheel or an identical installed package.
All rows use local transient ordinal tokens after matching keys. No raw outputs.
"""
import sys,itertools,math
from pathlib import Path
from types import MappingProxyType
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as Q
sys.path.insert(0,str(Path(__file__).resolve().parent))
import oracle16 as ref
from input16 import columns, PLAN, frozen, digest, enc, putfile, tbl
RULES=('Closest','Highest','Highest-below','Random')
assert set(RULES)==set(PLAN['rules'])
PAIR=list(itertools.combinations(RULES,2))
ERR=('fn','fp')
def api(wheel):
    if 'scorepolicyaudit'in sys.modules:raise RuntimeError('Need a fresh interpreter')
    frozen(wheel,PLAN['wheel'])
    sys.path.insert(0,str(wheel.resolve()))
    import scorepolicyaudit as spa
    from scorepolicyaudit.core import Scores,Labels
    from scorepolicyaudit.validation import _table,check_manifest,encode
    assert Path(spa.__file__).parents[1]==wheel.resolve() and spa.__version__==PLAN['version']
    return spa,Scores,Labels,_table,check_manifest,encode

def prepare(lib,desc,y):
    spa,Scores,Labels,table,check,encode=lib
    ids=tuple('o'+str(i).zfill(8)for i in range(len(y)))
    lcsv=('observation_id,y_true\n'+''.join(k+','+str(v)+'\n' for k,v in zip(ids,y,strict=True))).encode()
    labels=Labels(MappingProxyType(table(lcsv,'y_true')),digest(lcsv))
    assert table(lcsv,'y_true')==dict(zip(ids,y,strict=True))
    def score(text,d):
        scsv=('observation_id,score\n'+''.join(k+','+v+'\n'for k,v in zip(ids,text,strict=True))).encode()
        meta=dict(task=desc['task'],cohort='task-'+desc['did']+'-'+desc['version'],unit=desc['unit'],
             positive_definition='event-'+desc['event'],window='as-published',model=desc['model'],
             split='external',checkpoint='as-archived',fold=desc['fold'],seed='as-archived',
             precision='decimal',scale='probability',transform=desc['origin']+'-independent-half-even-'+str(d),
             schema_version='1',scores_sha256=digest(scsv),labels_sha256=digest(lcsv))
        check(meta)
        keys,values,groups=table(scsv,'score',meta)
        assert ids==keys and values==tuple(map(Decimal,text))
        return Scores(keys,values,groups,MappingProxyType(meta),digest(encode(meta)))
    return labels,score

def quantize(text,d):
    if d=='raw':return text
    with localcontext()as c:
        c.prec=4096;u=Decimal(1).scaleb(-d)
        return tuple(format(Decimal(v).quantize(u,rounding=ROUND_HALF_EVEN),'f')for v in text)
def inspect(a,run,dec,err,diag):
    row=run.rows;act=row.allocation;metrics=run.metrics
    assert row.decisions==dec and (act.k,act.candidates,act.strict,act.m,act.d)==(a.k,a.candidates,a.strict,a.m,a.d)
    assert (act.weights is not None)==a.ok
    diag['decision_tests']+=len(dec)
    if a.ok:
        w=act.weights
        gap=max(abs(u/a.den-v)for u,v in zip(a.num,w,strict=True))
        assert gap<=1e-12 and abs(math.fsum(w)-a.k)<=1e-10 and all(0<=v<=1 for v in w)
        diag['weight_tests']+=len(w)
        diag['weight_error']=max(diag['weight_error'],gap)
    values={}
    for key in ERR:
        assert metrics[key].value==len(err[key])
        result=metrics['remaining_'+key]
        values[key+'_count']=len(err[key])
        lo,avg,hi,_=ref.remaining(a,err[key])if a.ok else (None,None,None,None)
        assert metrics[key+'_min'].value==lo and metrics[key+'_max'].value==hi
        if not a.ok:
            assert result.value is None and result.status=='insufficient_candidates'
        else:
            gap=abs(result.value-float(avg));assert gap<=1e-10
            diag['expected_tests']+=1
            diag['expected_error']=max(diag['expected_error'],gap)
        for suf,v in zip(('minimum','mean','maximum'),(lo,avg,hi)):values[key+'_'+suf]=v
    return values

def probability(lib,ls,rs,la,ra,err,key,mode):
    spa=lib[0]
    ok=la.ok and ra.ok
    truth=ref.signprob(la,ra,err,mode)if ok else dict.fromkeys(('minimum','mean','maximum','lt','eq','gt','reversal'))
    out=dict(truth)
    for method in ('auto','exact'):
        x=spa.contrast_bounds(ls,rs,metric='remaining_'+key,coupling=mode,probability_method=method)
        v=dict(status=x['status'],method=x['used_method'],reason=x['reason'],max_count_error=None,max_probability_error=None)
        if not ok:assert x['status']=='insufficient_candidates'and x['probability']is None
        else:
            b=x['bounds'];assert b['min']==truth['minimum'] and b['max']==truth['maximum']
            delta=abs(Q(b['mean'])-truth['mean'])
            assert delta<=Q(1,10**10)
            v['max_count_error']=float(delta)
            if x['status']=='ok':
                assert method=='auto'or x['used_method']=='exact'
                dist=x['probability']
                gap=Q()
                for name in ('lt','eq','gt','reversal'):
                    if truth[name]is None:assert dist[name]is None
                    else:gap=max(gap,abs(Q(dist[name])-truth[name]))
                assert gap<=Q(1,10**12)
                assert abs(sum(Q(dist[k])for k in ('lt','eq','gt'))-1)<=Q(1,10**12)
                v['max_probability_error']=float(gap)
            else:assert x['status']=='probability_limit'and x['probability']is None
        out.update({method+'_'+k:z for k,z in v.items()})
    return out

def model(lib,desc,y,text,mode,tables,diag):
    spa=lib[0];n=len(y)
    labels,make=prepare(lib,desc,y)
    base,integers=ref.scale(text)
    policy=spa.freeze(cutoff=PLAN['threshold'],reason='EXP16 fixed decision rule')
    id0=dict(did=desc['did'],source=desc['source'],family=desc['family'])
    initial={};prior_gaps={}
    for d in (PLAN['prob_digits']if mode=='prob'else PLAN['digits']):
        data=quantize(text,d);rounded=ref.rounding(integers,base,d)
        scores=make(data,d)
        assert all(u*base==v for u,v in zip((Q(t)for t in data),rounded,strict=True))
        dec,err=ref.errors(rounded,base,y)
        if d=='raw':dec0=dec;err0=err
        on=sum(b>a for a,b in zip(dec0,dec));off=sum(b<a for a,b in zip(dec0,dec))
        switched=on+off
        common=dict(**id0,digits=d,n=n,switched=switched)
        if mode=='full':
            tables['profiles'].append(dict(**common,P=sum(y),to_positive=on,to_negative=off,different_values=len(set(rounded)),
                values_edited=sum(a!=b for a,b in zip(integers,rounded)),fn=len(err['fn']),fp=len(err['fp'])))
        order={r:ref.priorities(rounded,base,r)for r in RULES}
        ks=set()
        for rate in (PLAN['prob_rates']if mode=='prob'else PLAN['rates']):
            pct=int(Decimal(rate)*100)
            tested={};alloc={};result={}
            for r in RULES:
                a=ref.allot(order[r],n,pct,r=='Random')
                if d=='raw':initial[pct,r]=a
                raw=initial[pct,r]
                assert raw.k==a.k
                alloc[r]=a
                rows=spa.apply(scores,policy,withholding=(r,rate))
                tested[r]=spa.evaluate(rows,labels)
                result[r]=inspect(a,tested[r],dec,err,diag)
                if mode=='prob':continue
                if raw.ok and a.ok:
                    diff=ref.effect(raw,a,err0,err)
                    if r=='Random':assert diff['weight_changes']==0
                    if not switched:assert all(not diff[q+'_decision']for q in ERR)
                else:diff=dict.fromkeys(('weight_changes','mass','fn_delta','fn_decision','fn_weight','fp_delta','fp_decision','fp_weight'))
                state='ok' if a.ok else 'insufficient_candidates'
                tables['allocations'].append(dict(**common,pct=pct,k=a.k,unique_k=int(a.k not in ks),rule=r,status=state,
                    candidates=a.candidates,strict=a.strict,m=a.m,d=a.d,split=int(bool(a.group)),raw_feasible=int(raw.ok),
                    raw_m=raw.m,raw_split=int(bool(raw.group)),**result[r],**diff))
            for l,r in PAIR:
                for key in ERR:
                    vals=dict(**common,pct=pct,k=a.k,unique_k=int(a.k not in ks),left=l,right=r,error=key)
                    if mode=='prob':
                        for coupling in ('shared_rank','independent'):
                            outcome=probability(lib,tested[l],tested[r],alloc[l],alloc[r],err[key],key,coupling)
                            tables['probabilities'].append(dict(**vals,coupling=coupling,**outcome))
                    else:
                        delta=(result[r][key+'_mean']-result[l][key+'_mean'])if alloc[l].ok and alloc[r].ok else None
                        tag=pct,l,r,key
                        if d=='raw':prior_gaps[tag]=delta
                        previous=prior_gaps[tag]
                        tables['gaps'].append(dict(**vals,raw_gap=previous,gap=delta,order=ref.direction(previous,delta)))
            ks.add(a.k)
def main(z,deposit,wheel,dest,task,mode):
    assert mode in ('full','prob')
    lib=api(wheel)
    tables={key:[]for key in (['profiles','allocations','gaps']if mode=='full'else ['probabilities'])}
    diag=dict(did=task,mode=mode,columns=0,decision_tests=0,weight_tests=0,expected_tests=0,weight_error=0.,expected_error=0.)
    for desc,y,t in columns(z,deposit,task):
        if mode=='prob' and not (desc['first']and task in PLAN['prob_groups']):continue
        model(lib,desc,y,t,mode,tables,diag);diag['columns']+=1
    n=diag['columns']
    if mode=='full':assert len(tables['allocations'])==n*140 and len(tables['gaps'])==n*420
    else:assert n==1 and len(tables['probabilities'])==144
    for k,v in tables.items():putfile(dest/(k+'.csv'),enc(v))
    putfile(dest/'audit.json',diag)
    print(mode,task,n,diag['expected_error'])
if __name__=='__main__':main(*map(Path,sys.argv[1:5]),*sys.argv[5:])