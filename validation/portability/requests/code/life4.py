"""Two isolated handovers. Stage 1 receives just the delivered history.
Stage 2 is a separate process after the checkpoint releases clean archives."""
import os,sys,json,random,tempfile,subprocess,hashlib,math
from collections import Counter
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import kit4 as k
import challenge4 as pulse
from gold4 import answer,population,hold,compare_hold,digest
def projections(events,totals):
    # Three exports independently derived from the reported members or error totals.
    # Site is a synthetic partition, not a real institution.
    flags=sorted((i,key)for i,s in enumerate(events) for key in s)
    grid=[[sum(int(key)%5==j for key in z)for j in range(5)]for z in events]
    return [digest(flags),digest(grid),digest(totals)]
def receive(task):
    if task['request']=='first':
        r=k.inspect(task['route'],task['delivered'])
        if not k.usable(r):
            return dict(stop=1,replay=r['replay'],exports=[])
        assert r['replay']=='not_checked'
        return dict(stop=0,replay=r['replay'],exports=projections(r['events'],r['totals']))
    assert task['request']=='revision'
    m=task['route'];a=task['left'];b=task['later']
    history=k.baseline_reply(m,a);assert history is not None
    events,counts=history
    result=[k.query(m,a,None,q,'0.20')for q in ('random','closest')]
    return dict(stop=0,exports=projections(events,counts),pair=k.rejoin(m,a,b),cut=k.query(m,a,None,'cut',70),
       withholding=[None if z is None else [int(z[0]),{key:float(w)for key,w in z[1].items()},*[list(map(float,t))for t in z[2:]]]for z in result])
def isolated(current):
    counts=Counter()
    def under(p,base):
        return p==base or p.startswith(base+os.sep)
    def filename(p):return os.path.normcase(os.path.realpath(os.fsdecode(p)))
    inside=filename(current);libs={filename(sys.prefix),filename(sys.base_prefix)}
    def hook(event,args):
        if event in ('socket.connect','socket.getaddrinfo','subprocess.Popen'):
            raise RuntimeError('unexpected external operation')
        if event!='open'or not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
        path=filename(args[0])
        if under(path,inside):counts['workspace']+=1
        elif any(under(path,pathlib)for pathlib in libs):counts['runtime']+=1
        elif os.path.basename(path) in ['nul','null']:counts['device']+=1
        else:raise RuntimeError('read outside controlled delivery area '+os.path.basename(path))
    sys.addaudithook(hook)
    return counts
def child(root,origin):
    k.init(root,origin)
    # Preload the fixed implementation and no simulated inputs before file-open accounting.
    import r3_no_inputs
    for f in ['request.bin','result.bin']:
        assert (Path.cwd()/f).resolve().parent==Path.cwd().resolve()
    folder=Path.cwd()
    temp=folder/'scratch';temp.mkdir(exist_ok=False);tempfile.tempdir=str(temp)
    n=isolated(folder)
    queue=k.X.unpack(folder/'request.bin')
    responses={token:receive(task) for token,task in queue.items()}
    k.X.pack(folder/'result.bin',responses)
    print(json.dumps(dict(pid=os.getpid(),responses=len(responses),opens=n,reads_outside=0)))
def transfer(root,origin,req):
    with tempfile.TemporaryDirectory()as tmp:
        p=Path(tmp)
        k.X.pack(p/'request.bin',req)
        env=os.environ.copy()
        env.update(TEMP=tmp,TMP=tmp,TMPDIR=tmp)
        call=[sys.executable,'-I','-B','-X','utf8',str(HERE/'life4.py'),str(root),str(origin),'child']
        child=subprocess.run(call,cwd=p,env=env,timeout=660,capture_output=True)
        if child.returncode:raise RuntimeError(child.stderr.decode('utf8','replace')[-1500:])
        log=json.loads(child.stdout);assert log['pid']!=os.getpid() and not log['reads_outside']
        response=k.X.unpack(p/'result.bin')
        assert response.keys()==req.keys()and len(req)==log['responses']
        return response,log
def study(root,origin,out,trial):
    k.init(root,origin)
    result=[];logs=[];rng=random.Random(3897+trial)
    for arm in k.schedule(4,trial==2):
        # Sequences and roles are shared across routes and runs, fresh w.r.t. the timing study.
        bank={};answerkeys={};stage1={};stage2={};rows=[];tags={}
        for idx,n in enumerate([32,128,128,128,512,512]):
            seed=k.cfg['input_seed']+1150+idx;block=pulse.stock(n,seed,arm)
            base=block[0];later=population(n,seed,2)
            b,_=k.persist(arm,k.inputs(later,2))
            truth=projections(*answer(base))
            ref=answer([(key,x,y,t)for (key,z,x,t),(_,_,y,_)in zip(base,later,strict=True)])[0]
            refs=dict(pair=ref,cut=[key for key,z,x,t in base if x>=70],
                 weights=[hold(base,r,'0.20')for r in ('random','closest')])
            answerkeys[idx]=(truth,refs)
            for name in k.cfg['types']:
                if name=='withdraw':continue
                payload,_=pulse.challenge(block,arm,name,0)
                # Only the explicit study route and material go into the receiver.
                assert not any(f.startswith(('0/','1/'))for f in payload['files'])
                token='%032x'%rng.getrandbits(128)
                stage1[token]=dict(request='first',route=arm,delivered=payload)
                tags[token]=(idx,n,name)
            nextkey='%032x'%rng.getrandbits(128)
            stage2[nextkey]=dict(request='revision',route=arm,left=block[1],later=b)
            bank[nextkey]=idx
        def shuffle(d):
            pairs=list(d.items());rng.shuffle(pairs);return dict(pairs)
        first,log=transfer(root,origin,shuffle(stage1))
        logs.append(dict(route=arm,phase=1,**log))
        # The oversight process compares the returned exports with a separate independent key.
        for token,r in first.items():
            i,n,name=tags[token]
            exp=answerkeys[i][0]
            diff=[int(a!=b)for a,b in zip(exp,r['exports'])]if not r['stop']else [0,0,0]
            assert len(diff)==3 and r['replay'] in ['not_checked','not_run','failed']
            if name=='clean':assert not r['stop']and not sum(diff)
            rows.append(dict(route=arm,rep=i,n=n,case=name,stopped=r['stop'],issued=(1-r['stop'])*3,
                 flagged_for_recheck=3*int(not r['stop']and name!='clean'),affected_exports=sum(diff),members=diff[0],by_partition=diff[1],totals=diff[2]))
        assert len(rows)==54
        # Revisions are batched once per restored cohort, not once per damaged copy.
        verified,log=transfer(root,origin,shuffle(stage2));logs.append(dict(route=arm,phase=2,**log))
        later_rows=[]
        for token,r in verified.items():
            i=bank[token];expected,ref=answerkeys[i]
            assert r['exports']==expected and r['pair']==ref['pair']
            outcomes=[r['cut'],*r['withholding']]
            if arm=='B2':assert outcomes==[None]*3
            else:
                assert r['cut']==ref['cut']
                for got,want in zip(outcomes[1:],ref['weights'],strict=True):compare_hold(got,want)
            later_rows.append(dict(route=arm,rep=i,history=1,new_pair=1,cut=int(r['cut']is not None),hold=sum(v is not None for v in outcomes[1:]),not_available=outcomes.count(None)))
        result.append(dict(arm=arm,history=rows,later=later_rows))
    k.save_exclusive(out,dict(results=result,receivers=logs,sender_pid=os.getpid(),round=trial))
    print('lifecycle',trial,len(logs),sum(r['responses']for r in logs))
if __name__=='__main__':
    root=Path(sys.argv[1]);origin=Path(sys.argv[2]);mode=sys.argv[3]
    if mode=='child':child(root,origin)
    else:study(root,origin,Path(mode),int(sys.argv[4]))