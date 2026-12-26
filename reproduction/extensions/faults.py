# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Blinded checks of deterministic synthetic inputs. No participant data.
"""
import hashlib,itertools,sys,time
from pathlib import Path
import pandas as pd

METHODS=('inner','checked','audit')
def fixture(n,seed,case):
    # Scores have at most two decimal places. Use integers for the expected result.
    def create(j):
        left=(37*j+11*seed+7)%101
        right=(53*j+19*seed+3)%101
        y=int((23*j+17*seed)%47<22)
        return f'{j:05}',left,right,y
    items=[create(i) for i in range(n)]
    cut=60 if case in ('allowed_cutoff','cutoff') else 50
    old=[(k,p,y) for k,p,q,y in items]
    new=[(k,p if case=='allowed_cutoff' else q,y) for k,p,q,y in items]
    expected=[(a[0],a[1]>=50,b[1]>=cut,a[2]) for a,b in zip(old,new,strict=True)]
    j=(seed*17+5)%n
    k,p,y=new[j]
    if case=='missing_key':new.pop(j)
    if case=='duplicate_key':new.append(new[j])
    if case=='label':new[j]=(k,p,1-y)
    if case=='reordered_before':new.reverse()
    m=dict(task='synthetic-binary',cohort='synthetic',positive_definition='label=1',
        unit='batch' if case=='shared_false_unit' else 'widget',window='fixed',
        split='test',model='base',checkpoint='fixed',fold='one',seed=str(seed),
        precision='binary64',scale='probability',transform='identity')
    meta=dict(m)
    allowed=('scores',)
    if case=='scale':meta['scale']='real'
    if case=='split':meta['split']='external'
    if case in ('model','allowed_model'):meta['model']='alternative'
    if case=='allowed_model':allowed=('model','scores')
    if case=='allowed_cutoff':allowed=('cutoff',)
    post=None
    if case in ('changed_bytes','reordered_after'):
        changed=list(new)
        if case=='changed_bytes':changed[j]=(k,0 if p>=50 else 100,y)
        else:changed.reverse()
        post=changed
    return [(old,m,50),(new,meta,cut)],post,allowed,expected
def scores(rows):
    return [dict(observation_id=k,score=f'{x/100:.2f}') for k,x,y in rows]
def create_input(s,directory,setup,post):
    directory.mkdir()
    inputs=[]
    for b,(values,meta,cutoff) in enumerate(setup):
        here=directory/str(b)
        here.mkdir()
        s.write(here/'scores.csv',scores(values))
        s.write(here/'labels.csv',[dict(observation_id=k,y_true=y) for k,x,y in values])
        inputs.append((here,dict(meta),f'{cutoff/100:.2f}'))
    if post is not None:
        s.write(directory/'post.csv',scores(post))
    return inputs
def hashes(path):
    return tuple(hashlib.sha256((path/n).read_bytes()).hexdigest() for n in ('scores.csv','labels.csv'))
class Stop(Exception):pass
def side(path,cut,strict):
    x=pd.read_csv(path/'scores.csv',dtype={'observation_id':'string'})
    y=pd.read_csv(path/'labels.csv',dtype={'observation_id':'string'})
    if strict:
        if x.observation_id.duplicated().any() or y.observation_id.duplicated().any():
            raise Stop('duplicate_key')
        if set(x.observation_id)!=set(y.observation_id):raise Stop('missing_key')
    z=x.merge(y,on='observation_id',how='inner',validate='one_to_one' if strict else None)
    z['decision']=z.score>=float(cut)
    return z
def join(inputs,declared,strict):
    a,b=(side(root,cut,strict) for root,m,cut in inputs)
    flags=None
    if strict:
        if set(a.observation_id)!=set(b.observation_id):raise Stop('missing_key')
        flags='one_to_one'
    tab=a.merge(b,on='observation_id',how='inner',validate=flags,suffixes=('_l','_r'))
    if strict:
        if not tab.y_true_l.equals(tab.y_true_r):raise Stop('label')
        (_,m,cl),(_,q,cr)=inputs
        mismatches={k for k in m if m[k]!=q[k]}
        if cl!=cr:mismatches.add('cutoff')
        if not tab.score_l.equals(tab.score_r):mismatches.add('scores')
        diff=mismatches-set(declared)
        if diff:raise Stop(','.join(sorted(diff)))
    u,v=tab.decision_l!=tab.y_true_l,tab.decision_r!=tab.y_true_l
    total=(len(tab),int(u.sum()),int(v.sum()),int((~u&v).sum()),int((u&~v).sum()))
    decisions=list(zip(tab.observation_id,tab.decision_l,tab.decision_r,tab.y_true_l))
    return total,decisions
def pandas_initial(inputs,declared,checked):
    try:
        baseline=tuple(hashes(d) for d,m,c in inputs) if checked else None
        record=join(inputs,declared,checked)
        return 'ok',record,baseline
    except Stop as e:return str(e),None,None
def pandas_finish(inputs,declared,stage,checked):
    issue,record,baseline=stage
    if not checked:return issue,'unavailable',record
    if issue!='ok':return issue,'not_checked',record
    if baseline!=tuple(hashes(d) for d,m,c in inputs):return 'integrity','failed',record
    if record!=join(inputs,declared,True):return 'integrity','failed',record
    return 'ok','passed',record
def package_initial(spa,inputs):
    records=[]
    try:
        for root,m,cutoff in inputs:
            spa.register(root,m)
            rows=spa.apply(spa.load_scores(root),spa.freeze(cutoff=cutoff,reason='fixed synthetic trial'))
            records.append(spa.evaluate(rows,spa.load_labels(root),out=root/'saved'))
    except spa.AuditError as e:
        if str(e).startswith('duplicate ID at row '):return None
        raise
    return records
def package_finish(spa,inputs,declared,records):
    if records is None:return 'duplicate_key','not_checked',None
    report=spa.audit_report(*(r.path for r in records),allow_changes=declared,replay_inputs=tuple(q[0] for q in inputs))
    replay=report['replay']['status']
    if report['status']=='blocked':
        issues=report['eligibility']['issues']
        if len(issues)!=1:raise ValueError('ambiguous synthetic alert')
        f=issues[0]
        cause={'id_mismatch':'missing_key','label_mismatch':'label'}.get(f['code'])
        if f['code']=='undeclared_or_protected':cause=','.join(f['fields'])
        if not cause:raise ValueError('unknown eligibility finding')
        return cause,replay,None
    ca,cb=records
    flow=report['movement']['threshold_errors']['total']
    total=(report['eligibility']['n'],*[sum(report[side]['metrics'][kind]['value'] for kind in ('fn','fp')) for side in ('left','right')],
           flow['introduced'],flow['resolved'])
    convert=lambda r:dict(zip(r.rows.scores.ids,r.rows.decisions))
    a,b=convert(ca),convert(cb)
    d=[(k,a[k],b[k],ca.labels.values[k]) for k in a]
    if report['status']=='review' and replay=='failed' and report['replay']['sides']['right']['stage']=='target':
        return 'integrity',replay,(total,d)
    if report['status']!='ok' or replay!='passed':raise ValueError('unexpected synthetic report')
    return 'ok',replay,(total,d)
def measure(s,method,inputs,allowed,dir):
    tick=time.perf_counter_ns
    start=tick()
    if method=='audit':stage=package_initial(s.spa,inputs)
    else:stage=pandas_initial(inputs,allowed,method=='checked')
    mid=tick()
    # The harness alone handles the post-registration injection.
    if (dir/'post.csv').exists():
        (inputs[1][0]/'scores.csv').write_bytes((dir/'post.csv').read_bytes())
    resume=tick()
    if method=='audit':verdict=package_finish(s.spa,inputs,allowed,stage)
    else:verdict=pandas_finish(inputs,allowed,stage,method=='checked')
    end=tick()
    return verdict,mid-start+end-resume
def run(s,tmp,out):
    trials=[];costs=[]
    plan=s.PLAN
    orders=list(itertools.permutations(METHODS))
    cases=[(group,c) for group in ('fault','valid','unobservable') for c in plan['scenarios'][group]]
    i=0
    for n in plan['sizes']:
        for j,seed in enumerate(plan['seeds']):
            # Rotate scenario order; do not use the expected cause in any check.
            for index in range(len(cases)):
                group,case=cases[(index+j)%len(cases)]
                setup,post,allowed,expected=fixture(n,seed,case)
                target='integrity' if case in ('reordered_after','changed_bytes') else case if group=='fault' else 'ok'
                old=sum(u!=y for k,u,v,y in expected)
                new=sum(v!=y for k,u,v,y in expected)
                add=sum(u==y!=v for k,u,v,y in expected)
                seen=(n,old,new,add,old+add-new)
                for position,method in enumerate(orders[j%6],1):
                    i+=1
                    path=tmp/str(i)
                    inputs=create_input(s,path,setup,post)
                    (cause,replay,record),ns=measure(s,method,inputs,allowed,path)
                    key=dict(n=n,seed=seed,scenario=case,group=group,method=method)
                    trials.append(dict(**key,expected='external_only' if group=='unobservable' else target,
                                cause=cause,alert=int(cause!='ok'),correct_reason=int(cause==target) if group=='fault' else None,
                                replay=replay,summary_matches=int(record[0]==seen) if record else None,
                                records_match=int(sorted(record[1])==expected) if record else None))
                    costs.append(dict(**key,order=position,elapsed_ns=ns))
        print('Synthetic trials completed for N =',n,flush=True)
    s.require(len(trials)==plan['targets']['method_trials'],'fault design')
    s.write(out/'trials.csv',trials)
    s.write(out/'times.csv',costs)
    s.save(out/'timing_environment.json',dict(pandas=pd.__version__,clock='perf_counter_ns',
        python=sys.version.split()[0],timer='initialization through verdict, excluding injection, generation, scoring and cleanup'))
