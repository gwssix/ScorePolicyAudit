"""STEP 9. Exact rational thresholds. Curves enumerate changes in r, not approximate grid points."""
import csv
from collections import Counter,defaultdict
from fractions import Fraction as Q
from itertools import product
from synthetic import write,save
from bounds import classify
from cohort import CUTS, TYPES, SITES, DIRECTIONS
from edge import RATES

KEY=('cutoff','left','right','pair','kind','forward','error')
def read_table(path):
    with path.open(newline='',encoding='utf8') as f:
        return [{k:int(v) if k in ('n','I','I_lo','I_hi','forward') else v for k,v in r.items()} for r in csv.DictReader(f)]

def record(a,b=None):
    top={k:a[k] for k in KEY}
    top.update(scope=a['scope'],n=a['n'],I=a['I'],L=a['I_lo'],U=a['I_hi'])
    if b is not None:
        assert all(a[k]==b[k] for k in KEY+('I','n')) and b['scope']=='stratified'
        top.update(Ls=b['I_lo'],Us=b['I_hi'])
    return top

def labels(d,rate):
    n,obs=d['n'],d['I']
    k,a,paired=classify(n,d['L'],d['U'],obs,rate)
    if 'Ls' not in d:
        return dict(allowed=k if n else 'NA',site_status=a,paired=paired)
    m,b,actual=classify(n,d['Ls'],d['Us'],obs,rate)
    assert (m,actual)==(k,paired) and a in ('unresolved',b) and b in ('unresolved',paired)
    return dict(allowed=k if n else 'NA',pooled=a,stratified=b,paired=paired,
                resolved_by_site_totals=int(a=='unresolved' and b!='unresolved'))

def named(records):
    for d in records:
        for rate in RATES:
            yield dict(**d,rate=rate,**labels(d,rate))

def segments(records):
    for r in records:
        n=r['n']
        breaks=sorted({0,n,r['I'],r['L'],r['U'],r.get('Ls',0),r.get('Us',n)}) if n else [0]
        # At a boundary the result uses the value on its right. Merge the exact point 1 when unchanged.
        prev=None
        for index,k in enumerate(breaks):
            nxt=breaks[min(index+1,len(breaks)-1)]
            data=labels(r,Q(k,n) if n else '0')
            data.pop('allowed')
            if prev and all(prev[p]==v for p,v in data.items()):
                prev['through_num']=nxt;prev['include_right']=int(k==n)
            else:
                if prev:yield prev
                prev=dict(**r,from_num=k,through_num=nxt,den=n,include_right=int(k==n),**data)
        if prev:yield prev

def summarize(members):
    size=len(members)
    states=('meets','unresolved','exceeds','NA')
    groups=('pooled','stratified','paired') if 'pooled' in members[0] else ('site_status','paired')
    out={}
    for key in groups:
        dist=Counter(r[key] for r in members)
        assert sum(dist[s] for s in states)==size and (key!='paired' or dist['unresolved']==0)
        out.update({key+'_'+s:dist[s] for s in states})
    if len(groups)==3:
        out['resolved_by_site_totals']=out['pooled_unresolved']-out['stratified_unresolved']
        for key in ('pooled','stratified'):
            for status in ('meets','exceeds'):
                out[key+'_unknown_then_'+status]=sum(r[key]=='unresolved' and r['paired']==status for r in members)
                assert out[key+'_unknown_then_'+status]+out[key+'_'+status]==out['paired_'+status]
    return out
def groups(records):
    lookup=defaultdict(list)
    for r in records:
        for kind in ('all',r['kind']):
            lookup[r['cutoff'],r['error'],kind,r['scope'],r.get('rate','')].append(r)
    for (cut,err,kind,scope,rate),members in lookup.items():
        n=members[0]['n']
        assert len(members)=={'all':42,'component':20,'fusion':22}[kind] and all(r['n']==n for r in members)
        keys=dict(cutoff=cut,error=err,kind=kind,scope=scope,n=n,directions=len(members))
        if rate:
            keys.update(rate=rate,allowed=members[0]['allowed'])
        yield keys,members
def curve(members):
    # Histograms of exact integer cutpoints avoid recomputing a decision for each direction and rate.
    n=members[0]['n']
    assert n>0
    keys=['L','U','Ls','Us','I']
    freq={key:Counter(r[key] for r in members) for key in keys}
    upto=Counter()
    for k in range(n+1):
        for key in keys:upto[key]+=freq[key][k]
        size=len(members)
        row=dict(from_num=k,through_num=min(k+1,n),den=n,include_right=int(k==n),
                 pooled_meets=upto['U'],pooled_unresolved=upto['L']-upto['U'],pooled_exceeds=size-upto['L'],
                 stratified_meets=upto['Us'],stratified_unresolved=upto['Ls']-upto['Us'],stratified_exceeds=size-upto['Ls'],
                 paired_meets=upto['I'],paired_exceeds=size-upto['I'])
        assert 0<=row['stratified_unresolved']<=row['pooled_unresolved']
        assert row['pooled_meets']<=row['stratified_meets']<=row['paired_meets']
        assert row['pooled_exceeds']<=row['stratified_exceeds']<=row['paired_exceeds']
        yield row

def run_rates(tables,checks):
    p,u,s=(read_table(tables/(stem+'.csv')) for stem in ('pooled','stratified','site'))
    index={(r['cutoff'],r['left'],r['right'],r['error']):r for r in u}
    a=[record(x,index[x['cutoff'],x['left'],x['right'],x['error']]) for x in p]
    local=[record(x) for x in s]
    assert len(a)==252 and len(local)==4284
    pooled_rates=list(named(a));site_rates=list(named(local))
    rates=[{**keys,**summarize(v)} for keys,v in groups(pooled_rates)]
    sites=[{**keys,**summarize(v)} for keys,v in groups(site_rates)]
    assert (len(pooled_rates),len(site_rates),len(rates),len(sites))==(1512,25704,108,1836)
    tracks=[{**keys,**r} for keys,v in groups(a) for r in curve(v)]
    assert len(tracks)==3*3*(403+1+468+1)
    cols=('cutoff','error','kind')
    lookup={tuple(m[k] for k in cols)+(m['from_num'],):m for m in tracks}
    for r in rates:
        c=lookup[tuple(r[k] for k in cols)+(r['allowed'],)]
        assert all(r[f]==v for f,v in c.items() if f in r)
    b=list(segments(a));c=list(segments(local))
    for stem,recordset in [('rates',pooled_rates),('site_rates',site_rates),('rate_summary',rates),
                          ('site_rate_summary',sites),('curve',tracks),('intervals',b),('site_intervals',c)]:
        write(tables/(stem+'.csv'),recordset)
    stats=dict(primary_and_sensitivity_rates=list(RATES),curves=len(tracks),global_intervals=len(b),site_intervals=len(c),
               directed_rate_rows=len(pooled_rates),local_rate_rows=len(site_rates),named_curve_check=len(rates),
               classifications_conflicting=0,floor_integer_only=True)
    save(checks/'rates.json',stats)
    return rates,stats