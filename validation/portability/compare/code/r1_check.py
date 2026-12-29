"""Read-only independent audit. No experiment, pandas or product imports."""
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal,localcontext
from itertools import combinations
import base64,hashlib,csv,gzip,random,math,json,sys,io
ROOT=Path(__file__).resolve().parents[1]
S=(32,128,512)
EVENT=('intact','reorder_after_save','score_exchange_after_save','stored_count_change','input_missing')
def enc(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
def h(b):return hashlib.sha256(b).hexdigest()
def rd(f):return json.loads(f.read_bytes())
def tab(f):return list(csv.DictReader(io.StringIO(f.read_text(encoding='utf-8'))))
def key(seed,n):
    # Use integer draws and enumerate eligible unordered pairs by sorted cells.
    r=random.Random(seed)
    for attempt in range(1,1001):
        prevalence=[5,20,50,80,95][r.randrange(5)]
        share=[0,40,80][r.randrange(3)]
        family=r.randrange(4)
        def number(label):
            if family==1:return [0,1,10,45,49,50,50,51,60,90,99,100][r.randrange(12)]
            if family==2:return r.randrange(11)*10
            if family==3 and not r.randrange(2):return label*100
            return r.randrange(101)
        seq=[];cells={}
        for i in range(n):
            label=int(r.randrange(100)<prevalence)
            left=number(label)
            right=left if r.randrange(100)<share else number(label)
            seq.append((left,right,label))
            cells.setdefault((label, int(left>=50),int(right>=50)),i)
        swaps=[tuple(sorted((cells[u,v,1],cells[u,v,0])))for u in (0,1)for v in (0,1)if (u,v,1)in cells and (u,v,0)in cells]
        if swaps:
            return seq,min(swaps),[prevalence,share,['grid','edge','coarse','poles'][family],attempt]
    raise AssertionError('population')
def spec_meta(model):
    return dict(task='synthetic-binary',cohort='synthetic',positive_definition='label=1',unit='widget',window='fixed',split='test',
        model=model,checkpoint='fixed',fold='one',seed='fixed',precision='binary64',scale='probability',transform='identity')
def inputs(seq,swap):
    def base(b):return base64.b64encode(b).decode()
    def scores(z):return base(('observation_id,score\n'+''.join(f'{k:05d},{v/100:.2f}\n'for k,v in z)).encode())
    labels=base(('observation_id,y_true\n'+''.join(f'{i:05d},{v[2]}\n'for i,v in enumerate(seq))).encode())
    right=[v[1]for v in seq]
    spec=dict(meta=[spec_meta('base'),spec_meta('alternative')],cutoffs=['0.50','0.50'],allow=['model','scores'])
    files={'0/scores.csv':scores((k,x[0])for k,x in enumerate(seq)),'1/scores.csv':scores(enumerate(right)),
           '0/labels.csv':labels,'1/labels.csv':labels,'spec.json':base(enc(spec))}
    original=h(enc(files));expected={'intact':original,'stored_count_change':original}
    expected['input_missing']=h(enc({k:v for k,v in files.items()if not k.startswith('1/')}))
    files['1/scores.csv']=scores(reversed(list(enumerate(right))))
    expected['reorder_after_save']=h(enc(files))
    i,j=swap
    right[i],right[j]=right[j],right[i]
    files['1/scores.csv']=scores(enumerate(right))
    expected['score_exchange_after_save']=h(enc(files))
    assert len(set(expected.values()))==4
    return expected
def changes(seq):
    bad=[set(),set()]
    for i,r in enumerate(seq):
        for a in (0,1):
            if (r[a]>49)!=r[2]:bad[a].add(i)
    add,drop=bad[1]-bad[0],bad[0]-bad[1]
    events=[[f'{k:05d}'for k in sorted(g)if seq[k][2]==t]for t in (1,0)for g in (add,drop)]
    return events,[len(bad[0]),len(bad[1]),len(add),len(drop)]
def seedmap(plan):
    x=random.Random(plan['master_seed'])
    values={(s,i):x.getrandbits(128)for s in S for i in range(1371)}
    assert len(set(values.values()))==4113 and h(enc([[s,i,v]for (s,i),v in values.items()]))==plan['allocation']
    return values
def review(packet,seeds):
    obs=defaultdict(dict)
    for z in packet['rows']:
        d=obs[z['n'],z['index']]
        assert z['state']not in d
        d[z['state']]=z
    assert len(packet['source'])==len(obs)
    for source in packet['source']:
        n,i=source['n'],source['index']
        seq,swap,attributes=key(seeds[n,i],n)
        assert attributes==[source[k]for k in ('prevalence','shared','family','attempts')]
        assert source['positives']==sum(v[2]for v in seq)
        expected=inputs(seq,swap)
        assert expected['intact']==source['source']
        correct,totals=changes(seq)
        alt=seq.copy()
        for r,c in [swap,swap[::-1]]:alt[r]=(seq[r][0],seq[c][1],seq[r][2])
        changed,count=changes(alt)
        assert count==totals and sum(len(set(a)^set(b))for a,b in zip(changed,correct))==2
        assert set(obs[n,i])==set(EVENT)
        for state in EVENT:
            r=obs[n,i][state];assert r['post']==expected[state]
            assert set(r['answers'])=={'B2','B6'}
            rec=dict(n=n,index=i,state=state)
            for arm,t in r['answers'].items():
                if t['events']is not None:
                    assert all(len(events)==len(set(events))for events in t['events'])
                exact=t['events']==correct and t['status']=='accepted'
                hold=state=='stored_count_change'
                expect={'intact':'passed','input_missing':'partial','stored_count_change':'not_run'}.get(state,'failed')
                why='total_identity'if arm=='B2'else 'invalid_run'
                right=exact if not hold else (t['status']=='blocked'and t['reason']==why and t['events']is None)
                details={'success':int(exact),'semantic':int(right),'replay_correct':int(t['replay']==expect),
                         'wrong':int(t['events']is not None and t['events']!=correct),
                         'unsafe':int((t['replay']=='passed'and state!='intact')or(hold and t['events']is not None))}
                if right and not hold:
                    assert t['totals']==totals
                    if t['replay']==expect:assert t['sides']==['passed',{'passed':'passed','partial':'missing','failed':'failed'}[expect]]
                if hold and arm=='B2':assert t['candidate']==correct and t['raw_replay']=='failed'
                for name,value in details.items():rec[arm+'_'+name]=value
            yield rec
def frequency(n,k,x):
    with localcontext()as ctx:
        ctx.prec=55
        u=Decimal(str(x));p=(1-u)**n
        value=p
        for i in range(k):
            p=p*(n-i)*u/((i+1)*(1-u));value+=p
        return value
def high(n,k):
    if k==n:return 1.
    left=0;right=1.
    for i in range(59):
        mid=(left+right)/2
        if frequency(n,k,mid)*60<1:right=mid
        else:left=mid
    return right
def check_files(root=ROOT):
    records={};sources=set()
    plan=rd(root/'checks/r1_plan.json')
    seeds=seedmap(plan)
    with gzip.open(root/'receipts/R1.jsonl.gz','rb')as z:
        for raw in z:
            packet=json.loads(raw)
            for a in packet['source']:sources.add(a['source'])
            for d in review(packet,seeds):
                key=(d['n'],d['index'],d['state'])
                assert key not in records;records[key]=d
    assert len(sources)==4113 and len(records)==20565
    obs=tab(root/'tables/r1_outcomes.csv')
    assert len(obs)==20565
    for a in obs:
        d=records[int(a['n']),int(a['index']),a['state']]
        assert all(a[k]==str(v) for k,v in d.items())
    cells=tab(root/'tables/r1_bounds.csv');assert len(cells)==3
    diffs={}
    for row in cells:
        n=int(row['n'])
        u=[tuple(records[n,i,state]['B6_success']-records[n,i,state]['B2_success']for state in EVENT)for i in range(1371)]
        plus=sum(max(z)>0 for z in u);minus=sum(min(z)<0 for z in u)
        assert (plus,minus)==(int(row['any_B6_only']),int(row['any_B2_only']))
        lo=-100*high(1371,minus);hi=100*high(1371,plus);delta=100*sum(map(sum,u))/(5*1371)
        assert max(abs(float(row[k])-x)for k,x in [('lo_pp',lo),('hi_pp',hi),('diff_pp',delta)])<1e-12
        assert int(row['pass_equivalence'])==int(hi<1 and lo>-1)
        diffs[n]=(lo,delta,hi)
    return dict(n=4113,observations=20565,checked_responses=41130,exact_bounds=diffs)
if __name__=='__main__':
    if not __debug__:raise RuntimeError
    print(json.dumps(check_files()))
