"""Pooled integer identification. All masks are ephemeral, only aggregates leave the process."""
from bounds import bounds
from cohort import CUTS, LEGACY, DIRECTIONS, PAIRS, TYPES, NAMES, open_source, run_release
from synthetic import write, save

OBS=('n','a','b','I','R','C','T','D')
LIMITS=tuple(f'{v}_{side}' for v in 'IRCTD' for side in ('lo','hi'))
KEYS=('cutoff','left','right','pair','kind','forward','scope','error')
def per100(value,n):
    return f'{100*value/n:.12f}' if n else 'NA'
def info(cut,left,right,scope,err):
    forward=(left,right) in PAIRS
    return dict(cutoff=cut,left=left,right=right,pair='-'.join((left,right) if forward else (right,left)),
                kind='fusion' if {left,right}&set(NAMES[5:]) else 'component',forward=int(forward),
                scope=scope,error=err)
def finish(row):
    n,a,b,i,r,c,t,d=(row[x] for x in OBS)
    assert n==i+r+c+t and (a,b,d)==(r+c,i+c,i+r)
    assert i-r==b-a and 0<=d<=n
    for v in 'IRCTD':
        assert 0<=row[v+'_lo']<=row[v]<=row[v+'_hi']<=n
    w=row['I_hi']-row['I_lo']
    assert all(row[v+'_hi']-row[v+'_lo']==w for v in 'IRCT')
    assert row['D_hi']-row['D_lo']==2*w and (d-row['D_lo'])%2==0
    assert row['D_lo']==row['I_lo']+row['R_lo'] and row['D_hi']==row['I_hi']+row['R_hi']
    row.update(net=b-a,width=w,width_per100=per100(w,n),actual_per100=per100(i,n),
               identified=int(w==0),D_above_min=d-row['D_lo'],D_above_min_per100=per100(d-row['D_lo'],n))
    return row
def one(cut,left,right,err,group,cover,m):
    old,new=m[left]&cover,m[right]&cover
    count=(cover.bit_count(),old.bit_count(),new.bit_count(),(new&~old).bit_count(),
           (old&~new).bit_count(),(old&new).bit_count(),(cover&~(old|new)).bit_count(),(old^new).bit_count())
    row=info(cut,left,right,group,err)
    row.update(zip(OBS,count,strict=True))
    row.update(zip(LIMITS,bounds(*count[:3]),strict=True))
    assert row['D']-row['D_lo']==2*min(row['I'],row['R'])
    assert row['I_hi']-row['I_lo']==min(row['a'],row['b'],row['n']-row['a'],row['n']-row['b'])
    return finish(row)
def add(parts,scope,err):
    assert parts
    first=parts[0]
    assert all(tuple(first[t] for t in KEYS[:6])==tuple(r[t] for t in KEYS[:6]) for r in parts)
    row=info(first['cutoff'],first['left'],first['right'],scope,err)
    row.update({field:sum(p[field] for p in parts) for field in OBS+LIMITS})
    return finish(row)
def total(x,y):
    assert (x['error'],y['error'])==TYPES and x['scope']==y['scope']
    z=add((x,y),x['scope'],'BOTH')
    assert z['D_lo']>=abs(z['net'])
    return z
def check_flip(block):
    index={(r['cutoff'],r['left'],r['right'],r['scope'],r['error']):r for r in block}
    assert len(index)==len(block)
    for (cut,l,r,scope,err),a in index.items():
        b=index[cut,r,l,scope,err]
        assert a['forward']+b['forward']==1 and a['a']==b['b'] and a['b']==b['a']
        assert a['net']==-b['net'] and a['width']==b['width']
        for x,y in zip('IRCTD','RICTD',strict=True):
            for suffix in ('','_lo','_hi'):assert a[x+suffix]==b[y+suffix]
def ref_record(x,y):
    d=total(x,y)
    z=dict(group=x['scope'],left=x['left'],right=x['right'],kind=x['kind'],cutoff=x['cutoff'],
           n=d['n'],p=x['n'],neg=y['n'])
    for prefix,m in [('fn_',x),('fp_',y),('',d)]:
        for k,t in zip(('before','after','new','resolved','common','net'),('a','b','I','R','C','net'),strict=True):
            z[prefix+k]=m[t]
    z.update(gross=d['D'],gross_rate=d['D']/d['n'],net_rate=d['net']/d['n'],small_net=int(100*abs(d['net'])<=d['n']))
    return z
def pooled(classes,masks):
    data=[];combined=[];legacy=[]
    for cut in LEGACY:
        for l,r in DIRECTIONS if cut in CUTS else PAIRS:
            x,y=(one(cut,l,r,err,'pool',classes[err],masks[cut]) for err in TYPES)
            if x['forward']: legacy.append(ref_record(x,y))
            if cut in CUTS:
                data.extend((x,y));combined.append(total(x,y))
    assert len(data)==252 and len(combined)==126 and len(legacy)==357
    check_flip(data);check_flip(combined)
    return data,combined,legacy
def run_pooled(deposit,wheel,tables,checks):
    truth,sites,texts=open_source(deposit)
    classes,masks,audit=run_release(wheel,truth,sites,texts)
    p,combined,old=pooled(classes,masks)
    write(tables/'pooled.csv',p)
    write(tables/'pooled_changes.csv',combined)
    write(checks/'regression_17_cutoffs.csv',old)
    save(checks/'release.json',audit)
    return sites,classes,masks,p,combined,old,audit