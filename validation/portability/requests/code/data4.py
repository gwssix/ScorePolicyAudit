"""Portable readers and exact table checks. No dependence on earlier phases."""
import csv,sys,io,json,hashlib,itertools,math,statistics,collections,random
from pathlib import Path
from fractions import Fraction
HERE=Path(__file__).resolve().parent;O=HERE.parent;K=O/'checks';T=O/'tables'
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p if isinstance(p,bytes)else p.read_bytes()).hexdigest()
def table(path):
    if isinstance(path,str):path=T/(path+'.csv')
    return list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig'))))
def enc(rows):
    rows=list(rows);text=io.StringIO()
    q=csv.DictWriter(text,fieldnames=list(rows[0]),lineterminator='\n');q.writeheader();q.writerows(rows)
    return text.getvalue().encode()
def med(x):return statistics.median(x)
def quart(x,q):
    x=sorted(x);r=(len(x)-1)*q;b=int(r)
    return x[b]+(x[min(b+1,len(x)-1)]-x[b])*(r-b)
def mean(a):return statistics.fmean(a)
def pack(z):
    return dict(q1=quart(z,.25),median=quart(z,.5),q3=quart(z,.75))
cfg=load(K/'protocol.json')
arms=cfg['arms'];pairs=[('B2','B6'),('B2+','B6+')]
def by(items,*cols):
    ret=collections.defaultdict(list)
    for r in items:ret[tuple(r[c]for c in cols)].append(r)
    return dict(ret)
def worktables(bunch):
    """Split normalized responses from machine-dependent times."""
    out=[];headers=[];fingerprints=[];weights=error=0.
    for rnd,obj in enumerate(bunch,1):
        assert set(x['arm']for x in obj['arms'])==set(arms)
        assert not obj['control']
        assert obj['index']==(rnd if rnd<=5 else 1)
        for rank,method in enumerate(obj['arms'],1):
            a=method['arm'];r=method['requests'];v=method['initial']
            assert len(r)==500 and len(v)==4
            headers.append(dict(trial=rnd,order=rank,arm=a,setup_ns=v[0],setup_cpu_ns=v[1],files=v[2],stored_bytes=v[3],
                                max_weight_error=method['weights'],max_expected_error=method['expected']))
            weights=max(weights,method['weights']);error=max(error,method['expected'])
            inputs=[]
            for j,(i,op,arg,t,u,ret,score,add,files,space)in enumerate(r,1):
                assert i==j and t>0 and u>=0 and space>=0 and files>=0
                need=int(op in ('cut','closest','random'))
                assert ret==int(a=='B2')*need and score==128*need and add==256*int(op=='add')
                assert (files>0)==(space>0)==(op=='add')
                out.append(dict(trial=rnd,arm=a,i=i,op=op,arg=arg,wall_ns=t,cpu_ns=u,
                                source_requests=ret,score_rows=score,added_rows=add,added_files=files,added_bytes=space))
                inputs.append([i,op,arg,ret,score,add,files])
            for start in range(0,500,10):
                assert collections.Counter(z[1]for z in r[start:start+10])==collections.Counter(cfg['profiles'])
            fingerprints.append(dict(test=rnd,arm=a,queue=obj['queue'],truth=obj['reference'],
                                deterministic=sha(json.dumps(inputs).encode())))
    assert len({d['queue']for d in fingerprints})==len({d['truth']for d in fingerprints})==1
    assert all(len({d['deterministic']for d in fingerprints if d['arm']==a})==1 for a in arms)
    assert weights<=1e-12 and error<=1e-10
    return out,headers,fingerprints
def sumwork(measures,headers):
    acc=[];ops=[]
    for (tr,a),z in by(measures,'trial','arm').items():
        if int(tr)>5:continue
        h,=[r for r in headers if r['trial']==tr and r['arm']==a]
        for count in cfg['prefix']:
            def total(c):return sum(int(v[c])for v in z[:count])
            acc.append(dict(arm=a,trial=int(tr),requests=count,wall_s=total('wall_ns')/1e9,
                cpu_s=total('cpu_ns')/1e9,wall_with_setup_s=(total('wall_ns')+int(h['setup_ns']))/1e9,
                source_returns=total('source_requests'),reclassified=total('score_rows'),new_rows=total('added_rows'),
                files=int(h['files'])+total('added_files'),bytes=int(h['stored_bytes'])+total('added_bytes')))
        for (op,),cases in by(z,'op').items():
            ops.append(dict(trial=int(tr),arm=a,task=op,requests=len(cases),
                            wall_s=sum(int(r['wall_ns'])for r in cases)/1e9,cpu_s=sum(int(r['cpu_ns'])for r in cases)/1e9))
    summary=[]
    for (a,count),g in sorted(by(acc,'arm','requests').items()):
        assert len(g)==5
        z=dict(arm=a,requests=count)
        for m in ('wall_s','cpu_s','wall_with_setup_s','bytes'):
            for name,v in pack([r[m]for r in g]).items():z[m+'_'+name]=v
        for m in ('source_returns','reclassified','new_rows','files'):
            vals={r[m]for r in g};assert len(vals)==1
            z[m]=next(iter(vals))
        summary.append(z)
    return acc,ops,summary
def stable_obs(data):
    return sorted(tuple((k,str(r[k]))for k in sorted(r)if k not in ('cpu_ns','wall_ns','output_bytes')) for r in data)
def distill(rows):
    result=[]
    for (arm,n,available,case),g in sorted(by(rows,'arm','n','available','case').items(),key=lambda kv:tuple(str(u)for u in kv[0])):
        r=dict(arm=arm,n=int(n),originals=int(available),case=case,events=len(g))
        for k in ('stopped','wrong_list','wrong_count','used_wrong_list','used_wrong_count'):
            r[k]=sum(int(t[k])for t in g)
        r['accepted_without_stop']=len(g)-r['stopped']
        r['reported_replay_failed']=sum(t['replay']=='failed'for t in g)
        for key in ('wall','cpu'):
            for label,val in pack([int(t[key+'_ns'])/1e6 for t in g]).items():
                r[key+'_ms_'+label]=val
        result.append(r)
    return result
def compress_repair(rows):
    result=[]
    for (arm,n,method),cases in sorted(by(rows,'arm','n','method').items(),key=lambda kv:tuple(str(u)for u in kv[0])):
        known=method!='neither'
        k=dict(arm=arm,n=int(n),method=method,trials=len(cases),restored=sum(int(t['restored'])for t in cases),
               replay_pass=sum(t['replay']=='passed' for t in cases))
        for name in ['source_returns','pair_runs','rows_rebuilt','compare_again','file_count','output_bytes']:
            k[name+'_per_case']=med(int(t[name])for t in cases)if known else ''
        for key in ('wall','cpu'):
            for lbl,q in [('q1',.25),('median',.5),('q3',.75)]:
                k[key+'_ms_'+lbl]=quart([int(t[key+'_ns'])/1e6 for t in cases],q)if known else ''
        result.append(k)
    return result
