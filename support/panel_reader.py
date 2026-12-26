# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Read only the two fixed public distributions. No previous exports, R objects or package imports."""
from __future__ import annotations
import bz2,csv,hashlib,io,json,math,struct,zipfile
from pathlib import Path
from typing import NamedTuple

ARCHIVE="Zenodo_Deposit.zip"
RFILE="two_class_example.rda"
MEMBER="predictions/oof_strict.csv"
PUBLIC={ARCHIVE:(26350685,"e88dae0567cf204b5a164152a8a19c419ed7fb1bf89297dc5c5ad7bd1a9357f2"),
        RFILE:(8531,"231529649b2cfb71aec17ee7b1d16679ae685ad97bb805394a08cce0cbd89086")}
INNER="53222a6baecd99d9e4f9fb0500100d88a9e27ad98ddb1068e06fe3d7100e5113"
AB_FIELDS=["subject_id","site","label","gnn","svm","rf","lr","pheno","fusion_svm+pheno","fusion_gnn+svm+pheno"]
TWO_FIELDS=["truth","Class1","Class2","predicted"]
CATEGORIES=("Class1","Class2")
MODEL=("svm","gnn","two")
POLICIES=("None","Random","Closest","Highest","Highest-below")
TABLE_FIELDS=("panel","k","correct","ties_at_cutoff","random_mpr_pct","closest_mpr_pct","random_fp_per_1000","closest_fp_per_1000")
LABELS={"svm":"SVM","gnn":"GNN","two":"Two-Class"}

class Mismatch(RuntimeError):
    """Constant exception messages only. Original data values must never enter the log."""

def require(condition,reason):
    if not condition:raise Mismatch(reason)
def hashbytes(data):return hashlib.sha256(data).hexdigest()
def filehash(path):
    with path.open("rb")as f:return hashlib.file_digest(f,"sha256").hexdigest()
def encode(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def fingerprint(tree):
    return hashbytes(json.dumps(sorted(tree.items()),ensure_ascii=False,separators=(",",":")).encode())
def csvdata(fields,rows):
    f=io.StringIO(newline="")
    out=csv.writer(f,lineterminator="\r\n")
    out.writerow(fields);out.writerows(rows)
    return f.getvalue().encode("utf-8")
def parse_table(raw,fields,n=None):
    with io.StringIO(raw.decode("utf-8-sig"),newline="")as f:
        reader=csv.reader(f,strict=True)
        require(next(reader,[])==list(fields),"CSV heading")
        result=[]
        for item in reader:
            require(len(item)==len(fields),"CSV width")
            result.append(dict(zip(fields,item,strict=True)))
    require(n is None or len(result)==n,"CSV row count")
    return result
class Observation(NamedTuple):
    key:str
    site:str
    score:str
    truth:int

def public_bytes(src,name):
    size,sha=PUBLIC[name]
    entry=src/name
    require(entry.is_file()and not entry.is_symlink() and entry.resolve().parent==src.resolve(),"source location")
    require(entry.stat().st_size==size,"source size")
    with entry.open("rb")as f:data=f.read(size+1)
    require(len(data)==size and hashbytes(data)==sha,"source digest")
    return data

def strict_export(archive):
    # Use a single member stream, without extracting the deposit to the filesystem.
    with zipfile.ZipFile(io.BytesIO(archive),"r")as z:
        found=[x for x in z.infolist()if x.filename==MEMBER]
        require(len(found)==1 and not found[0].is_dir(),"unique strict prediction table")
        info=found[0]
        require(info.file_size==128285 and not(info.flag_bits&1),"member envelope")
        with z.open(info)as f:raw=f.read(info.file_size+1)
    require(len(raw)==128285 and hashbytes(raw)==INNER,"strict table digest")
    return raw

def read_abide(data):
    rows=parse_table(data,AB_FIELDS,871)
    keys=set();sites=set()
    panels={"gnn":[],"svm":[]}
    for r in rows:
        key,site=r["subject_id"],r["site"]
        require(all(v.strip()==v and v and "\x00"not in v for v in r.values()),"strict text cells")
        require(key not in keys,"duplicate observation key")
        keys.add(key);sites.add(site)
        require(r["label"] in ("0","1"),"strict binary outcome")
        for model in panels:
            s=float(r[model]);require(math.isfinite(s) and 0<=s<=1,"invalid ABIDE score")
            panels[model].append(Observation(key,site,r[model],int(r["label"])))
    require(len(sites)==17 and len(keys)==871 and sum(x.truth for x in panels["svm"])==403,"ABIDE cohort")
    return panels

def numeric_vectors(raw):
    """A bounded, exact-layout RDX2 reader. Only four primitive payloads are decoded."""
    decoder=bz2.BZ2Decompressor()
    buf=decoder.decompress(raw,max_length=12446)
    require(decoder.eof and not decoder.unused_data and len(buf)==12445,"RDX2 compression")
    stream=io.BytesIO(buf)
    def take(literal):
        require(stream.read(len(literal))==literal,"RDX2 schema")
    def ints(*v):take(struct.pack(">"+"i"*len(v),*v))
    def name(s):
        b=s.encode("ascii");ints(0x40009,len(b));take(b)
    def attribute(label):
        ints(0x402)
        if isinstance(label,int):ints(label)
        else:ints(1);name(label)
    def vector_strings(values):
        ints(16,len(values))
        for field in values:name(field)
    def values(t):
        is_real=t=="d"
        ints(14 if is_real else 0x30d,500)
        fmt=struct.Struct(">500"+t)
        return fmt.unpack(stream.read(fmt.size))
    take(b"RDX2\nX\n");ints(2,0x030303,0x020300)
    attribute("two_class_example");ints(0x313,4)
    truth=values("i")
    attribute("levels");vector_strings(CATEGORIES);attribute("class");vector_strings(["factor"]);ints(254)
    first=values("d");other=values("d");calls=values("i")
    attribute(0x2ff);vector_strings(CATEGORIES);attribute(0x3ff);vector_strings(["factor"]);ints(254)
    attribute("names");vector_strings(TWO_FIELDS)
    attribute("row.names");ints(13,2,-(2**31),-500)
    attribute(0x3ff);vector_strings(["data.frame"]);ints(254,254)
    require(not stream.read(1),"RDX2 trailing fields")
    require(set(truth)==set(calls)=={1,2} and all(math.isfinite(q) and 0<=q<=1 for q in first+other),"RDX2 class domain")
    require(all(abs(a+b-1)<=1e-12 for a,b in zip(first,other,strict=True)),"noncomplementary probabilities")
    return truth,first,other,calls

def read_two(data):
    values=numeric_vectors(data)
    rec=[];saved={};export=[]
    for j,(t,p,q,h) in enumerate(zip(*values,strict=True),1):
        key=str(j).zfill(6)
        rec.append(Observation(key,"all",repr(p),int(t==1)))
        saved[key]=int(h==1)
        export.append([CATEGORIES[t-1],repr(p),repr(q),CATEGORIES[h-1]])
    raw=csvdata(TWO_FIELDS,export)
    reread=parse_table(raw,TWO_FIELDS,500)
    require(all((r["truth"],float(r["Class1"]).hex(),float(r["Class2"]).hex(),r["predicted"])==
                (CATEGORIES[t-1],p.hex(),q.hex(),CATEGORIES[h-1])
          for r,(t,p,q,h) in zip(reread,zip(*values,strict=True),strict=True)),"lossless RDA export")
    return rec,saved,raw

def metadata(model,site):
    common=dict(precision="binary64",scale="probability",split="external")
    if model=="two":
        require(site is None,"unexpected site for Two-Class")
        return dict(common,task="two-class",cohort="yardstick-1.5.0",unit="original-file-row",
                    positive_definition="Class1",window="not-applicable",model="undisclosed",
                    checkpoint="not-provided",fold="not-provided",seed="not-provided",transform="Class1")
    require(model in ("svm","gnn"),"unsupported model")
    return dict(common,task="abide-binary",cohort="abide-i-strict-v1",unit="participant",
                positive_definition="label=1",window="cross-sectional",model=model,
                checkpoint="site-models-not-individually-linked",fold="pooled-17-LOSO"if site is None else "LOSO-"+site,
                seed="not-linked-per-subject",transform="published-OOF")

def split(mapping):
    result={}
    for model in MODEL:
        data=mapping[model]
        sites=[]if model=="two"else sorted(set(v.site for v in data))
        result[model,0]=data
        if model=="two":continue
        observed=set()
        for j,site in enumerate(sites,1):
            group=[v for v in data if v.site==site]
            ids={v.key for v in group}
            require(ids.isdisjoint(observed)and len(group)==len(ids)>0,"site partition")
            observed.update(ids)
            result[model,j]=group
        require(len(sites)==17 and observed=={v.key for v in data},"exhaustive partitions")
    for j in range(18):
        identity=lambda m:[(v.key,v.site,v.truth)for v in result[m,j]]
        require(identity("svm")==identity("gnn"),"ABIDE site or label mismatch")
    require(len(result)==37,"panel inventory")
    return result
