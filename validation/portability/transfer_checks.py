"""Validate paired recipient behaviour from fresh subprocesses on the current host."""
from pathlib import Path
import sys,os,json,hashlib,csv,gzip,traceback,argparse,importlib.metadata as md
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import sub,load,receipt,sha,EXPECTED,CONFIG
from pins import PINS
def serial(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
def transfer(root,out):
    code=root/'transfer/code'
    sys.path.insert(0,str(code))
    import independent as ref
    work=out/'functional'
    sub(code/'driver.py','repeat',work,root/'bridge')
    records,packets,stored,stats=ref.inspect(work)
    actual=serial(sorted((list(k),a,v)for (k,a),v in records.items()))
    assert actual==PINS['arms'] and len(packets)==4536 and len(stored)==1584
    n=0
    for op in ('send','receive'):
        traces=load(work/'B3'/op/'trace.json')
        assert [x['action']for x in traces]==['initial','unchanged','checkout','forced']
        assert [x['invocations']for x in traces]==[1,1,1,2] and len({x['output_sha']for x in traces})==1
        n+=len(traces)
    receipt('EXP15',status='passed',functional_rows=len(records),verified_state_changes=n,tfma_included=False,sha256=actual)
def cli(root,out):
    code=root/'transfer/code'
    sub(code/'interface.py',out/'command',128,207)
    with (out/'command/interface.csv').open(encoding='utf8',newline='')as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==8 and serial(rows)==PINS['command']
    receipt('NeMo',status='passed',command_controls=len(rows),sha256=serial(rows))
def r1(root,out,sample):
    checked=0
    for idx,(first,end,ref)in enumerate(EXPECTED['r1'],1):
        target=out/('b'+first)
        sub(root/'compare/code/r1_run.py',target,root/'bridge',first,end,1)
        stats=load(target/'complete.json')
        obj=gzip.decompress((target/'events.gz').read_bytes())
        assert hashlib.sha256(obj).hexdigest()==ref==stats['events']
        assert len(json.loads(obj)['rows'])==stats['conditions']==(int(end)-int(first))*15
        checked+=stats['conditions']
        if sample:break
        if idx%10==0:receipt('R1-progress',batches=idx,cases=checked)
    if not sample:assert checked==20565 and idx==60
    receipt('R1',status='sample'if sample else 'passed',cases=checked,batches=idx)
def portable_command(root):
    # The original sender, receiver, graders and reference files remain byte-for-byte intact.
    source=root/'compare/code/r3_run.py'
    target=source.with_name('r3_launch.py')
    assert sha(source)==CONFIG['requests/checks/source_pins.json']['r3_run.py']
    assert sha(root/'receiver_start.py')==sha(Path(__file__).resolve().with_name('receiver_start.py'))
    code=source.read_bytes()
    key=b"str(HERE/'r3_receiver.py'),arm,kind,str(origin)"
    run=b"str(HERE.parents[1]/'receiver_start.py'),"+key
    returned=b"stamp=json.loads(out.stdout)"
    ready=b"assert out.stderr.startswith(b'UTC930 ready\\n');"+returned
    assert code.count(key)==code.count(returned)==1 and not target.exists()
    launch=code.replace(key,run).replace(returned,ready)
    assert launch.replace(run,key).replace(ready,returned)==code
    with target.open('xb')as f:f.write(launch)
    return target

def transfer_public(root,out,which,sample):
    entry=portable_command(root)if which=='r3'else root/'compare/code/r2_run.py'
    checked=0;processes=0
    ids=list(EXPECTED[which])
    if sample:
        ids=[i for i in ids if i.isdecimal() and (root/'external/local/panels'/(i+'.csv')).exists()][:1]+(['S32']if which=='r3'else [])
    for did in ids:
        if did.isdecimal() and not (root/'external/local/panels'/(did+'.csv')).exists():continue
        dest=out/(did+'.json')
        sub(entry,root/'external',root/'bridge',did,1,dest)
        assert sha(dest)==EXPECTED[which][did]
        if which=='r3':
            logs=load(dest.with_suffix('.log'))
            assert len(logs)==(4 if did.startswith('S')else 7)
            assert all(x['other_paths']==0 and x['pid']!=x['sender']for x in logs)
            processes+=len(logs)
        checked+=1
        if checked%10==0:receipt(which.upper()+'-progress',tasks=checked)
    valid=checked==len(ids) and checked>0
    receipt(which.upper(),status=('sample'if sample else 'passed')if valid else 'partial',tasks=checked,child_checks=processes)
    if not valid:raise RuntimeError('Source not available')
def requests(root,out,sample):
    old,origin,code=root/'compare',root/'bridge',root/'requests/code'
    sys.path.insert(0,str(code))
    import data4 as ref
    def execute(program,test,*args):
        dest=out/(test+'.json')
        sub(code/(program+'.py'),old,origin,dest,*args)
        return load(dest)
    controls=execute('work4','control','smoke',0,1)
    assert len(controls)==4 and all(v['tests'] for v in controls.values())
    mixed=[]
    for n in range(1,2 if sample else 7):
        mixed.append(execute('work4',f'mix{n}','full',n if n<6 else 1,1 if n<6 else 2))
    meas,headers,keys=ref.worktables(mixed)
    if not sample:assert hashlib.sha256(ref.enc(keys)).hexdigest()==PINS['mixed']
    receipt('R4-mixture',requests=len(meas),replicates=len(mixed),streams=1)
    count={}
    for task in ['fault','repair']:
        total=0
        for rep,pin in PINS[task].items():
            obs=execute('challenge4',task+rep,task,rep,1)
            assert serial(ref.stable_obs(obs))==pin
            total+=len(obs)
            if sample:break
        count[task]=total
    life=execute('life4','lifecycle',1)
    assert all(x['reads_outside']==0 and x['pid']!=life['sender_pid']for x in life['receivers'])
    for key,pin in [('history','exports'),('later','revision')]:
        rows=[row for study in life['results']for row in study[key]]
        assert serial(ref.stable_obs(rows))==PINS[pin]
        count[key]=len(rows)
    receipt('R4',status='sample'if sample else 'passed',human_participants=0,modelled_cost_rerun=False,**count)
def main():
    arg=argparse.ArgumentParser()
    arg.add_argument('root',type=Path)
    arg.add_argument('suite',choices=['transfer','cli','r1','r2','r3','r4'])
    arg.add_argument('--sample',action='store_true')
    a=arg.parse_args();root=a.root.resolve()
    assert __debug__ and sys.version_info[:3]==(3,12,10)
    assert md.version('pandas')=='3.0.3' and md.version('scorepolicyaudit')=='1.0.0'
    assert not a.sample or not os.environ.get('GITHUB_ACTIONS')
    if a.suite=='transfer':assert md.version('dvc')=='3.68.0'
    for name,h in EXPECTED['origin'].items():assert sha(root/'bridge'/name)==h
    for name,h in CONFIG['compare/checks/baseline_R.json']['prerun'].items():assert sha(root/'compare/code'/name)==h
    work=root/('test_'+a.suite)
    work.mkdir()
    try:
        if a.suite in ('transfer','cli'):{'transfer':transfer,'cli':cli}[a.suite](root,work)
        if a.suite=='r1':r1(root,work,a.sample)
        if a.suite in ('r2','r3'):transfer_public(root,work,a.suite,a.sample)
        if a.suite=='r4':requests(root,work,a.sample)
    except Exception as e:
        trace=traceback.extract_tb(e.__traceback__)
        receipt(a.suite,status='failed',issue=type(e).__name__,frames=[(Path(v.filename).name,v.lineno)for v in trace[-6:]])
        raise SystemExit(1)
if __name__=='__main__':main()
