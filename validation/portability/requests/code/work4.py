"""Serial mixed workload. Gold checks are excluded from durations."""
from pathlib import Path
import json,sys,os,random,statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
import kit4 as kit
from kit4 import clock,cfg,save_exclusive
from gold4 import population,answer,stream,scorebook,digest,compare_hold
def mixed(arm,n,seed,queue,sources,ref):
    initial=[]
    for i in [1,2]:
        (record,raw),t,cpu=clock(kit.persist,arm,sources[i])
        files,space=kit.volume(record)
        initial.append((record,t,cpu,files,space))
    a,b=[x[0]for x in initial]
    rows=[];maxw=maxe=0.
    for j,(op,arg)in enumerate(queue):
        access=0;reclassify=0;exec_rows=0;space=files=0
        if op=='history':obs,t,cpu=clock(kit.baseline_reply,arm,a)
        elif op=='pair':obs,t,cpu=clock(kit.rejoin,arm,a,b)
        elif op=='add':
            (obs,new),t,cpu=clock(kit.add,arm,sources[arg]);files,space=kit.volume(new)
            # Quantity of original rows evaluated in producing each new pair, excluding its internal replay.
            exec_rows=2*n
        else:
            obs,t,cpu=clock(kit.query,arm,a,sources[1]if arm=='B2'else None,op,arg)
            access=int(arm=='B2');reclassify=n
        expected=ref[op,arg]
        if op in ('closest','random'):
            dw,de=compare_hold(obs,expected);maxw=max(maxw,dw);maxe=max(maxe,de)
        else:assert obs==expected,(arm,op)
        rows.append([j+1,op,arg,t,cpu,access,reclassify,exec_rows,files,space])
    return dict(arm=arm,initial=[sum(z[i]for z in initial)for i in range(1,5)],requests=rows,weights=float(maxw),expected=float(maxe))
def workload(dest,index,reverse,quick):
    n,seed=cfg['workflow_n'],cfg['input_seed']
    queue=list(stream(cfg))[:10 if quick else 500]
    sources={i:kit.inputs(population(n,seed,i),i)for i in [1,2]+[a for op,a in queue if op=='add']}
    ref=scorebook(cfg,n,seed,quick)
    trace=[]
    for arm in kit.schedule(index,reverse):
        trace.append(mixed(arm,n,seed,queue,sources,ref))
    out=dict(index=index,queue=digest(queue),arms=trace,control=quick,
             schema='i action argument wall_ns cpu_ns source_reacquired reclassified_rows new_pair_rows added_files added_bytes',
             reference=digest(sorted((str(k),v)for k,v in ref.items())))
    save_exclusive(dest,out)
    print('ok',index,len(queue),[(d['arm'],round(sum(r[3]for r in d['requests'])*1e-9,3))for d in trace],flush=True)
def smoke(dest):
    n,seed=36,112141
    seq=population(n,seed)
    out={}
    for arm in cfg['arms']:
        source=kit.inputs(seq)
        doc,raw=kit.persist(arm,source)
        assert kit.baseline_reply(arm,doc)==answer(seq)
        assert kit.inspect(arm,doc,raw)['replay']=='passed'
        assert kit.rejoin(arm,doc,kit.persist(arm,kit.inputs(population(n,seed,2),2))[0])is not None
        sent=source if arm=='B2' else None
        assert kit.query(arm,doc,sent,'cut',70)==[k for k,a,b,t in seq if b>=70]
        for op in ('closest','random'):
            from gold4 import hold
            compare_hold(kit.query(arm,doc,sent,op,'0.20'),hold(seq,op,'0.20'))
        assert (kit.query(arm,doc,None,'cut',70)is None)==(arm=='B2')
        for choice,src in [('backup',kit.archive_backup(doc)),('rebuild',kit.F.dump(source))]:
            v,_=kit.recover(arm,choice,src)
            assert kit.usable(v)and (v['events'],v['totals'])==answer(seq)
        out[arm]=dict(row_count=n,tests=True)
    save_exclusive(dest,out);print('four route controls passed')
if __name__=='__main__':
    earlier,origin,output,task,idx,iteration=sys.argv[1:]
    kit.init(Path(earlier),Path(origin))
    if task=='smoke':smoke(Path(output))
    else:
        assert task in ('warm','full')
        workload(Path(output),int(idx),int(iteration)==2,task=='warm')
