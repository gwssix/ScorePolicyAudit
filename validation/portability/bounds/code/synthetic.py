"""Guard the independent sample-space oracle before comparing formulas."""
from pathlib import Path
import json, csv, io, math, itertools, hashlib, sys
from oracle import enumerate_all

def save(p,obj):
    p.write_bytes((json.dumps(obj,indent=2,sort_keys=True,ensure_ascii=False)+'\n').encode())

def write(p,rows):
    it=iter(rows);first=next(it);buf=io.StringIO()
    w=csv.DictWriter(buf,fieldnames=list(first),lineterminator='\n')
    w.writeheader();w.writerow(first)
    for row in it:
        assert row.keys()==first.keys()
        w.writerow(row)
    p.write_bytes(buf.getvalue().encode())

def run_oracle(d):
    o=enumerate_all()
    assert len(o)==sum((n+1)**2 for n in range(9))
    witnesses=[(0,0,0,0,0,0,0,0),(2,1,1,0,0,1,1,0),(2,1,1,1,1,0,0,2),
        (4,3,2,1,2,1,0,3),(3,0,3,3,0,0,0,3),(3,3,0,0,3,0,0,3),(2,2,2,0,0,2,0,0)]
    for n,a,b,*state in witnesses:
        assert o[n,a,b][tuple(state)]>0
    out=[]
    for (n,a,b),obs in sorted(o.items()):
        assert sum(obs.values())==math.comb(n,a)*math.comb(n,b)
        for (i,r,c,t,ch),k in sorted(obs.items()):
            out.append(dict(n=n,a=a,b=b,I=i,R=r,C=c,T=t,D=ch,multiplicity=k))
    write(d/'oracle.csv',out)
    save(d/'oracle.json',dict(witnesses=len(witnesses),margin_groups=len(o),distinct_states=len(out),
        valid_pairs=sum(x['multiplicity'] for x in out),by_n=[sum(x['multiplicity']for x in out if x['n']==n)for n in range(9)]))
    return o
