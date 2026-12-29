"""Standalone verification. No product, bounds, primary analysis or NumPy imports.
Construct a 2 x 2 x 2 transition table from the binary64 input itself and
enumerate feasible overlaps. Check the complete sample and resampling summaries."""
from pathlib import Path
from fractions import Fraction as Q
import collections,math,json,csv,hashlib,random,itertools,sys,statistics,operator,os
from functools import lru_cache
CDS=('0.30','0.50','0.70')
BP={'0':0,'0.005':50,'0.01':100,'0.02':200,'0.05':500,'0.1':1000}
GAPS={'0.5':50,'1':100,'2':200}
BASE=Path(__file__).resolve().parents[1]
def read(p):
    with p.open(encoding='utf8',newline='')as f:return list(csv.DictReader(f))
def hash_(b):return hashlib.sha256(b).hexdigest()
def keyed(f,*keys):
    a=read(f);pairs={tuple(x[k]for k in keys):x for x in a}
    assert len(a)==len(pairs)
    return pairs
def exact(row,**mapping):
    for k,v in mapping.items():
        assert str(v)==row[k],('count or category',k)
def near(want,obs,scale=1):
    if want is None:
        assert obs=='NA'
    else:
        difference=abs(float(want)-float(obs))/scale
        assert math.isfinite(difference)and difference<=1e-12,'fraction mismatch'
        near.error=max(near.error,difference)
    near.tests+=1
near.error=0.;near.tests=0
@lru_cache(None)
def overlaps(n,a,b):
    possible=[]
    for shared in range(min(a,b)+1):
        new=b-shared;resolved=a-shared;clean=n-shared-new-resolved
        if clean<0:continue
        possible.append((new,resolved,shared,clean,new+resolved))
    assert possible
    return tuple(possible)
def binary(s,cut):
    a,b=float.fromhex(s).as_integer_ratio()
    c,d=cut
    assert 0<=a<=b
    return int(a*d>=c*b)
def group(items,keys):
    out=collections.defaultdict(list)
    for r in items:out[tuple(r[k]for k in keys)].append(r)
    return out
def independent_counts(panels,dst):
    tables=dst/'tables'
    experiments=read(BASE/'tables/sources.csv')
    streams=read(BASE/'tables/models.csv')
    fields=('did','cutoff','left','right')
    dec=keyed(tables/'decisions.csv','did','cutoff','family')
    dirs=keyed(tables/'directions.csv',*fields)
    ss=keyed(tables/'strata.csv',*fields,'stratum')
    tol=keyed(tables/'tolerance.csv',*fields,'stratum','rate')
    sim=keyed(tables/'pairs.csv',*fields,'similarity_pp')
    metrics=keyed(tables/'task_metrics.csv','did','cutoff','stratum','metric','rate','similarity_pp')
    pts=keyed(tables/'primary_tasks.csv','did')
    allvals=collections.defaultdict(dict);segments=collections.defaultdict(list)
    num_decisions=0;num_states=0;num_checks=0;head_count=0
    for source in experiments:
        did=source['did'];n=int(source['test_n']);p=int(source['P'])
        file=panels/(did+'.csv');assert hash_(file.read_bytes())==source['panel_sha256']
        x=read(file)
        names=[s['family']for s in streams if s['did']==did]
        m=len(names);m2=m*(m-1)
        pos=[int(r['y'])for r in x];assert len(x)==n and sum(pos)==p
        headline=pts.pop((did,))
        exact(headline,models=m,dataset=source['dataset'],source=source['source'],test_n=n,P=p,negatives=n-p,
              target=source['target'],event=source['event'],P_band='under_100' if p<100 else '100_or_more',
              K=p//100,directions=m2,pairs=m2//2)
        for c in CDS:
            thresh=float(c).as_integer_ratio()
            predictors={name:[binary(row[name],thresh)for row in x]for name in names}
            bytype=collections.defaultdict(list);reduced=[];similar=collections.defaultdict(list)
            for name in names:
                pred=predictors[name];num_decisions+=n
                a=collections.Counter(zip(pos,pred,strict=True))
                ties=sum(float.fromhex(r[name]).as_integer_ratio()==thresh for r in x)
                exact(dec.pop((did,c,name)),n=n,P=p,FN=a[1,0],FP=a[0,1],TP=a[1,1],TN=a[0,0],
                      errors=a[1,0]+a[0,1],equals_cutoff=ties,withheld=0)
            for f,g in itertools.combinations(names,2):
                cells=collections.Counter(zip(pos,predictors[f],predictors[g],strict=True))
                # For positives correct means a positive prediction. For negatives it means negative.
                for i,(left,right)in enumerate(((f,g),(g,f))):
                    key=did,c,left,right
                    group4={}
                    for st,truth,k in [('FN',1,p),('FP',0,n-p)]:
                        new=cells[truth,truth^i,1-(truth^i)]
                        resolved=cells[truth,1-(truth^i),truth^i]
                        same=cells[truth,1-truth,1-truth]
                        clean=cells[truth,truth,truth]
                        group4[st]=(new,resolved,same,clean)
                        assert sum(group4[st])==k
                        form=ss.pop(key+(st,));a=resolved+same;b=new+same
                        exact(form,denominator=k,old_errors=a,new_model_errors=b,introduced=new,resolved=resolved,
                              shared_error=same,correct_both=clean,disagreement=new+resolved,net=new-resolved)
                        cases=overlaps(k,a,b);num_states+=len(cases)
                        assert (new,resolved,same,clean,new+resolved) in cases
                        for var,column in zip(['new','resolved','shared_error','correct_both','disagree'],zip(*cases),strict=True):
                            assert int(form[var+'_min'])==min(column) and int(form[var+'_max'])==max(column)
                        lo=cases[-1][0];hi=cases[0][0]
                        assert len(cases)==hi-lo+1
                        exact(form,width=len(cases)-1,possible_new_counts=len(cases),
                              unresolved_starts_at=Q(lo,k) if lo!=hi else 'none',
                              unresolved_ends_before=Q(hi,k) if lo!=hi else 'none',actual_meets_from=Q(new,k))
                        near(Q(100*new,k),form['actual_pct'],100);near(Q(100*(hi-lo),k),form['width_pct'],100)
                        bytype[st].append((lo,hi,new))
                        segments[c,st].append((k,lo,hi,new,m2))
                        for rate,bp in BP.items():
                            ok=sum(case[0]*10000<=k*bp for case in cases)
                            marginal='unresolved' if 0<ok<len(cases)else 'meets' if ok else 'exceeds'
                            truthstate='meets' if new*10000<=k*bp else 'exceeds'
                            exact(tol.pop(key+(st,rate)),denominator=k,allow_count=bp*k//10000,lower=lo,upper=hi,
                                  observed=new,marginal_status=marginal,paired_status=truthstate)
                            num_checks+=1
                    (an,bn,cn,_),(ap,bp0,cp,_)=group4['FN'],group4['FP']
                    a=bn+cn+bp0+cp;b=an+cn+ap+cp;delta=an+bn+ap+bp0
                    exact(dirs.pop(key),n=n,P=p,error_before=a,error_after=b,changed=delta,
                            new_FN=an,resolved_FN=bn,new_FP=ap,resolved_FP=bp0)
                    if b<a:reduced.append((an+ap>0,an>0))
                    if not i:
                        for gap,limit in GAPS.items():
                            cand=sim.pop(key+(gap,));qualifies=(abs(b-a)*10000<=limit*n)
                            exact(cand,n=n,old_errors=a,new_model_errors=b,abs_error_gap=abs(b-a),similar=int(qualifies),
                                  changed=delta,any_change=int(delta>0))
                            near(Q(100*abs(b-a),n),cand['abs_gap_pp'],100)
                            near(Q(100*delta,n),cand['disagree_pct'],100)
                            if qualifies:similar[gap].append(delta)

            def check(which,count,den,eligible,st='overall',eps='',gap='',empty=''):
                key=(c,st,which,eps,gap)
                record=metrics.pop((did,)+key)
                exact(record,numerator=count,denominator=den,eligible_pairs=eligible,missing_reason='' if den else empty)
                val=Q(count,den)if den else None
                near(val,record['value']);allvals[key][did]=val
            for st,den in [('FN',p),('FP',n-p)]:
                items=bytype[st]
                assert len(items)==m2
                aa=sum(v for _,_,v in items)
                check('new_error_rate',aa,m2*den,m2,st)
                check('width_rate',sum(hi-lo for lo,hi,_ in items),m2*den,m2,st)
                check('unique_count',sum(lo==hi for lo,hi,_ in items),m2,m2,st)
                check('any_new_error',sum(v>0 for _,_,v in items),m2,m2,st)
                for rate,limit in BP.items():
                    passes=sum(hi*10000<=den*limit for _,hi,_ in items)
                    exceeds=sum(lo*10000>den*limit for lo,_,_ in items)
                    actual=sum(v*10000>den*limit for _,_,v in items)
                    hidden=actual-exceeds;unresolved=m2-passes-exceeds
                    possible=unresolved-hidden
                    for nm,val in [('marginal_meets',passes),('marginal_exceeds',exceeds),('observed_exceeds',actual),
                                   ('unresolved',unresolved),('unresolved_and_exceeds',hidden),('unresolved_and_meets',possible)]:
                        check(nm,val,m2,m2,st,rate)
                    check('exceeds_if_unresolved',hidden,unresolved,unresolved,st,rate,empty='no_unresolved_directions')
                    if c=='0.50'and limit==100:
                        for lbl,v in [('meets',passes),('exceeds',exceeds),('unresolved',unresolved),
                                      ('unresolved_exceeds',hidden),('unresolved_meets',possible),('observed_exceeds',actual)]:
                            assert int(headline[st+'_'+lbl])==v
                        near(Q(aa,m2*den),headline[st+'_observed_new_rate'])
                        near(Q(unresolved,m2),headline[st+'_unresolved_rate'])
            nr=len(reduced);mnew=sum(z for z,_ in reduced);mfn=sum(z for _,z in reduced)
            check('error_decreases',nr,m2,m2)
            check('decrease_and_new',mnew,m2,m2)
            check('new_if_decrease',mnew,nr,nr,empty='no_strict_error_reductions')
            check('new_FN_if_decrease',mfn,nr,nr,empty='no_strict_error_reductions')
            if c=='0.50':exact(headline,decreased=nr,decreased_with_new=mnew,decreased_with_new_FN=mfn)
            for gap in GAPS:
                s=similar[gap];a=len(s);h=sum(v>0 for v in s)
                check('similar_fraction',a,m2//2,m2//2,gap=gap)
                check('disagreement_if_similar',sum(s),a*n,a,gap=gap,empty='no_similar_pairs')
                check('any_change_if_similar',h,a,a,gap=gap,empty='no_similar_pairs')
                if c=='0.50'and gap=='1':
                    exact(headline,similar_pairs=a,similar_with_change=h)
                    near(Q(sum(s),a*n)if a else None,headline['similar_disagreement'])
        head_count+=1
    assert all(not r for r in (dec,dirs,ss,tol,sim,metrics,pts))
    return (dict(tasks=head_count,decisions=num_decisions,enumerated_feasible_overlaps=num_states,classified=num_checks,
                 task_metrics=sum(map(len,allvals.values()))),allvals,segments,experiments)
def verify_curves(segments,rows):
    from bisect import bisect_right
    k=0
    for idx,raw in segments.items():
        # Multiplicity 60 / m(m-1), exact common denominator within this fixed sample.
        M=math.lcm(*(it[4] for it in raw))
        terms=[sorted([Q(x[j],x[0]) for x in raw for _ in range(M//x[4])])for j in [1,2,3]]
        events=sorted({Q(0),Q(1)}.union(*map(set,terms)))
        old=[r for r in rows if (r['cutoff'],r['stratum'])==idx]
        assert len(old)==len(events)
        for t,(value,r)in enumerate(zip(events,old,strict=True)):
            exact(r,from_inclusive=value,to_exclusive=events[t+1] if t+1<len(events) else 'endpoint_1')
            low,high,obs=[Q(bisect_right(series,value),len(series))for series in terms]
            for name,v in [('from_rate',value),('marginal_meets',high),('marginal_exceeds',1-low),
                           ('unresolved',low-high),('observed_exceeds',1-obs),
                           ('unresolved_and_exceeds',low-obs),('unresolved_and_meets',obs-high)]:
                near(v,r[name])
            k+=1
    assert k==len(rows)
    return k
def verify_corr(a,tasks,summary):
    y=[a[('0.50','FN','unresolved','0.01','')][r['did']]for r in tasks]
    n=[int(z['test_n'])for z in tasks];q=[int(z['P'])for z in tasks]
    f=[Q(x,b)for x,b in zip(q,n,strict=True)]
    g=[abs(v-(1-v))for v in f]
    def ranks(a):
        import bisect
        vals=sorted(a)
        return [(bisect.bisect_left(vals,x)+bisect.bisect_right(vals,x)+1)/2 for x in a]
    covar={'test_size':n,'P':q,'positive_fraction':f,'absolute_class_imbalance':g}
    for s in summary:
        v=covar.pop(s['covariate'])
        near(statistics.correlation(ranks(v),ranks(y)),s['spearman'])
    assert not covar
def lin(x,n,d):
    i,j=divmod((len(x)-1)*n,d)
    if not j:return x[i]
    return ((d-j)*x[i]+j*x[i+1])/d
def verify_summaries(dst,a,tasks):
    tab=dst/'tables'
    main=read(tab/'primary_bootstrap.csv')
    ids=sorted(int(z['did'])for z in tasks)
    assert len(set(ids))==len(ids)==30
    rng=random.Random(9241301)
    draws=[[rng.randrange(len(ids))for _ in ids]for _ in range(10000)]
    h=hash_(bytes(itertools.chain.from_iterable(draws)))
    assert h==json.loads((dst/'checks/resampling.json').read_bytes())['draw_sha256']
    for i,(r,d) in enumerate(zip(main,draws,strict=True),1):
        exact(r,replicate=i,source_indices_0_based=' '.join(map(str,d)))
    stats=keyed(tab/'summary.csv','cutoff','stratum','metric','rate','similarity_pp','group')
    taskmap={int(z['did']):z for z in tasks}
    bands={'all':lambda z:True,'P_lt_100':lambda z:int(z['P'])<100,'P_ge_100':lambda z:int(z['P'])>=100,
           'OpenML-CC18':lambda z:z['source']=='OpenML-CC18','TabRepo':lambda z:z['source']=='TabRepo'}
    tested=0;cis=0;nr=0
    for key,v in a.items():
        cut,lay,metric,rate,_=key
        labels=list(bands) if cut=='0.50'and lay in ('FN','FP')and (rate=='0.01' or metric in ('new_error_rate','width_rate'))else ['all']
        for band in labels:
            s=stats.pop(key+(band,))
            mask=[bands[band](taskmap[i])for i in ids]
            series=[v[str(i)]if keep else None for i,keep in zip(ids,mask,strict=True)]
            values=sorted(x for x in series if x is not None)
            k=len(values)
            exact(s,group_size=sum(mask),available=k,unavailable=sum(mask)-k)
            real=[float(x)if x is not None else None for x in series]
            raw=[]
            if k:
                qs=statistics.quantiles(values,n=4,method='inclusive') if k>1 else [values[0]]*3
                for label,num in [('mean',statistics.mean(values)),('median',statistics.median(values)),('q1',qs[0]),
                                ('q3',qs[2]),('minimum',min(values)),('maximum',max(values))]:
                    near(num,s[label])
                if k==len(ids):
                    raw=[math.fsum(map(real.__getitem__,d))/k for d in draws]
                else:
                    for d in draws:
                        subset=[real[j]for j in d if real[j]is not None]
                        if subset:raw.append(math.fsum(subset)/len(subset))
                if (cut,lay,metric,rate,band)==('0.50','FN','unresolved','0.01','all'):
                    for r,value in zip(main,raw,strict=True):near(value,r['mean']);nr+=1
            else:exact(s,mean='NA',median='NA',q1='NA',q3='NA',minimum='NA',maximum='NA')
            exact(s,resamples_defined=len(raw),resamples_undefined=10000-len(raw))
            if k>=20:
                raw.sort();near(lin(raw,1,40),s['ci_low']);near(lin(raw,39,40),s['ci_high'])
                exact(s,ci_note='percentile_95_equal_sources');cis+=1
            else:
                exact(s,ci_low='NA',ci_high='NA',ci_note='under_20_available_sources'if k else 'no_defined_source')
            tested+=1
    assert not stats and nr==10000
    return dict(summaries=tested,verified_intervals=cis,individual_primary_replicates=nr,
                draw_indices_verified=len(ids)*nr,draws_sha256=h)
def audit(panels,dst,target):
    assert not sys.flags.optimize and sys.version_info[:3]==(3,11,9)and 'scorepolicyaudit'not in sys.modules
    result,a,segments,tasks=independent_counts(panels,dst)
    result['tolerance_segments']=verify_curves(segments,read(dst/'tables/tolerance_curve.csv'))
    verify_corr(a,tasks,read(dst/'tables/correlations.csv'));result['rank_correlations']=4
    result.update(verify_summaries(dst,a,tasks))
    result.update(fraction_checks=near.tests,max_absolute_rate_difference=near.error,
       integer_category_mismatches=0,numerical_mismatches_over_tolerance=0,verified=True)
    assert all(x not in sys.modules for x in ('numpy','product','scorepolicyaudit','bounds','estimates','identify'))
    with target.open('x',encoding='utf-8',newline='\n')as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
    print(result)
if __name__=='__main__':audit(*map(Path,sys.argv[1:]))
