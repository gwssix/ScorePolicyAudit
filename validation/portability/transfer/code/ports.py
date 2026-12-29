"""EXP15 adapter entry points. Transport, judgments and scoring are separate."""
from pathlib import Path
import json,sys,tempfile
from files14 import dump,write,parse,get,EVENTS
from transport import direct,packet,restore,size
def activate(arm,origin):
    global faults,saved_pandas,evidence,spa,compare_runs
    if arm in ('B0','B1','B2','B3'):
        if str(origin) not in sys.path:sys.path.insert(0,str(origin))
        import faults,saved_pandas
        from event_source import evidence
        assert faults.pd.__version__=='3.0.3'
    if arm=='B6':
        import scorepolicyaudit as spa
        assert spa.__version__=='1.0.0'
    if arm=='B4':
        from nemo_evaluator.engine.comparison import compare_runs
def results(p,ins,names=('synthetic','synthetic')):
    # B4 conversion only. The sender's own matching score/label files are co-ordered.
    # Each problem has one repeat, including the duplicated-key stress condition.
    for i,(folder,m,c)in enumerate(ins):
        left=parse((folder/'scores.csv').read_bytes())
        right=parse((folder/'labels.csv').read_bytes())
        records=[]
        for s,t in zip(left,right):
            ok=(float(s['score'])>=float(c))==bool(int(t['y_true']))
            records.append(dict(problem_idx=int(s['observation_id']),repeat=0,reward=float(ok),
                metadata=dict(category=t['y_true'])))
        root=p/f'saved{i}'
        acc=sum(x['reward']for x in records)/len(records)
        write(root/'eval-qa.json',dump(dict(run_id=f'side{i}',benchmark=dict(name=names[i],
            scores={'accuracy':{'value':acc}}))))
        write(root/'results.jsonl',b''.join(map(dump,records)))
def retain(arm,p):
    return packet(p,lambda k:k.startswith('saved')or k.endswith('manifest.json')or k in ['pair.json','stop.json'])
def store(arm,p,ins,allow):
    if arm in ('B2','B3'):
        try:saved_pandas.save(faults,ins,allow,p/'pair.json')
        except ValueError as e:
            if str(e)not in ('missing_key','duplicate_key','label','model','cutoff','precision'):raise
            write(p/'stop.json',dump(dict(reason=str(e),stage='send_check')))
    elif arm=='B4':results(p,ins)
    elif arm=='B6':
        for i,(d,m,c)in enumerate(ins):
            try:
                spa.register(d,dict(m))
                pred=spa.apply(spa.load_scores(d),spa.freeze(cutoff=c,reason='fixed audit test'))
                spa.evaluate(pred,spa.load_labels(d),out=p/f'saved{i}')
            except spa.AuditError as e:
                if not str(e).startswith('duplicate ID at row '):raise
                write(p/'stop.json',dump(dict(reason='duplicate_key',stage='ingestion')))
                break
    else:raise ValueError(arm)
def response(status,stage,reason,events=None,replay='not_run',sides=None,**details):
    return dict(status=status,stage=stage,reason=reason,events=events,replay=replay,
        sides=sides or ['not_checked','not_checked'],**details)
def memory(arm,ins,allow):
    if any(not d.is_dir()for d,m,c in ins):
        return response('unavailable','fresh','missing_input',replay='unsupported')
    flag=arm=='B1'
    start=faults.pandas_initial(ins,allow,flag)
    issue,state,data=faults.pandas_finish(ins,allow,start,flag)
    if issue!='ok':return response('blocked','fresh',issue,replay='unsupported',within=state)
    totals,d=data
    return response('accepted','fresh','ok',evidence(d),'unsupported',within=state,paired=totals[0],
        totals=list(totals[1:]))
def saved(p,ins,allow,diagnostic=False):
    path=p/'pair.json';doc=get(path)
    if doc['allow']!=list(allow)or doc['spec']!=[[m,c]for _,m,c in ins]:
        return response('blocked','receipt_check','specification')
    total=doc['total']
    # Same identity required by S2 exchange.py. Fail closed, retain the reason.
    if total[1]-total[2]!=total[4]-total[3]:
        extra={}
        if diagnostic:
            t,state,sides=saved_pandas.receive(faults,ins,allow,path)
            extra=dict(raw_replay=state,raw_sides=sides,candidate=evidence(doc['decisions']))
        return response('blocked','receipt_check','total_identity',**extra)
    old,state,sides=saved_pandas.receive(faults,ins,allow,path)
    assert old==total
    if state=='failed'and all(v=='passed'for v in sides):
        return response('blocked','record_check','inconsistent_total',replay=state,sides=sides)
    return response('accepted','inputs' if state!='passed'else 'done',
        {'failed':'changed_input','partial':'missing_input','passed':'ok'}[state],
        evidence(doc['decisions']),state,sides,paired=total[0],totals=total[1:])
def compare(p,ins,allow):
    paths=[next((p/f'saved{i}').glob('*/record.json')).parent for i in (0,1)]
    roots=[folder if folder.is_dir() else None for folder,m,c in ins]
    complete=all(roots)
    rpt=spa.audit_report(*paths,allow_changes=allow,replay_inputs=roots if complete else None)
    gate=rpt['eligibility']
    if not gate['eligible']:
        issue=gate['issues'][0];reason=issue['code']
        return response('blocked','record_check'if reason=='invalid_run'else 'eligibility',reason,
            detail=issue.get('side')or ','.join(issue.get('fields',[])))
    cmp=spa.compare(*paths,allow_changes=allow)
    sets=[sorted(cmp[name])for name in EVENTS]
    total=rpt['movement']['threshold_errors']['total']
    counts=[int(sum(rpt[label]['metrics'][k]['value']for k in ('fn','fp')))for label in ('left','right')]
    counts.extend([total['introduced'],total['resolved']])
    state=rpt['replay']['status']
    if complete:sides=[rpt['replay']['sides'][s]['status']for s in ('left','right')]
    else:
        assert state=='not_checked'and roots.count(None)==1
        sides=['missing','missing'];idx=1-roots.index(None)
        with tempfile.TemporaryDirectory()as checkdir:
            obj=spa.replay(paths[idx],inputs=roots[idx],out=Path(checkdir))
            assert obj['status']=='PASS'
        sides[idx]='passed';state='partial'
    return response('accepted','inputs'if state!='passed'else 'done',
        {'failed':'changed_input','partial':'missing_input','passed':'ok'}[state],
        sets,state,sides,totals=counts)
def flip(report):
    if 'flip_report' not in report or not report['flip_report']:
        return response('unavailable','paired','no_flip_report',replay='unsupported',
            warnings=len(report.get('warnings',[])))
    f=report['flip_report']
    sets=[[]for _ in EVENTS]
    for j,field in enumerate(('regressions','improvements')):
        for item in f[field]:
            slot=(0 if str(item['category'])=='1'else 2)+j
            sets[slot].append(str(item['problem_idx']).zfill(5))
    return response('returned','paired','common_keys',[sorted(a)for a in sets],'unsupported',
        paired=f['summary']['n_paired'],changes=[f['summary'][k]for k in ('n_regressions','n_improvements')],
        warnings=len(report.get('warnings',[])),verdict=report['verdict'])
def receive(arm,p,diagnostic=False):
    if (p/'stop.json').exists():
        d=get(p/'stop.json')
        return response('blocked',d['stage'],d['reason'])
    if arm=='B4':
        return flip(compare_runs(p/'saved0/eval-qa.json',p/'saved1/eval-qa.json'))
    ins,allow=direct(p)
    if arm in ('B0','B1'):return memory(arm,ins,allow)
    if arm in ('B2','B3'):return saved(p,ins,allow,diagnostic)
    if arm=='B6':return compare(p,ins,allow)
    raise ValueError(arm)