"""Conservative paired equivalence through directional discordance indicators.
No fitted model, asymptotics, or continuity corrections."""
from math import comb,log,lgamma,exp,fsum,log1p
from fractions import Fraction
N=1371
SIZES=(32,128,512)
STATES=('intact','reorder_after_save','score_exchange_after_save','stored_count_change','input_missing')
DELTA=.01
ALPHA=.05
def tail(n,k,p):
    if k<0:return 0.
    if k>=n or p==0:return 1.
    if p==1:return 0.
    return min(1.,fsum(exp(lgamma(n+1)-lgamma(n-i+1)-lgamma(i+1)+i*log(p)+(n-i)*log1p(-p))for i in range(k+1)))
def prob(n,k,d):
    if k<0:return Fraction(0,1)
    return Fraction(sum(comb(n,i)*(d-1)**(n-i)for i in range(k+1)),d**n)
def upper(n,k,a=ALPHA/3):
    if k==n:return 1.
    if k==0:return 1-a**(1/n)
    lo=0.;hi=1.
    for _ in range(64):
        mid=(lo+hi)/2
        if tail(n,k,mid)<a:hi=mid
        else:lo=mid
    return hi
def limit(n):
    c=-1
    while prob(n,c+1,100)<Fraction(1,60):c+=1
    return c
def sample():
    worst=Fraction(0)
    for n in range(1,N+1):
        k=limit(n)
        pw=prob(n,k,500)
        if pw>=Fraction(29,30):
            assert n==N and k==6
            return dict(n_per_size=n,independent_pairs=3*n,states=5,arms=2,k_max=k,
                null_prob_le_k=float(prob(n,k,100)),null_prob_le_k_plus_1=float(prob(n,k+1,100)),
                single_size_power_floor=float(pw),all_power_floor=float(1-3*(1-pw)),
                previous_best=float(worst),assumed_probability_any_discordance=.002,
                critical_one_sided=.05/3,simultaneous_coverage_at_least=.9,
                margin_pp=1.0,unconditional_target='equal mean over widths and receiving states')
        worst=max(worst,pw)
    raise AssertionError
def analyse(rows):
    keyed={(int(r['n']),int(r['index']),r['state']):(int(r['B6_success']),int(r['B2_success'])) for r in rows}
    assert len(keyed)==len(rows)==N*15
    out=[]
    for n in SIZES:
        plus=minus=both=0;total=0
        for i in range(N):
            v=[a-b for a,b in (keyed[n,i,s] for s in STATES)]
            plus+=1 in v;minus+=-1 in v;both+=1 in v and -1 in v;total+=sum(v)
        upper_hi=upper(N,plus);upper_lo=upper(N,minus)
        pHi=float(prob(N,plus,100));pLo=float(prob(N,minus,100))
        out.append(dict(n=n,pairs=N,trials=N*5,any_B6_only=plus,any_B2_only=minus,both_directions=both,
                discordant_pairs=plus+minus-both,diff_pp=100*total/(5*N),lo_pp=-100*upper_lo,hi_pp=100*upper_hi,
                p_null_plus=pHi,p_null_minus=pLo,critical=ALPHA/3,pass_equivalence=int(max(upper_hi,upper_lo)<DELTA)))
    return out