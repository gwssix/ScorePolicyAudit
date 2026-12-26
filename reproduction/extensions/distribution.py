# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Independent sign probabilities by integer placement counts.
"""
import itertools
from fractions import Fraction as Q
from functools import lru_cache
from math import comb
from collections import Counter
from bisect import bisect_left,bisect_right

@lru_cache(4096)
def marked(n,t,d):
    """Unnormalised counts for d draws from n items of which t are marked."""
    low=max(0,d+t-n)
    high=min(t,d)
    values=tuple(range(low,high+1))
    masses=tuple(comb(t,x)*comb(n-t,d-x) for x in values)
    cdf=(0,)+tuple(itertools.accumulate(masses))
    if cdf[-1]!=comb(n,d):raise ArithmeticError('placement total')
    return values,masses,cdf

def compare(a,b,errors,shared):
    """Remainder on the right minus remainder on the left.

    An allocation is the tuple (certain rows, boundary rows, quota in the
    boundary). The sign check integrates the second count by a prefix sum.
    No simulation or enumeration of individual ranks is needed here.
    """
    one,S,d=a
    two,B,D=b
    s,n=len(S),len(B)
    if s>n:
        lo,hi,mu,l,e,g=compare(b,a,errors,shared)
        return -hi,-lo,-mu,g,e,l
    t,u=len(S&errors),len(B&errors)
    base=len(errors-two)-len(errors-one)
    mean=Q(base)+Q(d*t,s)-Q(D*u,n)
    below=equal=total=0
    smallest,largest=n+s+abs(base),-n-s-abs(base)
    def extend(factor,vals,counts,sign,dist):
        nonlocal below,equal,total,smallest,largest
        y,_,pref=dist
        for x,count in zip(vals,counts):
            pivot=base+sign*x
            weight=factor*count
            l,r=bisect_left(y,pivot),bisect_right(y,pivot)
            below+=weight*(pref[-1]-pref[r])
            equal+=weight*(pref[r]-pref[l])
            total+=weight*pref[-1]
            smallest=min(smallest,pivot-y[-1])
            largest=max(largest,pivot-y[0])
    if not shared or not S&B:
        x,c,_=marked(s,t,d)
        extend(1,x,c,1,marked(n,u,D))
        denom=comb(s,d)*comb(n,D)
    else:
        if not S<=B:raise ArithmeticError('non-nested sets')
        # j small-set rows are in the prefix selected from the larger set.
        # Only the |j-d| intervening small-set ranks can affect the difference.
        # Count positions for t marked rows and draw the rest outside S.
        for j in range(max(0,D+s-n),min(s,D)+1):
            width=abs(j-d)
            x=range(max(0,t+width-s),min(width,t)+1)
            weights=[comb(width,v)*comb(s-width,t-v) for v in x]
            extend(comb(s,j),x,weights,1 if d>=j else -1,marked(n-s,u-t,D-j))
        denom=comb(s,t)*comb(n,D)
    if total!=denom or not smallest<=mean<=largest or below+equal>total:
        raise ArithmeticError('sign support or total')
    return smallest,largest,mean,Q(below,total),Q(equal,total),Q(total-below-equal,total)

def enumerate_toy():
    """Independent check against all orders, including reversed orientation."""
    n=5
    rows=frozenset(range(n))
    designs=[(set(),{0,1},1),(set(),{2,3,4},1),(set(),{0,1,2},1),
             ({4},{0,1},1),(set(),set(rows),2),(set(),{0,1,2,3},2),({4},{0,1},2),(set(),set(rows),3)]
    orders=list(itertools.permutations(range(n)))
    def chosen(triple,ranks):
        lock,s,d=triple
        return lock|set([i for i in ranks if i in s][:d])
    choice=[[chosen(g,r) for r in orders] for g in designs]
    checked=0
    for ia,ib in itertools.product(range(len(designs)),repeat=2):
        a,b=designs[ia],designs[ib]
        if len(a[0])+a[2]!=len(b[0])+b[2] or not (a[1].isdisjoint(b[1]) or a[1]<=b[1] or b[1]<=a[1]):continue
        for mask in range(1<<n):
            err={i for i in range(n) if mask&(1<<i)}
            left=[len(err-s) for s in choice[ia]];right=[len(err-s) for s in choice[ib]]
            for share in [False,True]:
                if share:ref=Counter(y-x for x,y in zip(left,right))
                else:
                    ref=Counter()
                    for x,c in Counter(left).items():
                        for y,h in Counter(right).items():ref[y-x]+=c*h
                k=sum(ref.values())
                ep=[Q(sum(v for z,v in ref.items() if (z>0)-(z<0)==i),k) for i in [-1,0,1]]
                expected=(min(ref),max(ref),Q(sum(x*c for x,c in ref.items()),k),*ep)
                if expected!=compare(a,b,err,share):raise AssertionError('toy discrepancy')
                checked+=1
    return checked
if __name__=='__main__':print('placement checks',enumerate_toy())
