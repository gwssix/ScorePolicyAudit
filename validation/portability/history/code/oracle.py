"""EXP14 independent integer oracle. No sender, recipient, wheel or stored summaries."""
from itertools import combinations
import hashlib,json
SIZES=(32,128,512)
PRIMARY=('intact','reorder_after_save','score_exchange_after_save','stored_count_change','input_missing')
FAULTS=('missing_key','duplicate_key','label_change','undeclared_model','undeclared_cutoff','precision_change')
STATES=PRIMARY+FAULTS+('common_unit',)
SIDE=('left','right')
def designs(phase):
    assert phase in ('development','validation')
    for c in STATES:
        yield ('core',c,'both' if c=='common_unit' else '-' if c=='intact' else 'right','right' if c=='input_missing' else '-')
    if phase=='validation':
        for c in PRIMARY[1:]+FAULTS:
            yield 'mirror',c,'left','left' if c=='input_missing' else '-'
        for c in ('undeclared_model','undeclared_cutoff'):
            for x in SIDE:
                for y in SIDE:yield 'combined',c,x,y
def array(n,seed):
    # Arithmetic recurrence independent of the sender's indexed formula.
    a,b,t=(11*seed+7)%101,(19*seed+3)%101,(17*seed)%47
    r={}
    for i in range(n):
        r[str(i).zfill(5)]=(a,b,int(t<=21))
        a,b,t=(a+37)%101,(b+53)%101,(t+23)%47
    return r
def expected(d,limits=(50,50)):
    cells=[set()for _ in range(4)]
    for k,(a,b,y) in d.items():
        l=int(a>=limits[0]);r=int(b>=limits[1])
        if l==r:continue
        slot={(1,0,1):0,(0,1,1):1,(0,1,0):2,(1,0,0):3}[l,r,y]
        cells[slot].add(k)
    return [sorted(l)for l in cells]
def matrices(d):
    return [[sum(y==t and (row[i]>=50)==p for *row,y in d.values())for t,p in [(1,1),(1,0),(0,1),(0,0)]]for i in (0,1)]
def exchange(d,side,same=True):
    s=SIDE.index(side)
    for a,b in combinations(d,2):
        v,w=d[a],d[b]
        if v[2]!=w[2] or (v[s]<50)==(w[s]<50) or ((v[1-s]<50)==(w[1-s]<50))!=same:continue
        out=d.copy()
        out[a]=tuple(w[i] if i==s else e for i,e in enumerate(v))
        out[b]=tuple(v[i] if i==s else e for i,e in enumerate(w))
        assert matrices(d)==matrices(out)
        e,f=expected(d),expected(out)
        assert (list(map(len,e))==list(map(len,f)))==same
        assert sum(len(set(g)^set(h))for g,h in zip(e,f))==2
        return out
    return None
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def key(n,seed,pattern):
    group,state,side,missing=pattern
    return (n,seed,group,state,side,missing)
def case(n,seed,pattern):
    group,c,side,missing=pattern
    x=array(n,seed)
    current=exchange(x,side) if c=='score_exchange_after_save' else x
    valid=c in PRIMARY
    original=expected(x)if valid else None
    actual=expected(current) if valid and current is not None and missing=='-' else None
    return dict(possible=current is not None,primary=group=='core' and valid,past_valid=valid,original=original,
        actual=actual,both_inputs=missing=='-' and c not in ('reorder_after_save','score_exchange_after_save'),
        receipt_valid=valid and c!='stored_count_change',contract_invalid=c in FAULTS,external_error=c=='common_unit')
def prediction(state,level,missing='-'):
    # An information-availability expectation, separate from the numerical answer.
    c=state
    invalid=c in FAULTS
    if level<=2:return 'undetermined','no_keys','not_checked'
    if level==3:
        return ('blocked','summary_conflict','not_checked') if c=='stored_count_change' else ('undetermined','no_keys','not_checked')
    if level==4:
        if c in ('missing_key','duplicate_key','label_change','stored_count_change'):return 'blocked','withheld','not_checked'
        return 'undetermined','conditional','not_checked'
    if invalid or c=='stored_count_change':return 'blocked','withheld','not_run'
    return 'accepted','returned',('partial' if missing!='-' else 'failed' if c in ('reorder_after_save','score_exchange_after_save') else 'passed')
def prepare(phase):
    assert phase in ('development','validation')
    seeds=range(201,207) if phase=='development'else range(207,213)
    return {key(n,s,p):case(n,s,p) for n in SIZES for s in seeds for p in designs(phase)}
def handchecks():
    fixture={'A':(50,49,1),'B':(20,50,1),'C':(49,50,0),'D':(91,30,0),
             'E':(49,20,1),'F':(90,67,0),'G':(0,0,0),'H':(100,50,1)}
    assert expected(fixture)==[['A'],['B'],['C'],['D']]
    assert matrices(fixture)==[[2,2,2,2],[2,2,2,2]]
    assert expected({'A':(50,50,1)})==[[],[],[],[]]
    assert expected({'B':(49,50,1)},(50,60))==[[],[],[],[]]
    assert exchange({'A':(50,50,1)},'left')is None
    for side in SIDE:
        for same in (True,False):assert exchange(fixture,side,same) is not None
    return True
