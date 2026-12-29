"""EXP12. Integer partial identification for one fixed, binary truth stratum."""
from fractions import Fraction
from functools import lru_cache

def need(ok,msg):
    if not ok: raise ValueError(msg)

def bounds(n,a,b):
    need(all(type(v) is int for v in (n,a,b)) and 0<=a<=n and 0<=b<=n,'invalid margins')
    return _bounds(n,a,b)

@lru_cache(maxsize=16384)
def _bounds(n,a,b):
    lo,hi=max(0,b-a),min(b,n-a)
    return (lo,hi,a-b+lo,a-b+hi,b-hi,b-lo,n-a-hi,n-a-lo,abs(a-b),min(a+b,2*n-a-b))

def states(n,a,b):
    lo,hi=bounds(n,a,b)[:2]
    return [(i,a-b+i,b-i,n-a-i,2*i+a-b) for i in range(lo,hi+1)]

def classify(n,lo,hi,obs,rate):
    need(all(type(v) is int for v in (n,lo,hi,obs)) and 0<=lo<=obs<=hi<=n,'invalid range')
    need(isinstance(rate,(str,Fraction)),'exact rates only')
    r=Fraction(rate)
    need(0<=r<=1,'invalid rate')
    if n==0:return None,'NA','NA'
    k=n*r.numerator//r.denominator
    return k,('meets' if hi<=k else 'exceeds' if lo>k else 'unresolved'),('meets' if obs<=k else 'exceeds')

def validate_unit(keys,truth,sites):
    need(len(keys)==len(truth)==len(sites)>0 and len(set(keys))==len(keys),'keys missing or duplicated')
    need(all(isinstance(x,str) and x.strip() for x in (*keys,*sites)),'blank keys or sites')
    need(all(type(y) is int and y in (0,1) for y in truth),'invalid truth')
    return dict(zip(keys,zip(truth,sites)))

def match_units(u,v):
    need(u==v and bool(u),'unequal cohort, labels or sites')
