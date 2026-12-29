"""EXP12 bounds applied to EXP13 counts. All decision thresholds use integer arithmetic."""
from common import *
from bounds import bounds,classify
def identify(dest):
    ref=lock();c=dest/'tables'
    d=read_csv(c/'decisions.csv');ordered=read_csv(c/'directions.csv')
    margins={(v['did'],v['cutoff'],v['family']):v for v in d}
    directed={(v['did'],v['cutoff'],v['left'],v['right']):v for v in ordered}
    assert len(directed)==len(ordered)==ref['directed_all_thresholds'] and len(margins)==len(d)
    paired=[];strata=[];grid=[];sets=set()
    changed_cells=0;unique_issues=0
    for (did,cut,l,r),row in directed.items():
        inv=directed[did,cut,r,l]
        assert (inv['error_before'],inv['error_after'],inv['changed'])==(row['error_after'],row['error_before'],row['changed'])
        x=margins[did,cut,l];y=margins[did,cut,r];n=int(row['n']);p=int(row['P'])
        assert int(x['P'])==int(y['P'])==p and int(x['n'])==int(y['n'])==n
        assert x['errors']==row['error_before'] and y['errors']==row['error_after']
        count_diff=int(row['error_after'])-int(row['error_before'])
        net=changed=new=resolved=0
        base=dict(did=did,cutoff=cut,left=l,right=r)
        for error,layer in [('FN',p),('FP',n-p)]:
            a,b=int(x[error]),int(y[error])
            i,j=int(row['new_'+error]),int(row['resolved_'+error])
            assert i==int(inv['resolved_'+error]) and j==int(inv['new_'+error]) and i-j==b-a
            shared=b-i;none=layer-a-i;discord=i+j
            assert shared==a-j and layer==shared+none+discord
            net+=b-a;changed+=discord;new+=i;resolved+=j
            fields=['new','resolved','shared_error','correct_both','disagree']
            limits=bounds(layer,a,b)
            region={v+'_'+s:q for (v,s),q in zip(itertools.product(fields,('min','max')),limits,strict=True)}
            for field,val in zip(fields,[i,j,shared,none,discord],strict=True):
                assert 0<=region[field+'_min']<=val<=region[field+'_max']<=layer
            lo,hi=limits[:2]
            assert hi-lo==min(a,b,layer-a,layer-b)
            assert (discord-limits[-2])%2==0 and limits[-1]-limits[-2]==2*(hi-lo)
            if hi==lo:unique_issues+=1
            term=dict(**base,stratum=error)
            strata.append(dict(**term,denominator=layer,old_errors=a,new_model_errors=b,introduced=i,resolved=j,
                     shared_error=shared,correct_both=none,disagreement=discord,net=b-a,**region,
                     width=hi-lo,possible_new_counts=hi-lo+1,actual_pct=pct(i,layer),width_pct=pct(hi-lo,layer),
                     unresolved_starts_at=str(Fraction(lo,layer)) if hi>lo else 'none',
                     unresolved_ends_before=str(Fraction(hi,layer)) if hi>lo else 'none',
                     actual_meets_from=str(Fraction(i,layer))))
            for rate in RATES:
                k,decision,truth=classify(layer,lo,hi,i,rate)
                assert decision==truth or decision=='unresolved'
                assert Fraction(k,layer)<=Fraction(rate)<Fraction(k+1,layer)
                assert (Fraction(lo,layer)<=Fraction(rate)<Fraction(hi,layer))==(decision=='unresolved')
                grid.append(dict(**term,rate=rate,denominator=layer,allow_count=k,lower=lo,upper=hi,
                            observed=i,marginal_status=decision,paired_status=truth))
        assert net==new-resolved==count_diff and changed==new+resolved==int(row['changed'])
        changed_cells+=changed
        if (did,cut,r,l)in sets:continue
        sets.add((did,cut,l,r))
        for bound in SIM:
            # A rate difference measured in percentage points, equality included.
            similar=100*abs(net)<=Fraction(bound)*n
            paired.append(dict(**base,similarity_pp=bound,n=n,old_errors=x['errors'],new_model_errors=y['errors'],
                         abs_error_gap=abs(net),abs_gap_pp=pct(abs(net),n),similar=int(similar),
                         changed=changed,disagree_pct=pct(changed,n),any_change=int(changed>0)))
    assert len(sets)==ref['pairs_one_threshold']*3 and len(paired)==len(sets)*3
    assert len(grid)==ref['classification_cells_all_thresholds'] and len(strata)*len(RATES)==len(grid)
    out_csv(c/'strata.csv',strata);out_csv(c/'tolerance.csv',grid);out_csv(c/'pairs.csv',paired)
    summary=dict(adopted_engine_sha256=ENGINE,directions=len(ordered),paired_strata=len(strata),threshold_pair_cells=len(sets),
        similarity_cells=len(paired),tolerance_cells=len(grid),fully_identified_counts=unique_issues,
        exact_reverse_contradictions=0,marginal_definite_contradictions=0,observed_outside_bounds=0,
        all_verified=True)
    out_json(dest/'checks/bounds.json',summary)
    return summary
if __name__=='__main__':print(identify(Path(sys.argv[1])))
