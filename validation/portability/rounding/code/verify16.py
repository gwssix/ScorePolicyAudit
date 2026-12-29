"""Independent checks of the flat tables, missing cases and cross-measure consistency."""
import sys,csv,io,random,math,json,itertools
from pathlib import Path
from collections import defaultdict,Counter
from fractions import Fraction as F
if not __debug__:raise RuntimeError('Do not disable assertions')
def get(p):
    with p.open('r',encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def exact(r,a,b):
    assert r[a]==r[b]
def verify(t):
    def rows(k):return get(t/(k+'.csv'))
    def index(k,cols):
        a=rows(k);d={tuple(x[f]for f in cols.split()):x for x in a}
        assert len(a)==len(d)
        return d
    inputs=index('inputs','did family')
    assert len(inputs)==180 and sum(int(x['selected_probability'])for x in inputs.values())==4
    profiles=index('profiles','did family digits')
    alloc=index('allocations','did family digits pct rule')
    assert len(alloc)==25200 and len(profiles)==1260
    rules=['Closest','Highest','Highest-below','Random']
    events=defaultdict(lambda:Counter())
    accounted=0;never=0;decomp=0;ordered=defaultdict(Counter)
    allkeys=set()
    for (task,fam),origin in inputs.items():
        sid='existing'if task=='ABIDE'else 'external'
        ref=profiles[task,fam,'raw']
        n=int(origin['n'])
        for digit in ('raw','6','5','4','3','2','1'):
            v=profiles[task,fam,digit]
            assert (v['P'],v['n'])==(origin['P'],origin['n'])
            switches=int(v['switched'])
            assert int(v['to_negative'])==0 and switches==int(v['to_positive'])
            assert switches==int(ref['fn'])-int(v['fn'])+int(v['fp'])-int(ref['fp'])
            d=events[sid,digit,task]
            d.update(models=1,identical=int(v['values_edited']=='0'),same_decisions=int(not switches),switches=switches)
            ks=set()
            for pc in [1,5,10,20,25]:
                pct=str(pc);k=math.floor(F(pc*n,100)+F(1,2))
                for rule in rules:
                    a=alloc[task,fam,digit,pct,rule];r=alloc[task,fam,'raw',pct,rule]
                    assert a['k']==str(k)and a['unique_k']==str(int(k not in ks))
                    assert a['switched']==v['switched']and a['fn_count']==v['fn']and a['fp_count']==v['fp']
                    c=n if rule!='Highest-below'else n-int(v['P'])-int(v['fp'])+int(v['fn'])
                    assert int(a['candidates'])==c and ((c>=k)==(a['status']=='ok'))
                    assert int(a['raw_feasible'])==int(int(r['candidates'])>=k)
                    available=c>=k and int(r['candidates'])>=k
                    if c>=k:
                        m=int(a['m']);take=int(a['d'])
                        assert int(a['strict'])+take==k and 0<=take<=m
                        assert (0<take<m)==bool(int(a['split']))
                        for e in ('fn','fp'):
                            assert 0<=int(a[e+'_minimum'])<=F(a[e+'_mean'])<=int(a[e+'_maximum'])<=int(v[e])
                    else:
                        assert rule=='Highest-below'and all(not a[k]for k in ['mass','weight_changes','fn_mean','fp_mean'])
                    d.update(all_requests=1,shortages=int(c<k))
                    if available:
                        mass=F(a['mass']);change=int(a['weight_changes'])
                        assert 0<=mass<=min(k,n-k) and 2*mass<=change<=n and (mass==0)==(change==0)
                        assert change!=1
                        for e in ('fn','fp'):
                            dy=F(a[e+'_mean'])-F(r[e+'_mean'])
                            assert dy==F(a[e+'_delta'])==F(a[e+'_decision'])+F(a[e+'_weight'])
                            assert abs(F(a[e+'_weight']))<=mass
                            if not switches:assert F(a[e+'_decision'])==0
                            if rule=='Random':assert F(a[e+'_mean'])==F(n-k,n)*int(v[e])and not change
                            decomp+=1
                        if v['values_edited']=='0':assert not change
                    else:assert not a['mass']and not a['weight_changes']
                    if rule=='Random':d.update(controls=1)
                    elif switches:d.update(changed_decisions=1)
                    elif not available:d.update(unavailable_stable=1)
                    elif k in ks:d.update(duplicates=1)
                    else:
                        fn=F(a['fn_delta'])!=0;fp=F(a['fp_delta'])!=0
                        d.update(valid=1,changed=int(change>0),fn_nonzero=int(fn),fp_nonzero=int(fp),either_nonzero=int(fn or fp),neither=int(not(fn or fp)),
                            raw_partial=int(r['split']),new_partial=int(a['split']),became_partial=int(r['split']<a['split']),lost_partial=int(r['split']>a['split']))
                    accounted+=1
                ks.add(k)
    for z in rows('gaps'):
        q,f,u,p,l,r,h=(z[k]for k in 'did family digits pct left right error'.split())
        tag=q,f,u,p,l,r,h
        assert tag not in allkeys and rules.index(l)<rules.index(r)and h in ('fp','fn')
        allkeys.add(tag)
        for d,field in [('raw','raw_gap'),(u,'gap')]:
            b,a=[alloc[q,f,d,p,s][h+'_mean']for s in (r,l)]
            if b and a:assert F(z[field])==F(b)-F(a)
            else:assert not z[field]
        if not z['raw_gap']or not z['gap']:lab='unavailable'
        else:
            x=F(z['raw_gap']);y=F(z['gap'])
            if x==0:lab='tie_broken'if y else 'tied_both'
            elif not y:lab='became_tied'
            else:lab='same_sign'if (x<0)==(y<0)else 'reversed'
        assert z['order']==lab
        if z['unique_k']=='1'and u!='raw':
            ix='existing'if q=='ABIDE'else 'external',u,'switched'if int(z['switched'])else 'unchanged','including_random'if r=='Random'else 'ranked',h
            ordered[ix][lab]+=1
    assert len(allkeys)==75600
    for r in rows('ordering'):
        d=ordered.pop(tuple(r[k]for k in ('scope','digits','decisions','pair','error')))
        assert int(r['total'])==sum(d.values())and all(int(r[k])==v for k,v in d.items())
    assert not ordered
    for v in rows('task'):
        key=('existing'if v['did']=='ABIDE'else 'external',v['digits'],v['did'])
        d=events[key];assert all(int(v[k])==d[k]for k in v if k not in ('n','P','scope','digits','source','did','rate'))
    assert len(events)==len(rows('task'))==217
    for r in rows('precision'):
        units={i:v for (s,g,i),v in events.items()if s==r['scope']and g==r['digits']}
        ratios=[z['changed']/z['valid']for z in units.values()if z['valid']]
        for k in 'controls valid changed shortages raw_partial new_partial neither'.split():assert sum(t[k]for t in units.values())==int(r[k])
        assert len(ratios)==int(r['eligible_tasks']) and len(units)-len(ratios)==int(r['no_denominator'])
        if ratios:assert abs(sum(ratios)/len(ratios)-float(r['task_mean']))<1e-12
        else:assert r['task_mean']==r['pooled']==r['task_median']=='' and r['valid']=='0'
        if len(ratios)>=20:
            assert [int(i)for i in units]==sorted(map(int,units))
            rng=random.Random(9241301)
            boot=sorted(sum(rng.choice(ratios)for j in ratios)/len(ratios)for t in range(10000))
            assert abs((boot[249]*.025+boot[250]*.975)-float(r['lower']))<1e-12
            assert abs((boot[9749]*.975+boot[9750]*.025)-float(r['upper']))<1e-12
        else:assert r['lower']==r['upper']==''
    prob=rows('probabilities')
    assert len(prob)==576
    dist=Counter()
    for row in prob:
        key=tuple(row[k]for k in 'did family digits pct left right error coupling'.split())
        dist[key]+=1
        assert inputs[key[:2]]['selected_probability']=='1'and row['digits']in ['raw','1','4']and row['pct']in ('1','20')
        assert sum(F(row[k])for k in ['lt','eq','gt'])==1
        assert int(row['minimum'])<=F(row['mean'])<=int(row['maximum'])
        assert row['auto_status']==row['exact_status']=='ok'and row['auto_method']==row['exact_method']=='exact'
        assert 0<=float(row['exact_max_probability_error'])<=1e-12
    assert len(dist)==len(prob)
    return dict(allocations=accounted,decompositions=decomp,expected_contrasts=len(allkeys),preselected_signs=len(dist),bootstrap_intervals=6,valid=True)
if __name__=='__main__':
    ans=verify(Path(sys.argv[1]))
    with Path(sys.argv[2]).open('x',encoding='utf8')as f:json.dump(ans,f,indent=2)
    print(ans)
