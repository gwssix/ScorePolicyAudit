"""Fault schedule, materialisation and independent grading. The reader has no state label."""
import sys,random,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import kit4 as k
from gold4 import population,swap,answer,digest
from kit4 import cfg,clock
def indices():
    pos=cfg['first_cell_index']
    for n,repeat in cfg['cells']:
        for _ in range(repeat):
            yield n,pos,cfg['input_seed']+pos
            pos+=1
def stock(n,seed,arm):
    seq=population(n,seed)
    key,x,y,t=seq[0]
    other=[(key,x,0 if y>=50 else 100,t)]+seq[1:]
    assert answer(other)[0]!=answer(seq)[0]
    primary=k.inputs(seq)
    normal,raw=k.persist(arm,primary)
    unit,unit_raw=k.persist(arm,k.inputs(seq,unit='batch'))
    alternate,alt_raw=k.persist(arm,k.inputs(other))
    alternate['pins']=normal['pins']
    return seq,normal,raw,unit,unit_raw,alternate,alt_raw
def challenge(stock,arm,name,originals):
    seq,doc,raw,unit,unit_raw,other,alt_raw=stock
    if name in ('unit','unit_plus_exchange'):doc,raw=unit,unit_raw
    if name=='replacement':doc,raw=other,alt_raw
    env=dict(doc);f=env['files']=dict(doc['files'])
    if name=='withdraw':
        req=json.loads(k.X.decode(f['spec.json']));req['allow']=['scores']
        f['spec.json']=k.X.encode(k.F.dump(req))
    if name in ('one_count','decision_plus_count','two_counts'):k.D.count(f,arm[:2],1)
    if name=='two_counts':k.D.count(f,arm[:2],0)
    if name in ('decision','decision_plus_count'):k.D.decision(f,arm[:2],1)
    if name in ('exchange','unit_plus_exchange'):k.D.decision(f,arm[:2],1,swap(seq))
    assert originals in (0,2)
    return env,raw if originals else None
def assess(r,truth,originals):
    returned=r['status']=='accepted'
    good=k.usable(r)
    keys,totals=truth
    badkeys=int(returned and r['events']!=keys)
    badtotals=int(returned and r['totals']!=totals)
    assert (returned and r['events']is not None)or not returned
    if returned:assert r['replay']in (['not_checked'] if originals==0 else ['passed','failed'])
    return dict(status=r['status'],reason=r['reason'],replay=r['replay'],stopped=int(not good),
                wrong_list=badkeys,wrong_count=badtotals,used_wrong_list=badkeys*int(good),used_wrong_count=badtotals*int(good))
def attack(n,idx,seed,iteration):
    arr=[]
    for arm in k.schedule(idx,iteration==2):
        s=stock(n,seed,arm)
        truth=answer(s[0]);flat=[(state,sources)for state in cfg['types']for sources in cfg['sources']]
        random.Random(cfg['perm_seed']+idx).shuffle(flat)
        if iteration==2:flat.reverse()
        for state,sources in flat:
            payload,raw=challenge(s,arm,state,sources)
            response,wall,cpu=clock(k.inspect,arm,payload,raw)
            grade=assess(response,truth,sources)
            if state=='clean':assert grade['stopped']==grade['wrong_list']==grade['wrong_count']==0
            if state=='withdraw':assert grade['stopped']==1
            if state in ('unit','replacement')and arm.endswith('+'):assert grade['stopped']==1
            out=dict(arm=arm,n=n,rep=idx,case=state,available=sources,**grade,wall_ns=wall,cpu_ns=cpu)
            arr.append(out)
    return arr
def repair(n,idx,seed,iteration):
    arr=[]
    for arm in k.schedule(idx,iteration==2):
        s=stock(n,seed,arm)
        truth=answer(s[0])
        backup=k.archive_backup(s[1]);original=k.F.dump(k.inputs(s[0]))
        flat=[(name,method)for name in cfg['faults']+cfg['types'][7:9]for method in cfg['recovery']]
        random.Random(cfg['perm_seed']+idx*13).shuffle(flat)
        if iteration==2:flat.reverse()
        for state,mode in flat:
            # A late check is stipulated for a missed incident. Never repair in place.
            faulty,raw=challenge(s,arm,state,0)
            assert faulty['files']!=s[1]['files']
            payload=dict(backup=backup,rebuild=original,neither=None)[mode]
            row=dict(arm=arm,n=n,rep=idx,case=state,method=mode)
            if payload is None:
                assert k.recover(arm,mode,None)==(None,None)
                arr.append(dict(**row,restored=0,replay='unresolved',source_returns='',pair_runs='',rows_rebuilt='',file_count='',output_bytes='',compare_again='',wall_ns='',cpu_ns=''))
                continue
            (r,restored),wall,cpu=clock(k.recover,arm,mode,payload)
            assert k.usable(r) and (r['events'],r['totals'])==truth
            assert r['replay']==('passed'if mode=='rebuild'else'not_checked')
            files,bytes_=k.volume(restored)
            if mode=='backup':assert restored==s[1]
            y=int(mode=='rebuild')
            arr.append(dict(**row,restored=1,replay=r['replay'],source_returns=2*y,pair_runs=y,rows_rebuilt=2*n*y,
                            file_count=files,output_bytes=bytes_,compare_again=1,wall_ns=wall,cpu_ns=cpu))
    return arr
if __name__=='__main__':
    earlier,origin,output,task,occ,it=sys.argv[1:];iteration=int(it)
    k.init(Path(earlier),Path(origin))
    n,idx,seed=next(q for q in indices()if q[1]==int(occ))
    vals={'fault':attack,'repair':repair}[task](n,idx,seed,iteration)
    k.save_exclusive(Path(output),vals)
    print(task,iteration,n,idx,len(vals))
