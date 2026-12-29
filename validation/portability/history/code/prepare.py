"""Freeze the sender pairs and the blinded comparator's reference. No candidate code."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import oracle
from files14 import *
from collections import Counter
def prepare(work,out,phase):
    assert phase in ('development','validation')
    assert not work.exists()and not out.exists()
    room(work.parent)
    seeds=range(201,207)if phase=='development'else range(207,213)
    proof=[]
    for n in (32,128,512):
        for seed in seeds:
            rows=fixture(n,seed)
            orig=oracle.array(n,seed)
            assert len(rows)==n and {k:(a,b,y)for k,a,b,y in rows}==orig
            assert all(0<=a<=100 and 0<=b<=100 for k,a,b,y in rows)
            k=len({q[0]for q in rows});pos=sum(r[3]for r in rows)
            assert 0<pos<n==k
            e=oracle.expected(orig)
            z=dump(rows);w=dump(e)
            write(work/'source'/f'p{n}-{seed}.json',z)
            write(work/'truth'/f'p{n}-{seed}.json',w)
            proof.append(dict(sample=n,seed=seed,rows=k,positive=pos,negative=n-pos,tied_scores=sum(int(a==50)+int(b==50)for i,a,b,y in rows),
                input_digest=sha(z),answer_digest=sha(w),empty_sets=sum(not s for s in e),all_empty=int(not any(e))))
    assert len(proof)==18
    export(out,proof);return proof
if __name__=='__main__':
    dest=Path(sys.argv[1])
    p=prepare(dest/'inputs',dest/'basis.csv',sys.argv[2])
    print('Verified pairs',len(p),'total rows',sum(x['rows']for x in p),'empty component sets',sum(x['empty_sets']for x in p))