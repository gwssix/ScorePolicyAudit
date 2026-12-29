"""Synthetic paired reliability population. Not a model of clinical practice."""
import random,itertools
from pathlib import Path
import json,base64
from files14 import dump,sha
from exact import SIZES,STATES,N
import project
def design(state):
    return ('core',state,'-' if state=='intact'else 'right','right' if state=='input_missing'else '-')
def stream(master):
    rng=random.Random(master)
    return {(n,i):rng.getrandbits(128)for n in SIZES for i in range(N)}
def generate(n,seed):
    rng=random.Random(seed)
    for attempt in range(1,1001):
        prev=rng.choice((5,20,50,80,95))
        share=rng.choice((0,40,80))
        kind=rng.choice(('grid','edge','coarse','poles'))
        def one(y):
            if kind=='edge':return rng.choice((0,1,10,45,49,50,50,51,60,90,99,100))
            if kind=='coarse':return 10*rng.randrange(11)
            if kind=='poles':return (100*y if rng.randrange(2)==0 else rng.randrange(101))
            return rng.randrange(101)
        d=[];seen=set()
        for j in range(n):
            y=int(rng.randrange(100)<prev)
            a=one(y);b=a if rng.randrange(100)<share else one(y)
            seen.add((y,a>=50,b>=50))
            d.append((str(j).zfill(5),a,b,y))
        if any((t,a,not b)in seen for t,a,b in seen):return d,dict(prevalence=prev,shared=share,family=kind,attempts=attempt)
    raise ValueError('invalid configuration, never replace a post-result sample')
def build(n,seed):
    seq,meta=generate(n,seed)
    orig,normal=project.before(n,seed,design('intact'),custom=seq)
    assert orig==normal
    post={}
    for state in STATES:
        if state in ('intact','stored_count_change'):post[state]=normal
        else:
            source,post[state]=project.before(n,seed,design(state),custom=seq)
            assert orig==source
    return orig,post,seq,meta
def truth(seq):
    out=[[]for _ in range(4)]
    for k,a,b,t in seq:
        if a>=50>b:out[0 if t else 3].append(k)
        if b>=50>a:out[1 if t else 2].append(k)
    return out
def grade(arm,state,r,keys):
    expected={'intact':'passed','input_missing':'partial','stored_count_change':'not_run'}.get(state,'failed')
    success=int(r.get('events')==keys and r['status']=='accepted')
    if state=='stored_count_change':
        right=r['status']=='blocked' and r['events']is None and r['reason']==('invalid_run'if arm=='B6'else'total_identity')
    else:right=bool(success)
    return dict(success=success,semantic=int(right),replay_correct=int(expected==r['replay']),wrong=int(r['events']is not None and r['events']!=keys),
           unsafe=int(r['replay']=='passed'and state!='intact' or state=='stored_count_change'and r['events']is not None))
def pack_key(n,i,state,iteration):
    return sha(dump([n,i,state,iteration,'arbitrary-ticket']))[:20]