"""Run from a new empty directory. Supply the pinned source copy and the original archives locally."""
import argparse,sys,subprocess,concurrent.futures,os
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from input16 import PLAN,putfile,enc,tbl,rd,order,digest
def main():
    p=argparse.ArgumentParser()
    for k in ('exp13','deposit','wheel','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--workers',type=int,choices=(1,2,3),default=2)
    p.add_argument('--reverse',action='store_true')
    p.add_argument('--scope',choices=['all','ABIDE','external','custom'],default='all')
    p.add_argument('--tasks',nargs='*',default=[])
    a=p.parse_args();dest=a.out.resolve()
    if dest.exists():raise FileExistsError('Use a new path')
    dest.mkdir(parents=True)
    tabs=dest/'tables'
    full=([v['did']for v in order(a.exp13)[0]]if a.scope!='ABIDE'else [])+([]if a.scope=='external'else ['ABIDE'])
    if a.scope=='custom':
        assert a.tasks and set(a.tasks)<=set(full) and len(set(a.tasks))==len(a.tasks)
        full=[i for i in full if i in a.tasks]
    prob=[i for i in PLAN['prob_groups']if i in full]
    def call(script,*args):
        proc=subprocess.run([sys.executable,'-I','-B','-S','-X','utf8',base/(script+'.py'),*args],
                         check=True,capture_output=True,timeout=900)
        return proc.stdout
    call('self16',dest/'oracle.json')
    def task(args):
        mode,k=args
        target=dest/'portions'/mode/k
        try:
            call('measure16',a.exp13,a.deposit,a.wheel,target,k,mode)
        except subprocess.CalledProcessError as e:
            print('Task error',k,mode,e.returncode,file=sys.stderr)
            raise
    for mode,ids in [('full',full),('prob',prob)]:
        if not ids:continue
        with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers)as pool:
            list(pool.map(task,[(mode,k)for k in (ids[::-1]if a.reverse else ids)]))
        roots=[dest/'portions'/mode/k for k in ids]
        for key in (['profiles','allocations','gaps']if mode=='full'else ['probabilities']):
            putfile(tabs/(key+'.csv'),enc(v for f in roots for v in tbl(f/(key+'.csv'))))
        putfile(tabs/('audit_'+mode+'.csv'),enc(rd(f/'audit.json')for f in roots))
    if prob:
        from fractions import Fraction as Q
        pairs={}
        fields=('did','family','digits','pct','left','right','error')
        for r in tbl(tabs/'probabilities.csv'):
            pairs.setdefault(tuple(r[k]for k in fields),{})[r['coupling']]=r
        def summary():
            for tag,n in pairs.items():
                gap=max(abs(Q(n['shared_rank'][k])-Q(n['independent'][k]))for k in ('lt','eq','gt'))
                yield dict(zip(fields+('max_distance','over_1e_12'),(*tag,gap,int(gap>Q(1,10**12)))))
        putfile(tabs/'coupling.csv',enc(summary()))
    if a.scope=='all':
        call('input16',a.exp13,a.deposit,tabs/'inputs.csv')
        call('summary16',tabs,tabs)
        call('verify16',tabs,dest/'audit.json')
    info={p.name:digest(p.read_bytes())for p in sorted(tabs.glob('*.csv'))}
    putfile(dest/'hashes.json',dict(scope=a.scope,groups=full,files=info))
    print('Verified tasks:',len(full),'sign groups:',len(prob),'tables:',len(info))
if __name__=='__main__':main()