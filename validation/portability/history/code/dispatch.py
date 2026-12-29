"""Transport files to a fresh process. Each batch sees a single projection level."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from files14 import *
import concurrent.futures as cf
import subprocess,random
from collections import defaultdict
def run_batch(tasks,level,engine,root):
    with tempfile.TemporaryDirectory(dir=root)as wd:
        args=[sys.executable,'-I','-B','-S','-X','utf8',str(Path(__file__).resolve().with_name('recipient.py')),str(level)]
        if level==5:args.append(str(engine))
        env={k:v for k,v in os.environ.items() if k.upper() in ['SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','PATH']}
        env.update(TEMP=wd,TMP=wd,TMPDIR=wd)
        r=subprocess.run(args,cwd=wd,input=b''.join(b for _,b in tasks),env=env,capture_output=True,timeout=850)
        if r.returncode:raise RuntimeError('recipient L'+str(level)+'\n'+r.stderr.decode('utf8','replace')[-1200:])
        answers=r.stdout.splitlines()
        assert len(answers)==len(tasks)
        return [(i,json.loads(t))for (i,_),t in zip(tasks,answers)]
def receive(wheel,src,dest,workers,first=False):
    assert workers in (1,2,3) and not dest.exists()
    scratch=runtime_dir(dest/'scratch');room(dest)
    engine=install(wheel,dest/'engine')
    items=parse((src/'routing.csv').read_bytes())
    sets=defaultdict(list)
    received={}
    refs={}
    for i,r in enumerate(items):
        if first and int(r['n'])!=32:continue
        if first and int(r['seed'])!=201:continue
        if not int(r['generated']):continue
        ref=r['local_ref'];payload=(src/'parcels'/(ref+'.json')).read_bytes()
        assert sha(payload)==ref
        sets[int(r['level'])].append((i,payload))
    # Route inside the parent only. No scenario names, answers, dataset or seed pass to the reader.
    for l,group in sets.items():
        if workers==1:group.reverse()
        else:random.Random(900+l).shuffle(group)
    jobs=[]
    for level in (1,2,3,4,5):
        group=sets[level]
        div=workers if level==5 else 1
        for z in range(div):
            batch=group[z::div]
            if batch:jobs.append((batch,level,engine,scratch))
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(lambda args:run_batch(*args),jobs):
            for index,out in result:
                ref=items[index]['local_ref']
                if ref in refs:assert refs[ref]==out,'same exposure, different response'
                refs[ref]=out
                assert index not in received
                received[index]=out
    assert len(received)==sum(len(group)for group in sets.values())>0
    write(dest/'responses.jsonl',b''.join(dump([k,received[k]])for k in sorted(received)))
    write(dest/'receipt.json',dump(dict(views=len(received),same_input_repeats=len(received)-len(refs),
        by_level={str(i):len(sets[i])for i in range(1,6)},isolated_readers=len(jobs),workers=workers,
        order='reversed' if workers==1 else 'shuffled',input_scope_sentinel_passed=True,one_level_per_reader=True)))
    print('responses',len(received),'repeat checks',len(received)-len(refs),'processes',len(jobs))
if __name__=='__main__':
    run=sys.argv[1:]
    receive(Path(run[0]),Path(run[1]),Path(run[2]),int(run[3]),'--devcheck' in run[4:])