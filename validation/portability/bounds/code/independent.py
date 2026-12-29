"""Stand-alone verifier. Reads only the original deposit and public aggregate tables.
This implementation uses sets of source keys and enumerates feasible common errors.
No ScorePolicyAudit import, no study modules, no row-level material on disk.
"""
from pathlib import Path
from itertools import permutations, combinations
from fractions import Fraction
from collections import Counter, defaultdict
from functools import lru_cache
import csv, hashlib, io, zipfile, statistics, sys, json, argparse

M={'SVM':'svm','GNN':'gnn','RF':'rf','LR':'lr','PHENO':'pheno',
   'SP':'fusion_svm+pheno','GSP':'fusion_gnn+svm+pheno'}
PAIR=list(combinations(M,2))
CUT=('0.30','0.50','0.70')
TOL=('0','0.005','0.01','0.02','0.05','0.1')
SITES=tuple('S%02d'%i for i in range(1,18))
I_TYPES=('FN','FP')
ALL=I_TYPES+('BOTH',)
def load(path):
    with path.open(encoding='utf8',newline='') as file:
        return list(csv.DictReader(file))
def digest(buf):
    return hashlib.sha256(buf).hexdigest()
def read_raw(path):
    contents=path.read_bytes()
    assert digest(contents)=='e88dae0567cf204b5a164152a8a19c419ed7fb1bf89297dc5c5ad7bd1a9357f2'
    with zipfile.ZipFile(io.BytesIO(contents)) as z:
        stream=z.read('predictions/oof_strict.csv')
    assert digest(stream)=='53222a6baecd99d9e4f9fb0500100d88a9e27ad98ddb1068e06fe3d7100e5113'
    reader=csv.reader(io.StringIO(stream.decode('utf8')))
    names=next(reader)
    rows=list(reader);rows.reverse()
    assert names[:3]==['subject_id','site','label']
    by_id={r[0]:r for r in rows}
    assert len(by_id)==len(rows)==871 and '' not in by_id
    # The two sides of each join are constructed in different orders.
    positives={r[0] for r in rows if r[2]=='1'}
    negatives={r[0] for r in rows if r[2]=='0'}
    assert len(positives)==403 and len(negatives)==468 and positives.isdisjoint(negatives)
    site_keys=sorted(set(r[1] for r in rows))
    parts={name:{r[0] for r in rows if r[1]==value} for name,value in zip(SITES,site_keys,strict=True)}
    assert len(parts)==17 and set.union(*parts.values())==set(by_id)
    parts['pool']=set(by_id)
    matrices={}
    for i,(code,col) in enumerate(M.items()):
        cell=names.index(col)
        matrices[code]={r[0]:float(r[cell]) for r in (rows if i%2 else reversed(rows))}
        assert set(matrices[code])==set(by_id)
    return parts,{'FN':positives,'FP':negatives},matrices

@lru_cache(None)
def overlaps(n,a,b):
    # Try every possible number in the common-error cell and construct the other cells one by one.
    return tuple(h for h in range(n+1) if a-h>=0 and b-h>=0 and (a-h)+(b-h)+h<=n)
def convolve(tables):
    s={0}
    for q in tables:
        s={x+y for x in s for y in q[-1]}
    return tuple(sum(q[i] for q in tables) for i in range(4))+(tuple(sorted(s)),)
def population(subset,pred_a,pred_b,typ):
    e1=subset-pred_a if typ=='FN' else subset.intersection(pred_a)
    e2=subset-pred_b if typ=='FN' else subset.intersection(pred_b)
    n=len(subset);a=len(e1);b=len(e2);c=len(e1.intersection(e2))
    return (n,a,b,c,overlaps(n,a,b))
def rows_for_cut(parts,labels,matrix,cut):
    predicted={k:{idx for idx,val in s.items() if not val<float(cut)} for k,s in matrix.items()}
    for l,r in permutations(M,2):
        entries=defaultdict(list)
        for group,subset in parts.items():
            v=[]
            for typ,items in labels.items():
                record=population(items.intersection(subset),predicted[l],predicted[r],typ)
                if group!='pool':entries[typ].append(record)
                yield (cut,l,r,group,typ),record
                v.append(record)
            yield (cut,l,r,group,'BOTH'),convolve(v)
        small=[]
        for typ in I_TYPES:
            st=convolve(entries[typ])
            yield (cut,l,r,'stratified',typ),st
            small.append(st)
        yield (cut,l,r,'stratified','BOTH'),convolve(small)

def exact(x,r):
    if r is None:assert x=='NA'
    else:assert abs(Fraction(x)-r)<=Fraction(1,10**12)
def observed(z):
    n,a,b,c,s=z
    assert c in s
    return dict(n=n,a=a,b=b,I=b-c,R=a-c,C=c,T=n-a-b+c,D=a+b-2*c,net=b-a)
def support(z):
    n,a,b,c,cs=z
    return tuple(b-x for x in reversed(cs))
def verify_cell(r,z):
    n,a,b,c,s=z
    data=observed(z)
    for f,v in data.items():assert int(r[f])==v
    all_cells=[(b-x,a-x,x,n-a-b+x,a+b-2*x) for x in s]
    for name,col in zip('IRCTD',zip(*all_cells),strict=True):
        assert min(col)==int(r[name+'_lo']) and max(col)==int(r[name+'_hi'])
        assert sorted(col)==list(range(min(col),max(col)+1,2 if name=='D' else 1))
    assert int(r['width'])==len(s)-1 and int(r['identified'])==int(len(s)==1)
    excess=data['D']-min(z[-1] for z in all_cells)
    assert int(r['D_above_min'])==excess
    for field,value in [('width_per100',len(s)-1),('actual_per100',data['I']),('D_above_min_per100',excess)]:
        exact(r[field],Fraction(value*100,n) if n else None)
    return data
def meta(r):
    l,b=r['left'],r['right']
    assert r['kind']==('fusion' if any('fusion' in M[code] for code in (l,b)) else 'component')
    assert int(r['forward'])==int((l,b) in PAIR)
    assert r['pair']=='-'.join((l,b) if (l,b) in PAIR else (b,l))
def key(r,scope=None):
    return (r['cutoff'],r['left'],r['right'],scope or r['scope'],r['error'])
def verify_cells(tables,expected):
    used=set();sums={}
    for primary,scopes in [('pooled',{'pool'}),('stratified',{'stratified'}),('site',set(SITES))]:
        for suffix,types in [('',I_TYPES),('_changes',('BOTH',))]:
            for r in load(tables/(primary+suffix+'.csv')):
                k=key(r);meta(r)
                assert k not in used and k[3] in scopes and k[4] in types
                verify_cell(r,expected[k]);used.add(k)
                if k[3]=='pool':sums[k]=r
    assert set(expected)==used and len(used)==7182
    for name in SITES:
        site=[x for x in load(tables/'site_sizes.csv') if x['site']==name]
        assert len(site)==1
        for field,typ in [('positive','FN'),('negative','FP'),('people','BOTH')]:
            assert int(site[0][field])==expected['0.50','SVM','GNN',name,typ][0]
    return len(used)

def verify_gains(tables,expected):
    seen=set();collections=defaultdict(list)
    for r in load(tables/'narrowing.csv'):
        k=key(r,'pool');meta(r)
        assert k not in seen
        seen.add(k)
        z=expected[k];u=expected[key(r,'stratified')]
        assert z[:4]==u[:4] and set(u[-1])<=set(z[-1])
        obs=observed(z)
        for f,v in obs.items():assert int(r[f])==v
        for prefix,info in [('pooled',z),('stratified',u)]:
            nums=support(info);d=[info[1]+info[2]-2*x for x in info[4]]
            for f,v in [('I_lo',min(nums)),('I_hi',max(nums)),('width',len(nums)-1),
                        ('D_lo',min(d)),('D_hi',max(d)),('D_above_min',obs['D']-min(d))]:
                assert int(r[prefix+'_'+f])==v
            exact(r[prefix+'_width_per100'],Fraction(100*(len(nums)-1),z[0]))
        before=support(z);after=support(u)
        gain=len(before)-len(after)
        assert (int(r['lower_gain']),int(r['upper_drop']),int(r['shrinkage']),int(r['strictly_narrower']))==(
            min(after)-min(before),max(before)-max(after),gain,int(gain>0))
        exact(r['shrinkage_pp'],Fraction(gain*100,z[0]))
        if k[1:3] in PAIR:
            for g in ('all',r['kind']):collections[k[0],k[-1],g].append(r)
    assert len(seen)==378
    for summary in load(tables/'width_summary.csv'):
        sample=collections.pop((summary['cutoff'],summary['error'],summary['kind']))
        assert int(summary['pairs'])==len(sample) and all(v['n']==summary['n'] for v in sample)
        n=int(summary['n'])
        for name,field,zero in [('strict','shrinkage',False),('unchanged','shrinkage',True),
                                ('pooled_singletons','pooled_width',True),('stratified_singletons','stratified_width',True),
                                ('lower_raised_forward','lower_gain',False),('upper_lowered_forward','upper_drop',False)]:
            assert int(summary[name])==sum((int(r[field])==0)==zero for r in sample)
        for field in ('pooled_width','stratified_width','shrinkage','pooled_D_above_min','stratified_D_above_min'):
            data=[Fraction(r[field]) for r in sample]
            values=[min(data),*statistics.quantiles(data,n=4,method='inclusive'),max(data)]
            for suffix,y in zip(('min','q1','median','q3','max'),values,strict=True):
                assert y==Fraction(summary[field+'_'+suffix])
                exact(summary[field+'_'+suffix+'_per100'],y*100/n)
    assert not collections
    return len(seen)

def verify_rates(tables,exp):
    from bisect import bisect_right
    raw={k:tuple(sorted(support(z))) for k,z in exp.items() if k[-1] in I_TYPES}
    def expect(q,k):
        cut,l,r,sc,typ=q
        n,a,b,c,s=exp[q]
        def decide(key):
            ok=bisect_right(raw[key],k)
            return 'exceeds' if not ok else 'meets' if ok==len(raw[key]) else 'unresolved'
        record={'paired':'meets' if b-c<=k else 'exceeds'}
        if sc=='pool':
            record['pooled']=decide(q)
            record['stratified']=decide((cut,l,r,'stratified',typ))
            record['resolved_by_site_totals']=int(record['pooled']=='unresolved' and record['stratified']!='unresolved')
        else:record['site_status']=decide(q)
        return record
    def limits(r,q):
        meta(r)
        z=exp[q]
        assert (int(r['n']),int(r['I']),int(r['L']),int(r['U']))==(z[0],z[2]-z[3],min(raw[q]),max(raw[q]))
        if q[3]=='pool':
            s=raw[key(r,'stratified')]
            assert (int(r['Ls']),int(r['Us']))==(min(s),max(s))
    def compare_keys(r,values):
        assert all(r[k]==str(v) for k,v in values.items())
    checks=segments=curve_rows=summary_rows=grid=0
    for prefix,scope in [('',('pool',)),('site_',SITES)]:
        units={k for k in raw if k[3] in scope}
        planned={(k,t) for k in units for t in TOL}
        counts=defaultdict(Counter)
        for r in load(tables/(prefix+'rates.csv')):
            q=key(r);limits(r,q);rate=r['rate']
            planned.remove((q,rate))
            quota=Fraction(rate)*int(r['n'])
            k=int(quota)
            assert k==int(r['allowed']) and k<=quota<k+1
            ans=expect(q,k)
            compare_keys(r,ans)
            for kind in (r['kind'],'all'):
                acc=counts[q[0],q[-1],kind,q[3],rate,q[1]+'-'+q[2]]
                assert not acc
                acc.update({kk+'_'+vv:1 for kk,vv in ans.items() if type(vv) is str})
                if not prefix:
                    acc['resolved_by_site_totals']=ans['resolved_by_site_totals']
                    for how in ('pooled','stratified'):
                        if ans[how]=='unresolved':acc[how+'_unknown_then_'+ans['paired']]+=1
            checks+=1
        assert not planned
        by=defaultdict(Counter)
        for k,cnt in counts.items():
            by[k[:-1]].update(cnt);by[k[:-1]]['directions']+=1
        for r in load(tables/(prefix+'rate_summary.csv')):
            summary=by.pop((r['cutoff'],r['error'],r['kind'],r['scope'],r['rate']))
            n=exp[r['cutoff'],'SVM','GNN',r['scope'],r['error']][0]
            assert int(r['n'])==n and int(r['allowed'])==int(Fraction(r['rate'])*n)
            for f in set(r)-{'cutoff','error','kind','scope','rate','n','allowed'}:assert int(r[f])==summary[f]
            assert set(summary)<=r.keys()
            summary_rows+=1
        assert not by
        next_k=Counter()
        for r in load(tables/(prefix+'intervals.csv')):
            q=key(r);limits(r,q)
            assert q in units and int(r['n'])==int(r['den'])
            n=int(r['den']);a=int(r['from_num']);b=int(r['through_num']);inc=int(r['include_right'])
            assert inc in (0,1) and a==next_k[q] and 0<=a<b+inc<=n+1 and (not inc or b==n)
            for k in range(a,b+inc):
                compare_keys(r,expect(q,k));grid+=1
            next_k[q]=b+inc;segments+=1
        assert set(next_k)==units and all(next_k[q]==exp[q][0]+1 for q in units)
    bins=defaultdict(list)
    for q in raw:
        if q[3]!='pool':continue
        is_fusion=any('fusion' in M[code] for code in q[1:3])
        for part in ('all','fusion' if is_fusion else 'component'):bins[q[0],q[4],part].append(q)
    seen=Counter()
    for r in load(tables/'curve.csv'):
        axis=(r['cutoff'],r['error'],r['kind'])
        rows=bins[axis];n=exp[rows[0]][0]
        assert n==int(r['n'])==int(r['den']) and r['scope']=='pool'
        k=int(r['from_num'])
        assert k==seen[axis] and int(r['through_num'])==min(n,k+1) and int(r['include_right'])==int(n==k)
        assert len(rows)==int(r['directions'])
        obs=Counter()
        for q in rows:
            d=expect(q,k)
            for x in ('pooled','stratified','paired'):obs[x+'_'+d[x]]+=1
        for name in r:
            if name.startswith(('pooled_','stratified_','paired_')):assert obs[name]==int(r[name])
        seen[axis]+=1
        curve_rows+=1
    assert set(seen)==set(bins) and all(seen[k]==exp[v[0]][0]+1 for k,v in bins.items())
    return dict(named_rate_rows=checks,grouped_rates=summary_rows,segments=segments,
                integer_rate_cells=grid,continuous_curve_rows=curve_rows)

def historical(path,parts,labels,matrix):
    data=load(path);seen=set()
    for r in data:
        cut=r['cutoff'];k=(cut,r['left'],r['right'])
        assert k not in seen and r['group']=='pool'
        seen.add(k)
        sets=[{idx for idx,s in matrix[m].items() if s>=float(cut)} for m in k[1:]]
        both=Counter()
        for err in I_TYPES:
            z=population(labels[err],*sets,err)
            values=observed(z)
            assert int(r['p' if err=='FN' else 'neg'])==values['n']
            for name,code in zip(('before','after','new','resolved','common','net'),('a','b','I','R','C','net'),strict=True):
                assert int(r[err.lower()+'_'+name])==values[code];both[name]+=values[code]
        for field,v in both.items():assert int(r[field])==v
        assert int(r['n'])==len(parts['pool']) and int(r['gross'])==len(sets[0]^sets[1])
        for f in ('gross','net'):exact(r[f+'_rate'],Fraction(int(r[f]),len(parts['pool'])))
        assert int(r['small_net'])==int(abs(int(r['net']))<=Fraction(len(parts['pool']),100))
    assert seen=={('0.%02d'%j,l,r) for j in range(10,91,5) for l,r in PAIR}
    return len(data)
def independent(deposit,tables,checks):
    if not __debug__:raise RuntimeError('verification requires assertions')
    raw=read_raw(deposit)
    exp=dict(kv for c in CUT for kv in rows_for_cut(*raw,c))
    out={'method':'Identifier sets, enumerated common-error cells, discrete convolution and direct tolerance-set counting',
         'release_or_study_imported':False,'mismatches':0,'cell_rows':verify_cells(tables,exp),
         'narrowing_rows':verify_gains(tables,exp),'width_summaries':27,
         'legacy_rows':historical(checks/'regression_17_cutoffs.csv',*raw)}
    out.update(verify_rates(tables,exp))
    return out
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--deposit',required=True,type=Path)
    p.add_argument('--data',required=True,type=Path)
    args=p.parse_args()
    if any(m in sys.modules for m in ('scorepolicyaudit','cohort','paired','partition','tolerance','bounds')):
        raise RuntimeError('run in an isolated process')
    result=independent(args.deposit,args.data/'tables',args.data/'checks')
    print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()