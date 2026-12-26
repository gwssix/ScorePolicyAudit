# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Check the challenge set independently of all three detectors."""
import collections,sys,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from faults import fixture

def must(value):
    if not value:raise ValueError('unexpected challenge definition')
def main():
    plan=json.loads((Path(__file__).with_name('plan.json')).read_bytes())
    tracked=collections.Counter()
    cases=sum(plan['scenarios'].values(),[])
    for n in plan['sizes']:
        for seed in plan['seeds']:
            (original,normal),_,default,_=fixture(n,seed,'clean')
            (left,reference,_),(right,alternative,_)=original,normal
            must(len(left)==len(right)==len(set(x[0] for x in left))==n)
            must([x[0] for x in left]==[x[0] for x in right] and [x[2] for x in left]==[x[2] for x in right])
            must(reference==alternative and reference['unit']=='widget' and reference['split']=='test')
            for case in cases:
                ((lhs,meta,c),(rhs,data,d)),post,allowed,expected=fixture(n,seed,case)
                must(c==50 and lhs==left)
                attr={'scale':('scale','real'),'split':('split','external'),'model':('model','alternative'),
                      'allowed_model':('model','alternative'),'shared_false_unit':('unit','batch')}.get(case)
                must(data==(reference if attr is None else dict(reference,**{attr[0]:attr[1]})))
                must(meta==(reference if case!='shared_false_unit' else data))
                must(set(allowed)==({'cutoff'} if case=='allowed_cutoff' else {'model','scores'} if case=='allowed_model' else {'scores'}))
                must(d==(60 if case in ('allowed_cutoff','cutoff') else 50))
                match=left if case=='allowed_cutoff' else right
                actual=collections.Counter(rhs);base=collections.Counter(match)
                if case=='duplicate_key':must(len(rhs)==n+1 and len(actual)==n and not base-actual)
                elif case=='missing_key':must(len(rhs)==n-1 and not actual-base)
                elif case=='label':
                    must([x[:2] for x in rhs]==[x[:2] for x in match] and sum(a[2]!=b[2] for a,b in zip(rhs,match))==1)
                elif case=='reordered_before':must(actual==base and rhs!=match)
                else:must(rhs==match)
                if case=='changed_bytes':
                    must([x[0] for x in post]==[x[0] for x in right])
                    must(sum((a[1]>=d)!=(b[1]>=d) for a,b in zip(post,right))==1)
                elif case=='reordered_after':must(sorted(post)==sorted(right) and post!=right)
                else:must(post is None)
                ref=[(k,p>=c,b[1]>=d,y) for (k,p,y),b in zip(lhs,match)]
                must(ref==expected)
                tracked[case]+=1
    must(set(tracked.values())=={36} and len(tracked)==14)
    print(json.dumps(dict(designs=dict(tracked),total=sum(tracked.values()),trials=3*sum(tracked.values())),sort_keys=True))
if __name__=='__main__':main()
