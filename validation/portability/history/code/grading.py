"""Score the blinded outputs in a separate process with the fixed integer oracle."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from files14 import *
import oracle as g
from collections import defaultdict, Counter
import statistics
from decimal import Decimal
from fractions import Fraction
ROOT=Path(__file__).resolve().parents[1]
def index(k):
    assert ('level' in k)!=('layer' in k)
    return (k['series'],k['state'],k['side'],k['missing'],int(k['level'] if 'level' in k else k['layer']))
def reference_display(n,seed,r,truth,answer):
    # An independent check of the numerical claims made at lower levels on valid historical cases.
    obj=answer['report'];layer=int(r['level'])
    if not truth['past_valid'] or layer not in [1,2,3]:return
    d=g.array(n,seed)
    m=g.matrices(d)
    stale=r['state']=='stored_count_change'
    if stale:
        k=g.SIDE.index(r['side']);m[k][2]+=1;m[k][3]-=1
    if layer==1:
        stats=[]
        for a,b,c,f in m:
            stats.append([round(Fraction(100*v,p),2)for v,p in ((a+f,n),(a,a+b),(f,c+f))])
        assert [Fraction(q)for q in obj]==[w-v for v,w in zip(*stats)]
    if layer==2:
        bounds=[]
        for err,corr in [(1,0),(2,3)]:
            a=m[0][err];b=m[1][err];count=a+m[0][corr]
            shared_min=max(0,a+b-count);shared_max=min(a,b)
            bounds.extend([[b-shared_max,b-shared_min],[a-shared_max,a-shared_min]])
        assert obj==bounds
    if layer==3 and not stale:
        new,fixed,fp,old=map(len,truth['original'])
        assert obj==[new,fixed,m[0][1]-fixed,fp,old,m[0][2]-old]
def validate_state(r,expected,obs,truth):
    n,seed=int(r['n']),int(r['seed']);layer=int(r['level']);state=r['state']
    assert truth['primary']==bool(int(expected['primary']))
    for k in ('eligibility','replay'):assert obs[k]==expected[k],(k,state,layer,obs[k],expected[k])
    original=truth['original']
    if obs['basis']=='proved_empty':assert original is not None and not any(original)
    else:
        assert (obs['events']is not None)==(expected['membership_rule'] in ('conditional','returned'))
    if truth['past_valid']:
        reference_display(n,seed,r,truth,obs)
        if layer in [4,5]:assert obs['candidate']==original
        if obs['events']is not None:assert obs['events']==original
        if layer==5 and state!='stored_count_change':
            assert obs['current']==truth['actual']
            for side in g.SIDE:
                required='missing'if side==r['missing'] else 'failed'if state in g.PRIMARY[1:3] and side==r['side'] else 'passed'
                assert obs[side]==required
            assert obs['file']==('missing' if state=='input_missing'else 'different' if state in g.PRIMARY[1:3] else 'same')
    if layer==5:
        why={'intact':'ok','reorder_after_save':'input_mismatch','score_exchange_after_save':'input_mismatch',
           'input_missing':'missing_input','stored_count_change':'invalid_run','missing_key':'id_mismatch',
           'duplicate_key':'duplicate_key','label_change':'label_mismatch','common_unit':'ok'}.get(state,'undeclared_or_protected')
        assert obs['reason']==why,(state,obs['reason'])
        if state in ['undeclared_model','undeclared_cutoff','precision_change']:
            assert obs['finding']=={'undeclared_model':'model','undeclared_cutoff':'cutoff','precision_change':'precision'}[state]
        if state in ('duplicate_key','stored_count_change'):assert obs['finding']==r['side']
        if state=='common_unit':assert obs['file']=='same'and obs['events']==g.expected(g.array(n,seed))
    if obs['current']is not None and truth['past_valid']:
        assert obs['events']==original
    if obs['events']is not None:
        sets=obs['events'];assert len(sets)==4 and all(z==sorted(set(z))for z in sets)
    if not truth['both_inputs']:assert obs['replay']!='passed'
def grade(r,obs,truth,expected):
    base={k:v for k,v in r.items() if k not in ('local_ref','content_digest')}
    base['eligible_design']=int(truth['primary'])
    if not truth['possible']:
        assert obs is None
        return None
    assert obs is not None
    validate_state(r,expected,obs,truth)
    orig=truth['original'];events=obs['events'];curr=obs['current'];raw=obs['candidate']
    informative=orig is not None and any(orig)
    b=obs['eligibility']=='blocked';accept=obs['eligibility']=='accepted'
    valid=truth['past_valid'];primary=truth['primary']
    ok=valid and events is not None and events==orig
    missing_both=int(r['level'])<5 or not truth['both_inputs']
    raw_counts=obs['report']
    full_count=([raw_counts[i]for i in (0,1,3,4)]if int(r['level'])==3 and raw_counts is not None
               else list(map(len,events))if events is not None else None)
    def iset(x):
        return ''if x is None or not valid else int(x==orig)
    result=dict(base,primary=int(primary),historical_valid=int(valid),
        primary_nonempty=int(primary and informative),empty_components=sum(not s for s in orig)if valid else '',
        eligibility=obs['eligibility'],stage=obs['stage'],reason=obs['reason'],detail=obs['finding'],
        reported_sets=obs['basis'],exact_sets=int(ok)if valid else '',four_counts_returned=int(full_count is not None),
        counts_exact=int(full_count==list(map(len,orig)))if valid and full_count is not None else '',
        candidate_only_check=iset(raw),abstained_sets=int(valid and events is None),
        wrong_sets=int(valid and events is not None and events!=orig),technical_failure=0,
        valid_receipt=int(truth['receipt_valid']),false_block=int(truth['receipt_valid']and b),
        ineligible_origin=int(not valid),invalid_accept=int(not valid and accept),
        detectable_invalid=int(truth['contract_invalid']),detectable_accepted=int(truth['contract_invalid']and accept),
        common_wrong_unit=int(truth['external_error']),semantically_false_accept=int(truth['external_error']and accept),
        corrupted_aggregate=int(r['state']=='stored_count_change'),
        rejected_corruption=int(r['state']=='stored_count_change'and b),
        disposition_unverified=int(obs['eligibility']=='undetermined'),no_two_originals=int(missing_both),
        false_both=int(missing_both and obs['replay']=='passed'),replay=obs['replay'],
        left_replay=obs['left'],right_replay=obs['right'],file_match=obs['file'],
        fresh_matches_original=iset(curr),
        fresh_counts_equal=int(list(map(len,curr))==list(map(len,orig)))if curr is not None and valid else '',
        fresh_set_diff=sum(len(set(x)^set(y))for x,y in zip(curr,orig))if curr is not None and valid else '',
        answer_exact_nonempty=int(ok and informative))
    for i,k in enumerate(EVENTS):
        result[k+'_n']=len(orig[i])if valid else ''
        result[k+'_different']=len(set(events[i])^set(orig[i]))if events is not None and valid else ''
    return result


def summarize(rr):
    def total(k):return sum(int(r[k]or 0)for r in rr)
    def how(k,t):return sum(r[k]==t for r in rr)
    samples=len(rr)
    v=total('historical_valid')
    eq=total('exact_sets')
    assert eq+total('abstained_sets')+total('wrong_sets')+total('technical_failure')==v
    return dict(trials=samples,past_valid=v,sets_exact=eq,sets_fraction=format(eq/v,'.15g') if v else 'NA',
        abstained=total('abstained_sets'),wrong=total('wrong_sets'),faults=total('technical_failure'),
        primary_nonempty=total('primary_nonempty'),exact_nonempty=total('answer_exact_nonempty'),
        counts_correct=total('counts_exact'),candidate_exact=total('candidate_only_check'),
        accepted=how('eligibility','accepted'),blocked=how('eligibility','blocked'),undetermined=total('disposition_unverified'),
        intact_eligibility=total('valid_receipt'),false_blocks=total('false_block'),
        invalid_origin=total('ineligible_origin'),accepted_invalid=total('invalid_accept'),
        internal_invalid=total('detectable_invalid'),accepted_internal_invalid=total('detectable_accepted'),
        shared_wrong=total('common_wrong_unit'),accepted_shared=total('semantically_false_accept'),
        stale=total('corrupted_aggregate'),stale_blocked=total('rejected_corruption'),
        passed=how('replay','passed'),partial=how('replay','partial'),failed=how('replay','failed'),
        not_run=how('replay','not_run'),unchecked=how('replay','not_checked'),lacking_pair=total('no_two_originals'),
        false_both=total('false_both'),current_count_match=total('fresh_counts_equal'),
        current_set_match=total('fresh_matches_original'),current_evaluated=sum(r['fresh_matches_original']!=''for r in rr),
        bytes_min=min(int(r['logical_bytes'])for r in rr),bytes_median=statistics.median(int(r['logical_bytes'])for r in rr),
        bytes_max=max(int(r['logical_bytes'])for r in rr))
def summarize_all(parsed,out):
    groups=defaultdict(list)
    for r in parsed:
        for tag in ([r['series']]+(['primary'] if r['primary'] else [])):
            groups[tag,'all','all','all','all',r['level']].append(r)
            groups[tag,r['state'],r['side'],r['missing'],'all',r['level']].append(r)
            if tag=='primary':groups[tag,'all','all','all',r['n'],r['level']].append(r)
    ag=[]
    for (g,case,side,missing,n,level),lst in groups.items():
        ag.append(dict(series=g,state=case,side=side,missing=missing,n=n,level=level,**summarize(lst)))
    export(out/'summary.csv',ag)
    export(out/'primary.csv',[r for r in ag if r['series']=='primary'and r['state']==r['n']=='all'])
    counts=Counter((r['series'],r['state'],r['side'],r['missing'],r['level'],r['stage'],r['reason'],r['detail'],r['eligibility'],r['replay'])for r in parsed)
    export(out/'observations.csv',[dict(series=g,state=c,side=s,missing=m,level=l,stage=t,reason=rc,detail=d,eligibility=e,replay=p,count=k)
        for (g,c,s,m,l,t,rc,d,e,p),k in sorted(counts.items())])
def validate(src,dest,result,phase):
    data=parse((src/'routing.csv').read_bytes())
    oracle=g.prepare(phase)
    expectation={index(r):r for r in parse((ROOT/'tables/expected.csv').read_bytes())}
    result.mkdir(parents=True,exist_ok=False)
    vals=[json.loads(line)for line in (dest/'responses.jsonl').read_bytes().splitlines()]
    ans=dict(vals)
    assert len(ans)==len(vals)==sum(int(r['generated'])for r in data)
    verified=[];dropped=[];seen=set()
    for i,r in enumerate(data):
        ix=index(r)
        key=(int(r['n']),int(r['seed']),*ix[:-1])
        target=oracle[key]
        assert (key,ix[-1]) not in seen;seen.add((key,ix[-1]))
        assert target['possible']==bool(int(r['generated']))
        row=grade(r,ans.get(i),target,expectation[ix])
        if row is None:dropped.append(i)
        else:verified.append(row)
    assert len(seen)==len(oracle)*5
    export(result/'outcomes.csv',verified)
    summarize_all(verified,result)
    ok=dict(phase=phase,planned=len(data),generated=len(verified),not_generated=dropped,verified=len(verified),
        primary_design_per_level=90,primary_by_level=[sum(x['level']==str(z) and x['primary']for x in verified)for z in range(1,6)],
        integer_set_mismatches=0,technical_failures=0,eligibility_mismatches=0,validation_scores_merged_into_development=False)
    write(result/'validation.json',dump(ok))
    print(phase,'outcomes checked',len(verified),'unavailable',len(dropped),ok['primary_by_level'])
if __name__=='__main__':validate(*map(Path,sys.argv[1:4]),sys.argv[4])
