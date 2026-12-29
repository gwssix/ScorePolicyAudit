"""EXP13 equal-source estimands. Preserve each numerator, denominator and missing reason."""
from common import *
from bisect import bisect_right
from functools import lru_cache
def groups(records,cols):
    lookup=collections.defaultdict(list)
    for v in records:lookup[tuple(v[k]for k in cols)].append(v)
    return lookup
def construct(dest):
    c=dest/'tables'
    bydir=groups(read_csv(c/'directions.csv'),['did','cutoff'])
    byrow=groups(read_csv(c/'strata.csv'),['did','cutoff','stratum'])
    byt=groups(read_csv(c/'tolerance.csv'),['did','cutoff','stratum','rate'])
    bypair=groups(read_csv(c/'pairs.csv'),['did','cutoff','similarity_pp'])
    out=[];primary=[];index=collections.defaultdict(dict)
    for r in data():
        did=r['did'];n=int(r['test_n']);p=int(r['P']);m=int(r['models']);count=m*(m-1)
        headline=dict(did=did,dataset=r['dataset'],source=r['source'],models=m,test_n=n,P=p,negatives=n-p,
                      target=r['target'],event=r['event'],P_band='under_100'if p<100 else '100_or_more',K=p//100,directions=count)
        def add(metric,num,den,base,sub='overall',rate='',sim='',reason=''):
            assert sub in ('overall','FN','FP') and rate in ('',*RATES) and sim in ('',*SIM)
            assert type(num)==type(den)==int and 0<=num<=den and (den or reason)
            k=(cut,sub,metric,rate,sim);assert did not in index[k]
            q=Fraction(num,den) if den else None
            index[k][did]=q
            out.append(dict(did=did,cutoff=cut,stratum=sub,metric=metric,rate=rate,similarity_pp=sim,
                            eligible_pairs=base,numerator=num,denominator=den,value=display(q),missing_reason=''if den else reason))
        for cut in CUTS:
            directed=bydir[did,cut];assert len(directed)==count
            for st,den in [('FN',p),('FP',n-p)]:
                dataset=byrow[did,cut,st]
                assert len(dataset)==count and all(int(z['denominator'])==den for z in dataset)
                observed=sum(int(z['introduced'])for z in dataset)
                add('new_error_rate',observed,count*den,count,st)
                add('width_rate',sum(int(z['width'])for z in dataset),count*den,count,st)
                add('unique_count',sum(int(z['width'])==0 for z in dataset),count,count,sub=st)
                add('any_new_error',sum(int(z['introduced'])>0 for z in dataset),count,count,sub=st)
                for rate in RATES:
                    cases=byt[did,cut,st,rate];assert len(cases)==count
                    status=collections.Counter(z['marginal_status']for z in cases)
                    a,b,u=(status[q]for q in ['meets','exceeds','unresolved'])
                    h=sum(z['paired_status']=='exceeds'and z['marginal_status']=='unresolved'for z in cases)
                    assert a+b+u==count and h+b==sum(z['paired_status']=='exceeds' for z in cases)
                    for metric,events in [('marginal_meets',a),('marginal_exceeds',b),('unresolved',u),('observed_exceeds',b+h),
                                          ('unresolved_and_exceeds',h),('unresolved_and_meets',u-h)]:
                        add(metric,events,count,count,st,rate)
                    add('exceeds_if_unresolved',h,u,u,st,rate,reason='no_unresolved_directions')
                    if cut=='0.50' and rate=='0.01':
                        for key,value in [('meets',a),('exceeds',b),('unresolved',u),('unresolved_exceeds',h),
                           ('unresolved_meets',u-h),('unresolved_rate',display(Fraction(u,count))),
                           ('observed_new_rate',display(Fraction(observed,count*den))),('observed_exceeds',b+h)]:
                            headline[st+'_'+key]=value
            lower=[z for z in directed if int(z['error_after'])<int(z['error_before'])]
            num=sum(int(z['new_FN'])+int(z['new_FP'])>0 for z in lower)
            fn=sum(int(z['new_FN'])>0 for z in lower)
            add('error_decreases',len(lower),count,count)
            add('decrease_and_new',num,count,count)
            add('new_if_decrease',num,len(lower),len(lower),reason='no_strict_error_reductions')
            add('new_FN_if_decrease',fn,len(lower),len(lower),reason='no_strict_error_reductions')
            if cut=='0.50':headline.update(decreased=len(lower),decreased_with_new=num,decreased_with_new_FN=fn)
            for gap in SIM:
                pairs=bypair[did,cut,gap];assert len(pairs)*2==count
                near=[z for z in pairs if int(z['similar'])]
                mismatch=sum(int(z['changed'])for z in near)
                add('similar_fraction',len(near),len(pairs),len(pairs),sim=gap)
                add('disagreement_if_similar',mismatch,len(near)*n,len(near),sim=gap,reason='no_similar_pairs')
                add('any_change_if_similar',sum(int(z['changed'])>0 for z in near),len(near),len(near),sim=gap,reason='no_similar_pairs')
                if cut=='0.50'and gap=='1':
                    headline.update(pairs=len(pairs),similar_pairs=len(near),similar_with_change=sum(int(z['changed'])>0 for z in near),
                            similar_disagreement=display(Fraction(mismatch,len(near)*n))if near else 'NA')
        primary.append(headline)
    out_csv(c/'task_metrics.csv',out);out_csv(c/'primary_tasks.csv',primary)
    return index,byrow
def curve(byrow,index):
    curves=[]
    for cut,st in itertools.product(CUTS,CLASSES):
        delta=collections.defaultdict(lambda:[Fraction(0),Fraction(0),Fraction(0)])
        delta[Fraction(0)];delta[Fraction(1)]
        for d in data():
            q=byrow[d['did'],cut,st];step=Fraction(1,len(data())*len(q))
            for r in q:
                den=int(r['denominator'])
                for col,key in enumerate(('new_min','new_max','introduced')):
                    delta[Fraction(int(r[key]),den)][col]+=step
        levels=sorted(delta)
        release=meets=actual=Fraction(0)
        for i,entry in enumerate(levels):
            v=delta[entry];release+=v[0];meets+=v[1];actual+=v[2]
            unresolved=release-meets
            end=levels[i+1]if i+1<len(levels)else None
            assert 0<=meets<=actual<=release<=1
            for z in RATES:
                if entry<=Fraction(z) and (end is None or Fraction(z)<end):
                    for label,value in [('unresolved',unresolved),('marginal_meets',meets),('marginal_exceeds',1-release),
                                       ('observed_exceeds',1-actual),('unresolved_and_exceeds',release-actual),
                                       ('unresolved_and_meets',actual-meets)]:
                        vals=index[cut,st,label,z,''].values()
                        assert sum(vals)/len(vals)==value
            curves.append(dict(cutoff=cut,stratum=st,from_inclusive=str(entry),to_exclusive=str(end) if end is not None else 'endpoint_1',
                from_rate=display(entry),marginal_meets=display(meets),marginal_exceeds=display(1-release),
                unresolved=display(unresolved),observed_exceeds=display(1-actual),
                unresolved_and_exceeds=display(release-actual),unresolved_and_meets=display(actual-meets)))
        assert release==meets==actual==1
    return curves
def quantile(vals,frac):
    if not vals:return None
    ordered=sorted(vals)
    pos=Fraction(frac)*(len(ordered)-1);i=int(pos)
    if i+1==len(ordered):return ordered[i]
    return ordered[i]+(ordered[i+1]-ordered[i])*(pos-i)
def values_for_groups(idx):
    tasks=data();out=[]
    for key,lookup in idx.items():
        assert set(lookup)=={z['did']for z in tasks}
        cut,st,metric,rate,sim=key
        v=[lookup[q['did']]for q in tasks]
        out.append((key,'all',v,[True]*len(tasks)))
        if cut=='0.50' and st in CLASSES and (rate=='0.01' or metric in ('new_error_rate','width_rate')):
            bands={
                'P_lt_100':[int(q['P'])<100 for q in tasks],
                'P_ge_100':[int(q['P'])>=100 for q in tasks],
                'OpenML-CC18':[q['source']=='OpenML-CC18'for q in tasks],
                'TabRepo':[q['source']=='TabRepo'for q in tasks]}
            for name,mask in bands.items():
                out.append((key,name,[a if keep else None for a,keep in zip(v,mask)],mask))
    return out

def bootstrap(index,dest):
    import numpy as np
    spec=PLAN['sampling'];seed=spec['bootstrap_seed'];B=spec['bootstrap_B'];threshold=spec['ci_min_groups']
    N=len(data());assert N>=threshold==20 and B==10000 and seed==9241301
    rng=random.Random(seed)
    packed=bytes(rng.randrange(N)for _ in range(B*N))
    draws=np.frombuffer(packed,dtype='uint8').reshape(B,N)
    mult=np.stack([(draws==i).sum(axis=1)for i in range(N)],axis=1)
    assert (mult.sum(axis=1)==N).all()
    sets=values_for_groups(index)
    x=np.array([[float(q)if q is not None else 0.0 for q in v]for *_,v,unused in sets])
    use=np.array([[int(q is not None)for q in v]for *_,v,unused in sets],dtype='int64')
    # No row/column-wise randomization: one weight matrix for every task outcome.
    support=mult@use.T;total=np.einsum('ij,kj->ik',mult,x,optimize=False)
    vals=np.divide(total,support,out=np.full_like(total,np.nan),where=support>0)
    s=[];hits=0
    for col,((cut,stratum,metric,rate,sim),group,vec,mask) in enumerate(sets):
        elig=[p for p in vec if p is not None]
        size=len(elig);defined=vals[:,col][support[:,col]>0]
        if size:
            mean=sum(elig)/size
            med,q1,q3=map(lambda q:quantile(elig,q),('0.5','0.25','0.75'))
            small,big=min(elig),max(elig)
            limits=np.quantile(defined,[.025,.975],method='linear')
        else:
            mean=med=q1=q3=small=big=None;limits=(None,None)
        good=size>=threshold and len(defined)>0
        s.append(dict(cutoff=cut,stratum=stratum,metric=metric,rate=rate,similarity_pp=sim,group=group,
            group_size=sum(mask),available=size,unavailable=sum(mask)-size,mean=display(mean),median=display(med),
            q1=display(q1),q3=display(q3),minimum=display(small),maximum=display(big),
            resamples_defined=len(defined),resamples_undefined=B-len(defined),
            ci_low=display(limits[0]) if good else 'NA',ci_high=display(limits[1]) if good else 'NA',
            ci_note='percentile_95_equal_sources' if good else ('under_20_available_sources'if size else 'no_defined_source')))
        if (cut,stratum,metric,rate,group)==('0.50','FN','unresolved','0.01','all'):
            hits+=1
            primary=[dict(replicate=i+1,source_indices_0_based=' '.join(map(str,draws[i].tolist())),mean=display(v))
                     for i,v in enumerate(vals[:,col])]
            out_csv(dest/'tables/primary_bootstrap.csv',primary)
    assert hits==1
    out_csv(dest/'tables/summary.csv',s)
    return dict(seed=seed,replicates=B,unit='one deduplicated source task, all subresults move together',n=N,
        draw_sha256=sha(packed),index_order=[int(r['did']) for r in data()],statistics=len(s),
        intervals=sum(x['ci_low']!='NA' for x in s),python='3.11.9',numpy=np.__version__,interpolation='linear at (B-1)*q',
        subgroup_handling='Draw full cohort once, include eligible sampled units only. Skip CI for <20 eligible units.')
def ranks(xs):
    out={}
    for x in set(xs):
        out[x]=sum(v<x for v in xs)+Fraction(1+xs.count(x),2)
    return [out[x] for x in xs]
def spearman(a,b):
    n=len(a);r=ranks(a);s=ranks(b);mid=Fraction(n+1,2)
    cross=sum((x-mid)*(y-mid)for x,y in zip(r,s,strict=True))
    den=sum((x-mid)**2 for x in r)*sum((y-mid)**2 for y in s)
    return float(cross)/math.sqrt(den)if den else None
def association(idx):
    cohort=data()
    p=[int(x['P'])for x in cohort];n=[int(x['test_n'])for x in cohort]
    y=list(idx['0.50','FN','unresolved','0.01',''].values())
    return [dict(covariate=name,endpoint='FN_unresolved_at_0.50_and_1pct',tasks=len(n),spearman=display(spearman(v,y)),
            role='descriptive_only')for name,v in [('test_size',n),('P',p),('positive_fraction',[Fraction(a,b)for a,b in zip(p,n)]),
                ('absolute_class_imbalance',[Fraction(abs(b-2*a),b)for a,b in zip(p,n)])]]
def estimate(dest):
    lock();index,byrow=construct(dest);curves=curve(byrow,index)
    out_csv(dest/'tables/tolerance_curve.csv',curves)
    out_csv(dest/'tables/correlations.csv',association(index))
    s=bootstrap(index,dest)
    s.update(segments_including_endpoints=len(curves),estimands_before_subgrouping=len(index))
    out_json(dest/'checks/resampling.json',s)
    return s
if __name__=='__main__':print(estimate(Path(sys.argv[1])))
