"""Integer score/weight oracle and conditional hypergeometric sign probabilities.
No dependency on the package, product adapters or input datasets.
"""
from fractions import Fraction as Q
from math import comb, gcd
from functools import lru_cache
from collections import Counter
from dataclasses import dataclass
if not __debug__:raise RuntimeError('Use unoptimized Python')

def scale(text):
    # The string-to-integer path does not use Decimal or binary float.
    values=[Q(t) for t in text]
    assert values and all(0<=x<=1 for x in values)
    base=10**6
    for v in values:
        while base%v.denominator:
            base*=10
            if base>10**4096:raise ValueError('Not finite decimal')
    return base,tuple(int(v*base) for v in values)

def rounding(x,base,places):
    if places=='raw':return x
    u=base//(10**places)
    assert u>0 and u*10**places==base
    def half_even(s):
        j,r=divmod(s,u)
        return (j+int(2*r>u or 2*r==u and j%2))*u
    return tuple(half_even(v)for v in x)

def errors(x,base,y):
    dec=tuple(int(2*v>=base)for v in x)
    assert len(y)==len(x)and set(y)<={0,1}
    return dec,dict(fn=frozenset(i for i,v in enumerate(y)if v and not dec[i]),
                    fp=frozenset(i for i,v in enumerate(y)if not v and dec[i]))

def priorities(x,base,rule):
    if rule=='Random':return [(0,i)for i in range(len(x))]
    if rule=='Closest':return sorted((abs(2*s-base),i)for i,s in enumerate(x))
    if rule=='Highest':return sorted((-s,i)for i,s in enumerate(x))
    assert rule=='Highest-below'
    return sorted((-s,i)for i,s in enumerate(x)if 2*s<base)

@dataclass(frozen=True)
class A:
    k:int
    candidates:int
    strict:int
    m:int
    d:int
    num:tuple
    den:int
    group:frozenset
    @property
    def ok(self):return self.candidates>=self.k
    @property
    def draw(self):return self.d if self.group else 0

def allot(order,n,pct,random=False):
    k=(n*pct+50)//100;c=len(order)
    assert 0<=k<=n
    if c<k:return A(k,c,0,0,0,(),0,frozenset())
    if k==0 or (random and k==n):return A(k,c,k,0,0,(int(k!=0),)*n,1,frozenset())
    cut=order[k-1][0];before=[];edge=[]
    for v,i in order:
        if v<cut:before.append(i)
        elif v==cut:edge.append(i)
        else:break
    strict=len(before);m=len(edge);d=k-strict
    den=m//gcd(m,d);num=[0]*n
    for i in before:num[i]=den
    for i in edge:num[i]=d*den//m
    assert sum(num)==k*den and 0<d<=m
    return A(k,c,strict,m,d,tuple(num),den,frozenset(edge)if m>d else frozenset())

def remaining(a,err):
    assert a.ok
    e=sum(a.num[i]!=a.den for i in err)
    t=len(a.group&err)
    avg=Q(len(err)*a.den-sum(a.num[i]for i in err),a.den)
    assert avg==e-Q(a.draw*t,len(a.group)or 1)
    return (e-min(a.draw,t),avg,e-max(0,a.draw-len(a.group)+t),e)

def effect(raw,new,err0,err1):
    assert raw.ok and new.ok and raw.k==new.k
    dif=[b*raw.den-a*new.den for a,b in zip(raw.num,new.num,strict=True)]
    assert sum(dif)==0
    den=raw.den*new.den
    result=dict(weight_changes=len(dif)-dif.count(0),mass=Q(sum(map(abs,dif)),2*den))
    for key in ('fn','fp'):
        y0=remaining(raw,err0[key])[1];y1=remaining(new,err1[key])[1]
        fixed=remaining(raw,err1[key])[1]
        assert y1-fixed==Q(-sum(dif[i]for i in err1[key]),den)
        result[key+'_delta']=y1-y0
        result[key+'_decision']=fixed-y0
        result[key+'_weight']=y1-fixed
    return result

def direction(x,y):
    if x is None or y is None:return 'unavailable'
    if x*y<0:return 'reversed'
    if x==y==0:return 'tied_both'
    if x==0:return 'tie_broken'
    if y==0:return 'became_tied'
    return 'same_sign'

@lru_cache(maxsize=4096)
def hyper(n,e,d):
    assert 0<=d<=n and 0<=e<=n
    m=tuple((i,comb(e,i)*comb(n-e,d-i)) for i in range(max(0,e+d-n),min(e,d)+1))
    total=comb(n,d)
    assert sum(a for _,a in m)==total
    return m,total

def signprob(l,r,err,mode):
    """Distribution of remaining count R minus L under uniform permutations.
    The canonical tied sets are disjoint or nested. Condition on the number
    of smaller-set items among the larger-set selections. Only the segment
    between that count and the small quota fails to cancel within the subset.
    """
    assert mode in ('shared_rank','independent')and l.ok and r.ok
    left=remaining(l,err);right=remaining(r,err)
    offset=right[3]-left[3];avg=right[1]-left[1]
    def draw(g,d):return hyper(len(g),len(g&err),d)
    dist=Counter()
    def mix(a,b,sa,sb,prob):
        x,nx=a;y,ny=b
        joint=Counter()
        for i,p in x:
            for j,q in y:joint[offset+sa*i+sb*j]+=p*q
        for v,u in joint.items():dist[v]+=prob*Q(u,nx*ny)
    if mode=='independent'or l.group.isdisjoint(r.group):
        mix(draw(l.group,l.draw),draw(r.group,r.draw),1,-1,Q(1))
    else:
        big,small,s=(l,r,1)if l.group>=r.group else (r,l,-1)
        assert small.group<=big.group
        outer=big.group-small.group
        overlap,den=hyper(len(big.group),len(small.group),big.draw)
        for i,n in overlap:
            diff=i-small.draw
            mix(draw(outer,big.draw-i),draw(small.group,abs(diff)),s,s if diff>=0 else -s,Q(n,den))
    assert sum(dist.values())==1 and sum(v*p for v,p in dist.items())==avg
    lt=sum((p for v,p in dist.items()if v<0),Q(0));eq=dist.get(0,Q(0));gt=1-lt-eq
    return dict(minimum=min(dist),mean=avg,maximum=max(dist),lt=lt,eq=eq,gt=gt,
                reversal=lt if avg>0 else gt if avg<0 else None)
