"""Transfer one cohort, collect the original responses and grade locally.
Only aggregate rows leave the private temporary directory.
"""
from pathlib import Path
import sys,os,json,tempfile,subprocess,hashlib,random,time
from itertools import permutations
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import r2_source as db,r2_oracle as reference,r3_sender as producer,r3_delivery as delivery,r3_grading as grade
from transport import pack,unpack,decode
from files14 import sha,dump
import ports
if not __debug__:raise RuntimeError('Assertions required')
def receive(base,origin,arm,kind,job,receipts):
    with tempfile.TemporaryDirectory(dir=base,prefix='rx')as t:
        p=Path(t)
        pack(p/'request.bin',job)
        env=os.environ.copy()
        env.update(TMP=t,TEMP=t,TMPDIR=t,USERPROFILE=t,HOME=t,APPDATA=t,LOCALAPPDATA=t)
        args=[sys.executable,'-I','-B','-X','utf8',str(HERE/'r3_receiver.py'),arm,kind,str(origin)]
        out=subprocess.run(args,cwd=p,env=env,capture_output=True,timeout=420)
        if out.returncode:raise RuntimeError('receiver',arm,kind,out.stderr.decode('utf8','replace')[-1240:])
        stamp=json.loads(out.stdout)
        assert stamp['other_paths']==0 and stamp['pid']!=os.getpid()and stamp['kind']==kind and stamp['arm']==arm
        assert stamp['opened']['workspace']>0
        stamp.update(sender=os.getpid(),query_payload=sha(p/'request.bin'),response=sha(p/'reply.bin'))
        receipts.append(stamp)
        result=unpack(p/'reply.bin')
    return result
def ticket(did,iteration,state):
    return sha(dump([did,iteration,state,'forward']))[:25]
def diagnosis(base,arm,origin,did,iteration,requests,log,aggregate):
    for mode in (['as_saved','trusted']if iteration==1 else ['trusted','as_saved']):
        jt={};expected={}
        for key,row,original,bundle,extra,kind in requests:
            token=ticket(did,iteration,(key,row['state']))
            assert token not in jt
            jt[token]=dict(payload=bundle)
            if mode=='trusted':jt[token]['evidence']=extra
            expected[token]=(key,row,original,kind)
        delivered=dict(sorted(jt.items()))
        answers=receive(base,origin,arm,'history',delivered,log)
        log[-1].update(rows=len(delivered),mode=mode,tickets=sha(dump(list(delivered))))
        assert delivered.keys()==answers.keys()
        for tok,ans in answers.items():
            key,row,original,kind=expected[tok]
            aggregate['history'].append(grade.grade(key,arm,mode,row,original,ans,kind))
def public(base,arm,origin,did,iteration,root,cfg,cases,log,aggregate):
    a,b=cfg['base_families']
    records,stock,bonus=producer.public(root,did,base,arm)
    _,panel,specs=db.source(root,did,db.pinned(root))
    reference_sets={(l,r):reference.transitions(panel,l,r,.5,.5)for l,r in permutations(specs,2)}
    standard={'model':reference_sets[a,b],'cutoff':reference.transitions(panel,a,a,.50,.70)}
    controls={r['state']:r for r in cases}
    items=[]
    for name,bundle,proof in delivery.scenarios(records,arm,cases):
        condition=controls[name];expected=standard[condition['request']]
        grade.content_check(bundle,arm,expected,name)
        items.append((did,condition,expected,bundle,proof,'public'))
    diagnosis(base,arm,origin,did,iteration,items,log,aggregate)
    formats=['saved_pair','with_scores']if arm=='B2'else['saved_run']
    if iteration==2:formats.reverse()
    hashes={m:(sha(base/'materials'/m/'scores.csv'),sha(base/'materials'/m/'labels.csv')) for m in specs}
    for tag in formats:
        req=dict(stock)
        if tag=='with_scores':req['companion']=bonus
        out=receive(base,origin,arm,'reuse',req,log)
        log[-1].update(mode=tag,rows=len(reference_sets)+len(specs))
        q,r,s=grade.reuse_grades(did,arm,tag,req,out,reference_sets,panel,specs,hashes)
        for field,collection in [('pairs',q),('later',r),('facts',s)]:aggregate[field].extend(collection)
        aggregate['space'].append(grade.storage(did,arm,tag,req))
def synthetic(base,arm,origin,did,iteration,cfg,log,aggregate):
    import r1_check
    n=int(did[1:]);assert n in cfg['synthetic_sizes']
    seeds=r1_check.seedmap(db.data(db.ROOT/'checks/r1_plan.json'))
    inputs=[]
    for i in cfg['indices']:
        seq,slots,_=r1_check.key(seeds[n,i],n)
        reference_value=r1_check.changes(seq)
        records=producer.synthetic(base,arm,n,i)
        for key,bundle,proof in delivery.balanced(records,arm,[f'{z:05d}'for z in slots]):
            grade.content_check(bundle,arm,reference_value,key)
            standard=key=='unmodified'
            row=dict(state=key,expected='accept' if standard else 'block',expected_replay='not_checked' if standard else 'none',
                     category='both_missing'if standard else 'stored',side='none'if standard else 'right',side_target=int(not standard))
            inputs.append((did+'_'+str(i),row,reference_value,bundle,proof,'synthetic'))
    diagnosis(base,arm,origin,did,iteration,inputs,log,aggregate)
def run(root,origin,did,iteration,destination):
    cfg=db.data(db.ROOT/'checks/r3_plan.json');cases=db.table(db.ROOT/'tables/r3_design.csv')
    assert iteration in [1,2] and cfg['participant_study']==False and not destination.exists()
    pins=db.data(db.ROOT/'checks/baseline_R.json')
    assert sys.version.split()[0]==pins['runtime']
    assert all(db.h(origin/k)==v for k,v in pins['source'].items())
    assert all(db.h(HERE/k)==v for k,v in pins['prerun'].items())
    report={s:[] for s in ('history','pairs','later','facts','space')}
    logs=[]
    arms=cfg['arms'][:]if iteration==1 else cfg['arms'][::-1]
    for arm in arms:
        ports.activate(arm,origin)
        with tempfile.TemporaryDirectory(prefix='tx')as t:
            if did.startswith('S'):synthetic(Path(t),arm,origin,did,iteration,cfg,logs,report)
            else:public(Path(t),arm,origin,did,iteration,root,cfg,cases,logs,report)
    for key,rr in report.items():rr.sort(key=lambda row:db.encode(row))
    assert len(logs)==(4 if did.startswith('S')else 7)
    db.emit(destination,report)
    db.emit(destination.with_suffix('.log'),logs)
    print(did,len(report['history']),len(report['pairs']),len(logs),flush=True)
if __name__=='__main__':run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),sys.argv[3],int(sys.argv[4]),Path(sys.argv[5]).resolve())
