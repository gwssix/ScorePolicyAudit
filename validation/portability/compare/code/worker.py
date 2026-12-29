"""Process one synthetic batch for one arm. Input has no design or scoring key."""
import sys,os,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import ports
from transport import pack,unpack,restore,direct
def batch(op,arm,origin,incoming,out):
    assert arm in ('B0','B1','B2','B3','B4','B6')
    assert op in ('send','receive')
    ports.activate(arm,origin)
    result={}
    for ticket,body in unpack(incoming).items():
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            restore(p,body)
            if op=='send':
                ports.store(arm,p,*direct(p))
                result[ticket]=ports.retain(arm,p)
            else:
                result[ticket]=ports.receive(arm,p,diagnostic=True)
    pack(out,result)
    if arm=='B3':
        with open('calls.log','a',encoding='ascii')as f:f.write(op+' '+str(len(result))+'\n')
    print(arm,op,len(result))
if __name__=='__main__':
    op,arm,origin,incoming,out=sys.argv[1:]
    batch(op,arm,Path(origin).resolve(),Path(incoming).resolve(),Path(out).resolve())