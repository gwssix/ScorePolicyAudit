# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Recount the examples with no package or reproduction-kit imports.

The arithmetic below counts pairs of selected-error totals before subtraction.
It never exports a participant row, score or identifier. Use Python 3.11+.
"""
import argparse, bz2, csv, hashlib, io, itertools, json, math, struct, zipfile, zlib
from collections import Counter,defaultdict
from decimal import Decimal,localcontext
from fractions import Fraction as F
from pathlib import Path
from functools import lru_cache
from math import comb

def require(ok,reason):
    if not ok:raise ValueError(reason)

def unpack(raw):
    def fetch(name,digest):
        file=raw/name
        require(not file.is_symlink() and file.is_file() and file.stat().st_size<27000000,"input type")
        content=file.read_bytes()
        require(hashlib.sha256(content).hexdigest()==digest,"input checksum")
        return content
    z=fetch("Zenodo_Deposit.zip","e88dae0567cf204b5a164152a8a19c419ed7fb1bf89297dc5c5ad7bd1a9357f2")
    with zipfile.ZipFile(io.BytesIO(z)) as arc:
        csvdata=arc.read("predictions/oof_strict.csv").decode("utf-8-sig")
    items=list(csv.DictReader(io.StringIO(csvdata)))
    require(len(set(x["subject_id"] for x in items))==len(items)==871,"participant coverage")
    sites=sorted(set(t["site"] for t in items))
    require(len(sites)==17,"site count")
    panels={}
    for mdl in ("svm","gnn"):
        for j,site in enumerate([None]+sites):
            panels[mdl,j]=[(float(r[mdl]),int(r["label"])) for r in items if not j or r["site"]==site]
    # Primitive XDR vectors from the three hash-pinned files only.
    u=bz2.decompress(fetch("two_class_example.rda","231529649b2cfb71aec17ee7b1d16679ae685ad97bb805394a08cce0cbd89086"))
    require(u.startswith(b"RDX2\nX\n") and len(u)==12445,"yardstick layout")
    def vector(b,field,size,kind,occurrence):
        mark=struct.pack(">ii",field,size)
        offsets=[p for p in range(len(b)-7) if b[p:p+8]==mark]
        return struct.unpack_from(f">{size}{kind}",b,offsets[occurrence]+8)
    y=vector(u,781,500,'i',0);sc=vector(u,14,500,'d',0)
    require(set(y)=={1,2} and all(0<=p<=1 for p in sc),"two class")
    panels["two",0]=[(v,int(i==1))for i,v in zip(y,sc)]
    u=zlib.decompress(fetch("aSAH.RData","245b3fa7d237660842051507e4e0ae9d12da29aeb80ae68e6cbcd45d9442d6d7"),31)
    require(u.startswith(b"RDX2\nX\n")and len(u)==5213,"aSAH layout")
    # Header positions are checked before unpacking the two factor arrays.
    require(all(u[j:j+8]==struct.pack(">ii",781,113)for j in (644,2174)),"aSAH fields")
    y=struct.unpack_from(">113i",u,652);grade=struct.unpack_from(">113i",u,2182)
    require(set(y)=={1,2}and set(grade)==set(range(1,6)),"grade and outcome")
    panels["ordinal",0]=[((g-1)/4,int(out==2)) for g,out in zip(grade,y)]
    return panels

def slots(data,rule,k):
    groups=defaultdict(set)
    for i,(s,y) in enumerate(data):
        if rule=="Highest-below" and s>=.5:continue
        order=0 if rule in ("Random","None") else abs(s-.5) if rule=="Closest" else -s
        groups[order].add(i)
    n=sum(map(len,groups.values()))
    selected=set()
    if k==0 or n<k:return n,selected,set(),0
    for priority in sorted(groups):
        rank=groups[priority]
        if len(selected)+len(rank)>=k:
            return n,selected,rank,k-len(selected)
        selected.update(rank)
    raise AssertionError("rank")

def inspect_panel(data,rule,k):
    y={i for i,(s,a) in enumerate(data)if a}
    positive={i for i,(s,a) in enumerate(data)if s>=.5}
    n=len(data); P=len(y)
    a,locked,tie,d=slots(data,rule,k)
    ans=dict(n=n,p=P,k=k,available=a>=k,candidates=a,strict=len(locked),m=len(tie),d=d,
             fn=len(y-positive),fp=len(positive-y),tp=len(positive&y),tn=n-len(positive|y))
    if a>=k:
        def total(affected):
            return len(affected&locked)+(F(d*len(affected&tie),len(tie)) if tie else 0)
        for key,g in (("fp",positive-y),("fn",y-positive)):
            ans["remaining_"+key]=len(g)-total(g)
            ans[key+"_min"]=len(g-locked)-min(d,len(tie&g))
            ans[key+"_max"]=len(g-locked)-max(0,d-len(tie-g))
        ans.update(coverage=F(n-k,n),mpr=ans["remaining_fn"]/F(P) if P else None,
                   wpf=total(y)/F(P) if P else None,fp_per_1000=ans["remaining_fp"]*F(1000,n))
    return ans

@lru_cache(None)
def hits(n,t,d):
    # Counts of placements of t marked positions among two segments of length d and n-d.
    return {h: F(comb(d,h)*comb(n-d,t-h),comb(n,t)) for h in range(max(0,t-n+d),min(t,d)+1)}

def selected_pair(S,d,B,D,err,shared):
    # Return the joint law of marked rows selected from two boundary sets.
    s,b=len(S),len(B)
    t,T=len(S&err),len(B&err)
    if not shared or not S&B:
        return {(x,y):p*q for x,p in hits(s,t,d).items()for y,q in hits(b,T,D).items()}
    if s>b:
        return {(x,y):p for (y,x),p in selected_pair(B,D,S,d,err,True).items()}
    require(S<=B,"non-nested overlap")
    out=defaultdict(F)
    for j,p in hits(b,s,D).items():
        # Place small-set marks in three consecutive segments. Track the full pair of counts.
        lo=min(j,d);hi=max(j,d)
        for a in range(max(0,t+lo-s),min(t,lo)+1):
            for middle in range(max(0,t-a+hi-s),min(t-a,hi-lo)+1):
                p1=F(comb(lo,a)*comb(hi-lo,middle)*comb(s-hi,t-a-middle),comb(s,t))
                nx=a+middle*(d>j)
                ny=a+middle*(j>d)
                for extra,r in hits(b-s,T-t,D-j).items():
                    out[nx,ny+extra]+=p*p1*r
    return out

def joint(data,rule1,rule2,k,shared):
    err={i for i,(v,y) in enumerate(data)if v>=.5 and not y}
    _,one,S,d=slots(data,rule1,k)
    _,two,B,D=slots(data,rule2,k)
    base_l,base_r=len(err-one),len(err-two)
    pairs=selected_pair(S,d,B,D,err,shared)
    law=defaultdict(F)
    for (x,y),p in pairs.items():
        law[(base_r-y)-(base_l-x)]+=p
    require(sum(law.values())==1,"normalization")
    mean=sum(k*p for k,p in law.items())
    lt=sum((p for k,p in law.items() if k<0),F())
    gt=sum((p for k,p in law.items() if k>0),F())
    return dict(min=min(law),max=max(law),mean_fraction=mean,lt=lt,eq=law.get(0,F()),gt=gt,
                reversal=(lt if mean>0 else gt if mean<0 else None))

def dec(f):
    with localcontext() as ctx:
        ctx.prec=52
        return Decimal(f.numerator)/Decimal(f.denominator)

def recount(raw,tables):
    panels=unpack(raw)
    def rows(name):
        with (tables/(name+".csv")).open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))
    error=defaultdict(F);counts=Counter()
    def test(what,a,b):
        counts[what]+=1
        if a is None:require(b=="",what+" missing")
        elif isinstance(a,bool):require(str(a)==b,what+" status")
        elif type(a)==int:require(F(b)==F(a),what+" integer")
        else:
            er=abs(F(a)-F(b))
            error[what]=max(error[what],er)
            require(er<=F(1,10**12),what+" tolerance")
    panel=rows('panels')
    require(len(panel)==len({(q['model'],q['panel'],q['rule'])for q in panel})==185,"panel grid")
    for q in panel:
        data=panels[q['model'],int(q['panel'])]
        k=(len(data)+2)//5 if q['rule']!='None' else 0
        u=inspect_panel(data,q['rule'],k)
        for key in set(q)-{'model','rule','panel'}:test('panel_fields',u.get(key),q[key])
    f2=rows('figure2')
    false_sets=[]
    for key in ("svm","gnn"):
        data=panels[key,0]
        fn={i for i,(s,y) in enumerate(data) if s<.5 and y}
        fp={i for i,(s,y) in enumerate(data) if s>=.5 and not y}
        false_sets.append((fn,fp,fn|fp))
    for i,(l,r) in enumerate(zip(*false_sets)):
        for k,n in zip(("svm","gnn","common","resolved","introduced","changed","net"),
                       (len(l),len(r),len(l&r),len(l-r),len(r-l),len(l^r),len(r)-len(l))):
            test("paired_errors",n,f2[i][k])
    for q in rows("svm_contributions"):
        data=panels["svm",0];N=len(data);k=int(q['k'])
        _,ones,edge,remain=slots(data,"Closest",k)
        vals=[F(k,N)-(1 if i in ones else F(remain,len(edge)) if i in edge else 0)
              for i in false_sets[0][int(q["error"]=="FP")]]
        for name,value in {"increased_rows":sum(x>0 for x in vals),"decreased_rows":sum(x<0 for x in vals),
              "decrease":-sum((x for x in vals if x<0),F()),"increase":sum((x for x in vals if x>0),F()),
              "net_closest_minus_random":sum(vals,F())}.items():
            test("offsets",value,q[name])
    anchors={}; laws=[]
    for name in ("probabilities","ordinal_both","five_rows"):
        for q in rows(name):
            k=int(q["k"]);model=q.get("model","ordinal" if name=="ordinal_both" else "toy")
            site=int(q.get("panel",0));shared=q['coupling']=="shared_rank"
            data=panels[model,site] if model!="toy" else [(.9,0),(.9,1),(.8,0),(.1,0),(.1,0)]
            got=joint(data,q['left'],q['right'],k,shared)
            for field,val in got.items():
                test('sign_law',val,q[field])
            if not site and ((name=="probabilities" and (model,k)in {('svm',9),('ordinal',23)}) or name=="five_rows"):
                anchors[model+"_"+q["coupling"]]=got['lt']
            if name=="ordinal_both"and k==28:
                laws.append(dict(coupling=q["coupling"],**{key:str(val)for key,val in got.items()}))
            counts[name]+=1
    for mdl,ref in {"toy":[".10",".20"],"svm":[".011725829141",".012432398630"],"ordinal":[".005131654005",".032342201034"]}.items():
        for suffix,expected in zip(["shared_rank","independent"],ref):
            test("work_order",anchors[mdl+"_"+suffix],expected)
    # Unconditional permutation enumeration for the five-row fixture.
    orders=list(itertools.permutations(range(5)))
    dist=Counter()
    for x in orders:
        mark=int(next(i for i in x if i in (0,1))==0)
        dist["shared",mark-int(x[0] in (0,2))]+=1
        for y in orders:dist["independent",mark-int(y[0] in (0,2))]+=1
    for tag,n in (("shared",120),("independent",14400)):
        require(sum(dist[tag,h]for h in (-1,0,1))==n,"5 rows")
        require(F(dist[tag,-1],n)==anchors["toy_"+("shared_rank"if tag=="shared"else tag)],"5-row mismatch")
    require([counts[x] for x in ("probabilities","ordinal_both","five_rows")]==[1320,20,2],"probability inventory")
    return dict(checked=counts,max_difference={k:str(dec(x))for k,x in error.items()},
        thresholds={k:str(dec(x)) for k,x in anchors.items()},equal_means=laws,
        permutations={v:[dist[v,h]for h in (-1,0,1)]for v in ('shared','independent')},
        implementation="Independent placement counts for pairs of error totals, no package imports. Fixed data only.")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--raw",type=Path,default=Path("../raw"))
    parser.add_argument("--results",type=Path,default=Path("../results/tables"))
    args=parser.parse_args()
    print(json.dumps(recount(args.raw,args.results),sort_keys=True,indent=2))

