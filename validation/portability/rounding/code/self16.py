"""Reference tests using direct permutation enumeration. No use of product."""
from itertools import permutations,combinations,product
from pathlib import Path
from collections import Counter
from fractions import Fraction as F
from decimal import Decimal,ROUND_HALF_EVEN
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import oracle16 as ref
from input16 import putfile, PLAN

def tests():
    vals=['.49995','.49985','0.50005','0.499949','0.500051','0','1','2e-23','0.000005','0.999995','0.000015']
    base,x=ref.scale(vals)
    assert ref.rounding(x,base,4)[3]<base//2
    assert ref.rounding(ref.rounding(x,base,5),base,4)[3]==base//2
    for places in [6,5,4,3,2,1]:
        assert ref.rounding(x,base,places)==tuple(int(Decimal(t).quantize(Decimal(1).scaleb(-places),ROUND_HALF_EVEN)*base)for t in vals)
    cases=0;tested=0;na=0;outcomes=0;structures=set();ord4=list(permutations(range(4)))
    for values in [(5,5,5,5),(7,7,3,3),(4,4,4,6),(1,2,3,4),(6,5,0,0),(2,9,8,2),(9,1,1,7)]:
        for pct in (0,25,50,75,100):
            a={};ranks={};k=pct//25
            for r in PLAN['rules']:
                a[r]=ref.allot(ref.priorities(values,10,r),4,pct,r=='Random')
                outcomes+=1
                eligible=[i for i,v in enumerate(values)if r!='Highest-below'or v<5]
                if len(eligible)<k:
                    na+=1
                    assert not a[r].ok
                    continue
                def key(i):
                    if r=='Random':return 0
                    if r=='Closest':return abs(5-values[i])
                    return 10-values[i]
                ranks[r]=[set(sorted([i for i in pi if i in eligible],key=key)[:k])for pi in ord4]
                for i in range(4):
                    assert F(sum(i in take for take in ranks[r]),24)==F(a[r].num[i],a[r].den)
            for mask in range(16):
                err=frozenset(i for i in range(4)if mask>>i&1)
                dif={}
                for r,selections in ranks.items():
                    dif[r]=[len(err-s)for s in selections];vals=dif[r];cases+=1
                    assert ref.remaining(a[r],err)[:3]==(min(vals),F(sum(vals),24),max(vals))
                for l,r in combinations(ranks,2):
                    g,h=a[l].group,a[r].group
                    structures.add('fixed'if not(g and h)else 'same'if g==h else 'apart'if not g&h else 'nested')
                    for mode in ('shared_rank','independent'):
                        seq=zip(dif[l],dif[r])if mode=='shared_rank'else product(dif[l],dif[r])
                        dist=Counter(y-x for x,y in seq)
                        n=sum(dist.values())
                        prob=ref.signprob(a[l],a[r],err,mode)
                        assert prob['minimum']==min(dist)and prob['maximum']==max(dist)
                        assert prob['mean']==F(sum(k*v for k,v in dist.items()),n)
                        assert [prob[q]for q in ('lt','eq','gt')]==[F(sum(v for k,v in dist.items()if (k>0)-(k<0)==t),n)for t in (-1,0,1)]
                        tested+=1
    assert len(structures)==4
    return dict(rounding=66,no_double_rounding=True,allocations=outcomes,unavailable=na,permutation_errors=cases,
        sign_distributions=tested,overlap=sorted(structures),orders=24,independent_orders=576)
if __name__=='__main__':
    result=tests()
    putfile(Path(sys.argv[1]),result);print(result)
