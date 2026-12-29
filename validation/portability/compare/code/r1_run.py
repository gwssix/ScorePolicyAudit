"""One bounded batch, separate sender and recipient processes. No truth supplied to either worker."""
from pathlib import Path
import os,tempfile,subprocess,sys,json,random,time,hashlib,shutil,gzip
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
if not __debug__:raise RuntimeError('No -O')
import r1_fixture as spec,project
from exact import N,SIZES,STATES
from files14 import dump,sha,write
from transport import pack,unpack
def opaque(body):
    # Rebuild the ordering from randomized ticket names, not signal values.
    return dict(sorted(body.items()))
def execute(path,origin,first,last,iteration):
    assert sys.version_info[:2]==(3,12) and 0<=first<last<=N and iteration in (1,2)
    plan=json.loads((HERE.parent/'checks/r1_plan.json').read_bytes())
    starts=time.perf_counter()
    seeds=spec.stream(plan['master_seed'])
    path.mkdir(parents=True,exist_ok=False)
    active={};route={};initial={};outputs={};source=[]
    for n in SIZES:
        for i in range(first,last):
            key=spec.pack_key(n,i,'before',iteration)
            one,post,seq,meta=spec.build(n,seeds[n,i])
            initial[key]=one
            source.append(dict(n=n,index=i,**meta,source=sha(dump(one)),positives=sum(v[3] for v in seq)))
            outputs[key]=spec.truth(seq)
            for state in STATES:
                ticket=spec.pack_key(n,i,state,iteration)
                active[ticket]=post[state]
                route[ticket]=(key,n,i,state)
    assert len(initial)==3*(last-first)and len(route)==5*len(initial)
    summary=[];stats=[]
    with tempfile.TemporaryDirectory(prefix='s')as temp:
        t=Path(temp)
        def run(arm,task,items):
            name=arm+task
            incoming=t/(name+'.src');reply=t/(name+'.reply')
            pack(incoming,opaque(items))
            tb=time.perf_counter()
            sub=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(HERE/'worker.py'),task,arm,str(origin),str(incoming),str(reply)],
                    cwd=t,capture_output=True,timeout=780)
            if sub.returncode:raise RuntimeError(arm,task,sub.stderr.decode('utf8',errors='replace')[-960:])
            r=unpack(reply)
            assert r.keys()==items.keys()
            stats.append(dict(arm=arm,task=task,s=time.perf_counter()-tb,n=len(items),input_sha256=sha(incoming),output_sha256=sha(reply)))
            return r
        observed={}
        arms=('B2','B6')if (first+iteration)%2 else ('B6','B2')
        for a in arms:
            saves=run(a,'send',initial)
            delivery={k:project.deliver(active[k],saves[tid],a,spec.design(state))for k,(tid,n,i,state)in route.items()}
            observed[a]=run(a,'receive',delivery)
            del saves,delivery
        for ticket,(key,n,i,state)in route.items():
            results={}
            for a in arms:
                body=observed[a][ticket]
                if state=='stored_count_change'and a=='B2':
                    assert body.get('candidate')==outputs[key] and body.get('raw_replay')=='failed'
                results[a]=body
            summary.append(dict(n=n,index=i,state=state,post=sha(dump(active[ticket])),answers=results))
    b=dump(dict(rows=summary,source=source))
    write(path/'events.gz',gzip.compress(b,compresslevel=3,mtime=0))
    log=dict(first=first,end=last,trial=iteration,source_rows=len(source),conditions=len(summary),elapsed=round(time.perf_counter()-starts,4),workers=stats,events=sha(b))
    write(path/'complete.json',dump(log))
    print(log['conditions'],log['events'],flush=True)
if __name__=='__main__':execute(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),*map(int,sys.argv[3:]))
