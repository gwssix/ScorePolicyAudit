"""Aggregate conditional denominators, task weights and exact per-allocation changes."""
from pathlib import Path
import itertools,random,math,sys
from collections import defaultdict,Counter
from fractions import Fraction as Q
sys.path.insert(0,str(Path(__file__).resolve().parent))
from input16 import PLAN,tbl,putfile,enc
def quant(seq,p):
    t=sorted(seq)
    pos=Q(p)*(len(t)-1);i=int(pos)
    return float(t[i]+(pos-i)*(t[min(len(t)-1,i+1)]-t[i]))
def stats(x,prefix=''):
    vals=list(x)
    r={'mean':math.fsum(vals)/len(vals)if vals else None}
    for name,p in zip(('minimum','q1','median','q3','p95','maximum'),('0','.25','.5','.75','.95','1')):
        r[name]=quant(vals,p)if vals else None
    return {prefix+k:v for k,v in r.items()}

def bootstrap(rates):
    if len(rates)<20:return dict(draws=0,lower=None,upper=None)
    rng=random.Random(PLAN['seed']);n=len(rates)
    vals=[math.fsum(rates[rng.randrange(n)]for _ in range(n))/n for i in range(PLAN['reps'])]
    return dict(draws=len(vals),lower=quant(vals,'.025'),upper=quant(vals,'.975'))
def by(items,*keys):
    groups=defaultdict(list)
    for v in items:groups[tuple(v[k]for k in keys)].append(v)
    return groups
def tally(items):
    changed=[v for v in items if int(v['weight_changes'])>0]
    F=[v for v in items if v['fn_delta']!='0'];G=[v for v in items if v['fp_delta']!='0']
    either=sum(x['fn_delta']!='0'or x['fp_delta']!='0'for x in items)
    r=dict(valid=len(items),changed=len(changed),rate=len(changed)/len(items)if items else None,
        fn_nonzero=len(F),fp_nonzero=len(G),either_nonzero=either,neither=len(items)-either,
        raw_partial=sum(int(v['raw_split'])for v in items),new_partial=sum(int(v['split'])for v in items),
        became_partial=sum(v['raw_split']=='0'and v['split']=='1'for v in items),
        lost_partial=sum(v['raw_split']=='1'and v['split']=='0'for v in items))
    return r
def metrics(v):
    n=int(v['n']);k=int(v['k']);mass=Q(v['mass']);a=Q(v['fn_delta']);b=Q(v['fp_delta'])
    return dict(rows=int(v['weight_changes']),affected_fraction=Q(int(v['weight_changes']),n),mass=mass,
        mass_over_k=mass/k if k else None,raw_m=int(v['raw_m']),new_m=int(v['m']),
        abs_fn=abs(a),abs_fp=abs(b),fn_delta=a,fp_delta=b,
        abs_fn_1000=abs(a)*1000/n,abs_fp_1000=abs(b)*1000/n,fn_signed_1000=a*1000/n,fp_signed_1000=b*1000/n)
def effect_table(meta,data):
    obj=[metrics(q)for q in data]
    for field in (obj[0]if obj else ()):
        seq=[i[field]for i in obj if i[field]!=None]
        yield dict(**meta,metric=field,defined=len(seq),missing=len(obj)-len(seq),zero=seq.count(0),
            fraction_zero=seq.count(0)/len(seq)if seq else None,**stats(seq))
def reduce(folder,dest):
    result=defaultdict(list)
    combined=tbl(folder/'allocations.csv')
    prof=tbl(folder/'profiles.csv')
    ranks=tbl(folder/'gaps.csv')
    assert len(prof)==1260 and len(combined)==25200 and len(ranks)==75600
    gp=by(prof,'digits','did')
    for keys,rows in by(combined,'digits','did').items():
        digit,did=keys;g=gp[keys]
        m=g[0];marker='existing'if did=='ABIDE'else 'external'
        assert len(g)*20==len(rows)
        z=dict(scope=marker,did=did,source=m['source'],digits=digit,n=m['n'],P=m['P'])
        r=[v for v in rows if v['rule']!='Random']
        control=[v for v in rows if v['rule']=='Random']
        assert len(control)==5*len(g)and all(v['weight_changes']=='0'for v in control)
        stable=[v for v in r if v['switched']=='0']
        compatible=[v for v in stable if v['weight_changes']!='']
        ok=[v for v in compatible if v['unique_k']=='1']
        result['task'].append(dict(**z,models=len(g),identical=sum(v['values_edited']=='0'for v in g),
          same_decisions=sum(v['switched']=='0'for v in g),switches=sum(int(v['switched'])for v in g),
          all_requests=len(rows),shortages=sum(v['status']!='ok'for v in rows),controls=len(control),
          changed_decisions=len(r)-len(stable),unavailable_stable=len(stable)-len(compatible),
          duplicates=len(compatible)-len(ok),**tally(ok)))
    for (scope,digit),rr in by(result['task'],'scope','digits').items():
        if digit=='raw':continue
        tasks=rr if scope=='existing'else sorted(rr,key=lambda x:int(x['did']))
        ids={x['did']for x in tasks}
        rates=[x['rate']for x in tasks if x['valid']]
        sums={k:sum(x[k]for x in rr)for k in ('models','identical','same_decisions','switches','all_requests','shortages','controls',
           'changed_decisions','unavailable_stable','duplicates','valid','changed','fn_nonzero','fp_nonzero','either_nonzero','neither',
           'raw_partial','new_partial','became_partial','lost_partial')}
        assert sum(sums[k]for k in ('controls','changed_decisions','unavailable_stable','duplicates','valid'))==sums['all_requests']
        result['precision'].append(dict(scope=scope,digits=digit,eligible_tasks=len(rates),no_denominator=len(rr)-len(rates),
            tasks_with_change=sum(v>0 for v in rates),**sums,pooled=sums['changed']/sums['valid']if rates else None,
            **stats(rates,'task_'),**bootstrap(rates)))
        samples=[v for v in combined if v['digits']==digit and v['did']in ids]
        for state in ('unchanged','switched'):
            base=[v for v in samples if (v['switched']=='0')==(state=='unchanged')]
            if not base:continue
            z=dict(scope=scope,digits=digit,decisions=state)
            for criteria in [(),('source',),('pct',),('rule',),('source','rule')]:
                for filt,items in by(base,*criteria).items():
                    tag=dict(source='all',pct='all',rule='ranked')
                    tag.update(dict(zip(criteria,filt)))
                    raw=[v for v in items if v['rule']!='Random'or 'rule'in criteria]
                    both=[v for v in raw if v['weight_changes']!='']
                    valid=[v for v in both if v['unique_k']=='1']
                    within=[tally(q)['rate']for q in by(valid,'did').values()]
                    result['strata'].append(dict(**z,**tag,requested=len(raw),raw_only=sum(v['raw_feasible']=='1' and v['status']!='ok' for v in raw),
                        rounded_only=sum(v['raw_feasible']=='0'and v['status']=='ok'for v in raw),neither_feasible=sum(v['raw_feasible']=='0'and v['status']!='ok'for v in raw),
                        duplicate=len(both)-len(valid),tasks=len(within),task_mean=math.fsum(within)/len(within)if within else None,**tally(valid)))
                    if not criteria:
                        for name,sub in [('all',valid),('changed',[v for v in valid if v['weight_changes']!='0'])]:
                            result['effect'].extend(effect_table(dict(**z,allocations=name),sub))
        for g in ranks:
            if g['digits']!=digit or g['did']not in ids:continue
            g['pair_type']='including_random'if 'Random'in (g['left'],g['right'])else 'ranked'
            g['decisions']='unchanged'if g['switched']=='0'else 'switched'
        pool=[v for v in ranks if v['digits']==digit and v['did']in ids and v['unique_k']=='1']
        for (state,pair,err),v in by(pool,'decisions','pair_type','error').items():
            count=Counter(q['order']for q in v)
            result['ordering'].append(dict(scope=scope,digits=digit,decisions=state,pair=pair,error=err,total=len(v),
                   **{f:count[f]for f in ('unavailable','reversed','became_tied','tie_broken','tied_both','same_sign')}))
    for key,items in result.items():putfile(dest/(key+'.csv'),enc(items))
    print('Summary tables',[(k,len(r))for k,r in result.items()])
if __name__=='__main__':reduce(*map(Path,sys.argv[1:]))
