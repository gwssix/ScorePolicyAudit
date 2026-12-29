"""Local DVC only. The data checks in the stage belong to the user's B2 implementation."""
import json,os,sys,subprocess,hashlib,shutil,time
from pathlib import Path
from files14 import write,dump,sha
from transport import pack,unpack
SOURCE=('ports.py','worker.py','transport.py','files14.py')
ORIG=('faults.py','event_source.py','saved_pandas.py')
def launch(folder,args):
    cmd=[sys.executable,'-I','-B','-X','utf8','-m','dvc']+list(args)
    env=os.environ.copy()
    env.update(DVC_NO_ANALYTICS='true',DO_NOT_TRACK='1',PATH=str(Path(sys.executable).parent)+os.pathsep+env['PATH'])
    start=time.perf_counter()
    job=subprocess.run(cmd,cwd=folder,env=env,timeout=800,input=b'',capture_output=True)
    dt=time.perf_counter()-start
    if job.returncode:raise RuntimeError((args,job.returncode,job.stdout[-380:],job.stderr[-450:]))
    return dt
def setup(folder,op,origin):
    folder.mkdir(parents=True)
    here=Path(__file__).resolve().parent
    for name in SOURCE+ORIG:
        shutil.copyfile((here if name in SOURCE else origin)/name,folder/name)
    launch(folder,['init','--no-scm','-q'])
    assert (folder/'.dvc').is_dir()and not(folder/'.git').exists()
    cmd=f'"{sys.executable}" -I -B -X utf8 worker.py {op} B3 . input.z result.z'
    write(folder/'dvc.yaml',dump({'stages':{'audit':dict(cmd=cmd,deps=list(SOURCE+ORIG)+['input.z'],outs=['result.z'])}}))
def audit(folder,op,origin,incoming,target,test=False,changed=None):
    setup(folder,op,origin)
    shutil.copyfile(incoming,folder/'input.z')
    out=folder/'result.z';calls=folder/'calls.log'
    trace=[]
    def check(mode,args,n,reference=None):
        elapsed=launch(folder,args)
        count=len(calls.read_text().splitlines())
        assert out.is_file()and count==n
        if reference is not None:assert sha(out)==reference
        trace.append(dict(operation=op,action=mode,invocations=count,records=len(unpack(out)),
            input_sha=sha(folder/'input.z'),output_sha=sha(out),seconds=elapsed))
    check('initial',['repro'],1)
    key=sha(out)
    shutil.copyfile(out,target)
    if test:
        check('unchanged',['repro'],1,key)
        out.rename(folder/'prior.z')
        check('checkout',['checkout'],1,key)
        check('forced',['repro','--force','--no-run-cache'],2,key)
        if changed:
            (folder/'input.z').rename(folder/'orig.z')
            shutil.copyfile(changed,folder/'input.z')
            check('changed',['repro'],3)
            assert sha(out)!=key
    write(folder/'trace.json',dump(trace))
if __name__=='__main__':raise RuntimeError('run through driver')