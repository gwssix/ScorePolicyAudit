"""EXP15 local coordinator. The only route from an arm to a different arm is scoring."""
from pathlib import Path
import random,sys,subprocess,time,os,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from files14 import dump,get,write,sha
from transport import pack,unpack,size,decode
import dvcwrap,project,oracle
CODE=Path(__file__).resolve().parent
ARM=('B0','B1','B2','B3','B4','B6')
def plan(block):
    assert block in ('qualify','development','core','extended','repeat')
    if block=='qualify':
        return [(32,102,*x)for x in oracle.designs('development')]
    dev=block=='development'
    indices=range(201,207) if dev else range(207,213)
    pats=oracle.designs('development' if dev else 'validation')
    items=[(n,s,*x)for x in pats for n in oracle.SIZES for s in indices
            if block not in ('core','extended') or (x[0]=='core')==(block=='core')]
    if block=='repeat':items+=plan('development')
    assert len(items)==dict(development=216,core=216,extended=324,repeat=756)[block]
    return sorted(items)
def run(block,folder,origin):
    folder.mkdir(parents=True)
    timing=[]
    seq=plan(block)
    rng=random.Random({'qualify':102,'development':1050,'core':2154,'extended':4557,'repeat':7275}[block])
    rng.shuffle(seq)
    keys={f'a{i:05d}':x for i,x in enumerate(seq)}
    write(folder/'index.json',dump(keys))
    initial={};match={};post={}
    for k,(n,s,*pattern)in keys.items():
        src,post[k]=project.before(n,s,pattern)
        fingerprint=sha(dump(src))
        initial[fingerprint]=src
        match[k]=fingerprint
    pack(folder/'initial.z',initial);pack(folder/'current.z',post)
    write(folder/'map.json',dump(match))
    for arm in ARM:
        sub=folder/arm;sub.mkdir()
        def launch(op,source,target,negative=None):
            t=time.perf_counter()
            if arm=='B3':
                dvcwrap.audit(sub/op,op,origin,source,target,block in ('qualify','development','core','extended','repeat'),negative)
            else:
                arg=[sys.executable,'-I','-B','-X','utf8',str(CODE/'worker.py'),op,arm,str(origin),str(source),str(target)]
                subprocess.run(arg,check=True,timeout=1500,cwd=sub)
            timing.append(dict(arm=arm,action=op,elapsed=time.perf_counter()-t,output_sha=sha(target)))
        if arm not in ('B0','B1'):
            neg=None
            if block=='qualify'and arm=='B3':
                neg=sub/'invalidated.z'
                doc,_=project.before(32,102,('core','undeclared_cutoff','right','-'))
                pack(neg,{'special':doc})
            launch('send',folder/'initial.z',sub/'saved.z',neg)
            archive=unpack(sub/'saved.z')
            assert archive.keys()==initial.keys()
        received={}
        for k,(_,_,*pattern)in keys.items():
            a={}if arm in ('B0','B1')else archive[match[k]]
            received[k]=project.deliver(post[k],a,arm,pattern)
        pack(sub/'delivery.z',received)
        launch('receive',sub/'delivery.z',sub/'answers.z')
        answers=unpack(sub/'answers.z')
        assert answers.keys()==keys.keys()
        write(sub/'scope.json',dump(dict(issued=len(keys),unique_sends=len(initial)if arm not in ('B0','B1')else 0,
            received=len(answers),bytes=sum(size(z)for z in received.values()))))
        print('done',arm,block,len(answers),flush=True)
    assert unpack(folder/'B2/saved.z')==unpack(folder/'B3/saved.z')
    assert unpack(folder/'B2/answers.z')==unpack(folder/'B3/answers.z')
    if block=='qualify':
        assert 'stop.json'in unpack(folder/'B3/send/result.z')['special']
    write(folder/'steps.json',dump(timing))
if __name__=='__main__':
    run(sys.argv[1],Path(sys.argv[2]).resolve(),Path(sys.argv[3]).resolve())