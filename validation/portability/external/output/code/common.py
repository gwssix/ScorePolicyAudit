"""Fixed EXP13 API. Outputs contain counts, no observation keys or per-observation data."""
from pathlib import Path
from fractions import Fraction
import json,hashlib,math,io,csv,os,sys,itertools,statistics,collections,random,time
from recover import sha,fields,require,csv_bytes,seq
ROOT=Path(__file__).resolve().parents[1]
SEAL='e1e8edc63d0c2541e2de493180852409687e051e3827dd7ba516757e016ac6a3'
ENGINE='8041c2ddeaf4dea5e4189a68e7d940f03fb8cee587475aa7af30f4c19d1b249e'
WHEEL='d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d'
def read_json(p):return json.loads(p.read_bytes())
def read_csv(p):return fields(p.read_bytes())
def out_csv(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write(csv_bytes(x))
def out_json(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb')as f:f.write((json.dumps(x,indent=2,sort_keys=True,allow_nan=False,ensure_ascii=False)+'\n').encode())
def pct(a,b):return format(float(100*Fraction(a,b)),'.12f') if b else 'NA'
def display(v):return format(float(v),'.15g') if v is not None else 'NA'
def lock():
    require(not sys.flags.optimize and sys.version_info[:3]==(3,11,9),'use unoptimized CPython 3.11.9')
    p=ROOT/'checks/selection_lock.json'
    require(sha(p.read_bytes())==SEAL,'eligibility lock')
    ref=read_json(p)
    for k,v in ref['files'].items():require(sha((ROOT/k).read_bytes())==v,'frozen input '+k)
    require(sha((ROOT/'code/bounds.py').read_bytes())==ENGINE,'EXP12 bounds')
    require(ref['wheel_sha256']==WHEEL and ref['sources']==ref['independent_units']==30,'source count')
    return ref
PLAN=read_json(ROOT/'plan.json')
CUTS=tuple(PLAN['thresholds']);RATES=tuple(PLAN['tolerance_rates']);SIM=tuple(PLAN['equivalent_error_pp'])
CLASSES=('FN','FP')
def data():return read_csv(ROOT/'tables/sources.csv')
def models():return read_csv(ROOT/'tables/models.csv')
def inputdata(panel,source):
    d=source['did'];p=panel/(d+'.csv')
    buf=p.read_bytes();require(sha(buf)==source['panel_sha256'],'panel differs')
    rec=fields(buf);keys=tuple(z['row_id']for z in rec);truth=tuple(int(z['y'])for z in rec)
    chosen=[r for r in models() if r['did']==d]
    require(len(set(keys))==len(keys)==int(source['test_n']) and set(truth)=={0,1},'cohort')
    require(list(rec[0])[2:]==[r['family']for r in chosen] and sum(truth)==int(source['P']),'schema')
    require(seq(int(i)for i in keys)==source['test_keys_sha256'],'official test support')
    return keys,truth,rec,chosen
