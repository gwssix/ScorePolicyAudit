"""STEP 8. Compare two information sets for the same observations."""
from collections import Counter
from fractions import Fraction
from cohort import CUTS, DIRECTIONS, SITES, TYPES, group_masks
from paired import one, add, total, check_flip, per100, OBS, LIMITS, KEYS
from synthetic import write, save

def reduction(x,y):
    same=tuple(k for k in KEYS if k!='scope')+OBS
    assert all(x[k]==y[k] for k in same)
    for v in 'IRCTD':
        assert x[v+'_lo']<=y[v+'_lo']<=y[v]<=y[v+'_hi']<=x[v+'_hi']
    down=x['I_hi']-y['I_hi']; up=y['I_lo']-x['I_lo']
    assert x['width']-y['width']==down+up>=0
    assert x['D_lo']+up*2==y['D_lo'] and x['D_hi']-2*down==y['D_hi']
    row={k:x[k] for k in KEYS if k!='scope'}
    row.update(n=x['n'],a=x['a'],b=x['b'],I=x['I'],R=x['R'],C=x['C'],T=x['T'],D=x['D'],net=x['net'])
    for kind,v in [('pooled',x),('stratified',y)]:
        row.update({kind+'_'+k:v[k] for k in ('I_lo','I_hi','width','width_per100','D_lo','D_hi','D_above_min')})
    row.update(lower_gain=up,upper_drop=down,shrinkage=up+down,shrinkage_pp=per100(down+up,x['n']),
               strictly_narrower=int(up+down>0))
    return row
def qlinear(values,q):
    a=sorted(values);t=(len(a)-1)*q
    k=int(t)
    return Fraction(a[k])+(a[min(k+1,len(a)-1)]-a[k])*(t-k)
def summaries(block):
    result=[]
    for cut in CUTS:
        for err in ('FN','FP','BOTH'):
            for kind,num in [('all',21),('component',10),('fusion',11)]:
                z=[r for r in block if r['cutoff']==cut and r['error']==err and r['forward'] and kind in ('all',r['kind'])]
                n=z[0]['n']
                assert len(z)==num and all(t['n']==n for t in z)
                row=dict(cutoff=cut,error=err,kind=kind,pairs=num,n=n,
                         strict=sum(t['strictly_narrower'] for t in z),unchanged=sum(t['shrinkage']==0 for t in z),
                         pooled_singletons=sum(t['pooled_width']==0 for t in z),
                         stratified_singletons=sum(t['stratified_width']==0 for t in z),
                         lower_raised_forward=sum(t['lower_gain']>0 for t in z),upper_lowered_forward=sum(t['upper_drop']>0 for t in z))
                for stat in ('pooled_width','stratified_width','shrinkage','pooled_D_above_min','stratified_D_above_min'):
                    vals=[t[stat] for t in z]
                    for i,k in enumerate(('min','q1','median','q3','max')):
                        quant=qlinear(vals,Fraction(i,4))
                        row[stat+'_'+k]=str(quant)
                        row[stat+'_'+k+'_per100']=per100(float(quant),n)
                result.append(row)
    return result

def run_sites(sites,classes,masks,pooled,pooled_totals,tables,checks):
    by_site=[];combined=[];merged=[];merged_totals=[]
    site_masks=group_masks(sites)
    for cut in CUTS:
        for l,r in DIRECTIONS:
            cells={err:[] for err in TYPES}
            for group,site_mask in site_masks.items():
                x,y=(one(cut,l,r,err,group,classes[err]&site_mask,masks[cut]) for err in TYPES)
                by_site.extend((x,y));combined.append(total(x,y))
                for row in (x,y): cells[row['error']].append(row)
            m=[]
            for err,chunk in cells.items():
                assert tuple(t['scope'] for t in chunk)==SITES
                united=add(chunk,'stratified',err)
                # Sum all attainable contiguous integer ranges, one set at a time.
                reachable={0}
                for a in chunk:
                    reachable={x+y for x in reachable for y in range(a['I_lo'],a['I_hi']+1)}
                assert reachable==set(range(united['I_lo'],united['I_hi']+1))
                assert united['I_lo']==sum(max(0,v['net']) for v in chunk)
                assert united['D_lo']==sum(abs(v['net']) for v in chunk)
                m.append(united)
            merged.extend(m);merged_totals.append(total(*m))
    assert (len(by_site),len(combined),len(merged),len(merged_totals))==(4284,2142,252,126)
    for group in (by_site,combined,merged,merged_totals):check_flip(group)
    def index(data):
        return {(r['cutoff'],r['left'],r['right'],r['error']):r for r in data}
    x=index(pooled+pooled_totals);y=index(merged+merged_totals)
    assert len(x)==len(y)==378 and x.keys()==y.keys()
    reductions=[reduction(x[k],y[k]) for k in y]
    report=summaries(reductions)
    for name,records in [('site',by_site),('site_changes',combined),('stratified',merged),
                         ('stratified_changes',merged_totals),('narrowing',reductions),('width_summary',report)]:
        write(tables/(name+'.csv'),records)
    sizes=[dict(site=s,people=v.bit_count(),positive=(classes['FN']&v).bit_count(),
                negative=(classes['FP']&v).bit_count()) for s,v in site_masks.items()]
    write(tables/'site_sizes.csv',sizes)
    audit=dict(site_rows=len(by_site),site_totals=len(combined),zero_size_rows=sum(r['n']==0 for r in by_site),
               nonexpansion_comparisons=len(reductions),quantities_each=5,
               site_support_checks=len(merged),partition_count=len(sizes),nonexpansion_failures=0,
               paired_out_of_bounds=0,unchanged_sums=True)
    save(checks/'partition.json',audit)
    return by_site,combined,merged,merged_totals,reductions,report,audit