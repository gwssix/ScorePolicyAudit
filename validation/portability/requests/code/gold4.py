"""Independent answer construction. No audited package, pandas or saved results are used."""
from fractions import Fraction
import math,random,hashlib,json
def key(i):return f'{i:05d}'
def population(n,seed,j=1):
    # Scores are quarter steps, so ordering and equality of distances at .50 are exact.
    def col(m):
        g=random.Random(seed*131+m)
        return [25*g.randrange(5)for _ in range(n)]
    g=random.Random(seed)
    labels=[g.getrandbits(1)for _ in range(n)]
    a,b=col(0),col(j)
    return [(key(i),x,z,t)for i,(x,z,t) in enumerate(zip(a,b,labels,strict=True))]
def swap(seq):
    seen={}
    for k,a,b,t in seq:
        ix=(a>=50,t,b>=50);other=(a>=50,t,b<50)
        if other in seen:return (seen[other],k)
        seen[ix]=k
    raise ValueError('no exchangeable synthetic pair')
def answer(seq):
    sets=[[],[],[],[]];old=new=0
    for k,a,b,t in seq:
        x=a>=50;y=b>=50
        old+=x!=t;new+=y!=t
        if y!=x:
            if t:sets[0 if x else 1].append(k)
            else:sets[3 if x else 2].append(k)
    return sets,[old,new,len(sets[0])+len(sets[2]),len(sets[1])+len(sets[3])]
def hold(seq,rule,rate):
    assert rule in ['random','closest']
    n=len(seq);k=int(Fraction(rate)*n+Fraction(1,2))
    buckets={}
    for q,_,s,t in seq:
        d=0 if rule=='random' else abs(s-50)
        buckets.setdefault(d,[]).append(q)
    left=k;weights={}
    for d,items in sorted(buckets.items()):
        f=Fraction(min(left,len(items)),len(items));left-=min(left,len(items))
        for q in items:weights[q]=f
    assert left==0 and sum(weights.values())==k
    def stats(t):
        errors={q for q,_,v,y in seq if y==t and (v>=50)!=t}
        guaranteed=sum(weights[q]==0 for q in errors)
        partial={q for q in weights if 0<weights[q]<1}
        removed=sum(weights[q]for q in partial)
        c=len(partial & errors)
        return (guaranteed+max(0,c-removed),sum(1-weights[q]for q in errors),guaranteed+min(c,len(partial)-removed))
    return k,weights,stats(1),stats(0)
def compare_hold(obs,want):
    k,w,a,b=obs;l,x,u,v=want
    assert k==l and w.keys()==x.keys()
    dw=max(abs(w[q]-float(x[q])) for q in x)
    de=max(abs(l1-float(l2))for l1,l2 in zip((*a,*b),(*u,*v),strict=True))
    assert dw<=1e-12 and de<=1e-10 and a[0]==u[0]and a[2]==u[2]and b[0]==v[0]and b[2]==v[2]
    return dw,de
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()
def stream(cfg):
    prng=random.Random(cfg['schedule_seed']);counts={}
    for batch in range(50):
        names=cfg['profiles'][:];prng.shuffle(names)
        for name in names:
            count=counts.get(name,0);counts[name]=count+1
            if name=='add':arg=3+count
            elif name=='cut':arg=cfg['cutoffs'][count%len(cfg['cutoffs'])]
            elif name in ('closest','random'):arg=cfg['budget'][count%len(cfg['budget'])]
            else:arg=None
            yield name,arg
def scorebook(cfg,n,seed,quick=False):
    one=population(n,seed);two=population(n,seed,2)
    combined=[(k,b,q,t)for (k,a,b,t),(u,v,q,y)in zip(one,two,strict=True)]
    def calc(name,arg):
        if name=='history':return answer(one)
        if name=='pair':return answer(combined)[0]
        if name=='add':return answer(population(n,seed,arg))
        if name=='cut':return [k for k,_,s,t in one if s>=arg]
        return hold(one,name,arg)
    return {(name,arg):calc(name,arg)for name,arg in set(list(stream(cfg))[:10 if quick else 500])}
