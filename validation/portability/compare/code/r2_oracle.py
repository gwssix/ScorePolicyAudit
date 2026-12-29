"""Reference arithmetic, separate from both paths. Uses each unmodified source panel."""
from collections import Counter
from fractions import Fraction
import math
def transitions(panel,left,right,c1,c2):
    c1,c2=map(float,(c1,c2))
    wrong=[set(),set()]
    pos=set();neg=set()
    for r in panel:
        k=r['row_id'];y=int(r['y'])
        (pos if y else neg).add(k)
        if int(float.fromhex(r[left])>=c1)!=y:wrong[0].add(k)
        if int(float.fromhex(r[right])>=c2)!=y:wrong[1].add(k)
    old,new=wrong
    gain,loss=new-old,old-new
    keys=[sorted(mask & subset)for mask in (pos,neg)for subset in (gain,loss)]
    assert sum(map(len,keys))==len(old^new)
    return keys,[len(old),len(new),len(gain),len(loss)]
def hold(panel,family,rule,rate,cutoff):
    # Integer budget and membership in priority groups are evaluated before any use of y.
    c=float(cutoff);q=Fraction(rate)
    budget=math.floor(len(panel)*q+Fraction(1,2))
    groups={}
    for r in panel:
        x=float.fromhex(r[family])
        level=(x-c if x>=c else c-x) if rule=='Closest'else 0
        groups.setdefault(level,[]).append(r['row_id'])
    unfilled=budget;assign={};boundary=set();d=0
    for level in sorted(groups):
        members=groups[level]
        pick=min(len(members),unfilled);unfilled-=pick
        if 0<pick<len(members):boundary=set(members);d=pick
        for k in members:assign[k]=Fraction(pick,len(members))
    assert unfilled==0 and sum(assign.values())==budget
    def limits(y):
        wrong={r['row_id']for r in panel if int(r['y'])==y and int(float.fromhex(r[family])>=c)!=y}
        e=sum(assign[k]==0 for k in wrong)
        q=len(wrong&boundary);b=len(boundary)-q
        # Bounds via the errors among the unallocated part of the boundary.
        left=len(boundary)-d
        return (e+max(0,left-b),sum((1-assign[k]for k in wrong),Fraction(0)),e+min(left,q))
    return budget,assign,limits(1),limits(0),len(boundary),d
def check_hold(expected,answer):
    k,w,fn,fp,m,d=expected;ka,wa,fna,fpa=answer
    assert set(w)==set(wa)and all(math.isfinite(x)for x in wa.values())
    weight_gap=max(abs(wa[u]-float(v))for u,v in w.items())
    expected_gap=max(abs(float(t[1])-g[1])for t,g in [(fn,fna),(fp,fpa)])
    ok=(k==ka and fna[::2]==fn[::2]and fpa[::2]==fp[::2])
    return dict(k=ka,m_partial=m,d_partial=d,weight_count=len(w),
       weight_gap=weight_gap,expected_gap=expected_gap,budget_gap=abs(math.fsum(wa.values())-k),
       exact_integer=int(ok),fn_low=fna[0],fn_value=float(fna[1]),fn_high=fna[2],
       fp_low=fpa[0],fp_value=float(fpa[1]),fp_high=fpa[2])
