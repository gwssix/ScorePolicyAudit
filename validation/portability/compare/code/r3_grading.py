"""The local scorer sees expected values only after the recipient returns."""
from collections import Counter
from itertools import permutations
from transport import decode
from files14 import sha,parse
import json,math
def classify(response):
    reason=response['reason'];side='none'
    if response['status']=='blocked':
        detail=response.get('detail')
        if detail in ('left','right','both','pair'):side=detail
        if reason in ('specification','undeclared_or_protected'):category='declaration'
        elif reason=='unexpected_unit':category='unit'
        elif reason in ('prior_file_mismatch','total_identity','invalid_run','inconsistent_total'):category='stored'
        else:category='other'
    else:
        flag=response['replay']
        category={'failed':'input_change','passed':'intact','not_checked':'both_missing','partial':'one_missing'}.get(flag,'other')
        for i,key in enumerate(['left','right']):
            if response['sides'][i] in ('missing','failed'):
                side=key if side=='none'else 'both'
    return category,side
def grade(did,arm,mode,expected,truth,out,section='public'):
    category,side=classify(out)
    events,totals=truth
    labels=out['events']
    accept=out['status']=='accepted'
    assert out['status']in ('accepted','blocked')
    assert accept==(labels is not None)
    if accept:assert len(labels)==4 and all(len(set(x))==len(x)for x in labels)
    match=accept and labels==events
    correct_total=accept and totals==out['totals']
    want=expected['expected']=='accept'
    located=side==expected['side'] if int(expected['side_target']) else None
    appropriate=category==('stored' if expected['category']=='different_copy'else expected['category'])
    evidence=out['replay']==expected['expected_replay']
    check=bool(match and correct_total and evidence and located is not False)if want else not accept
    wrong_switch=sum(len(set(x)^set(y))for x,y in zip(events,labels,strict=True))if accept else 0
    return dict(section=section,did=did,arm=arm,mode=mode,state=expected['state'],expected=expected['expected'],status=out['status'],stage=out['stage'],
        reason=out['reason'],replay=out['replay'],side_report=side,category=category,category_match=int(appropriate),
        location_required=int(expected['side_target']),location_ok=int(located)if located is not None else '',
        accepted=int(accept),events_correct=int(match)if accept else '',totals_correct=int(correct_total)if accept else '',
        wrong_list=int(accept and not match),wrong_totals=int(accept and not correct_total),different_members=wrong_switch,
        stale_accepted=int(accept and not want),excess_block=int(not accept and want),
        history_and_replay=int(check),replay_ok_if_required=int(evidence)if want else '',answer_without_replay=int(accept and out['replay']=='not_checked'))
def delivery_contents(files,arm):
    if arm=='B2':
        doc=json.loads(decode(files['pair.json']))
        return [{k:(int(row[i+1]),int(row[3]))for row in doc['decisions']for k in (row[0],)}for i in (0,1)]
    maps=[]
    for i in (0,1):
        k,=[k for k in files if k.startswith('saved'+str(i)+'/')and k.endswith('/rows.csv')]
        maps.append({r['observation_id']:(int(r['decision']),int(r['y_true']))for r in parse(decode(files[k]))})
    return maps
def content_check(files,arm,truth,kind):
    a,b=delivery_contents(files,arm)
    assert set(a)==set(b) and all(a[k][1]==b[k][1]for k in a)
    fn=lambda values:{k for k,(f,t)in values.items()if t and not f}
    fp=lambda values:{k for k,(f,t)in values.items()if not t and f}
    changed=[sorted(t)for fn_ in [fn,fp]for t in [fn_(b)-fn_(a),fn_(a)-fn_(b)]]
    ref=truth[0]
    moved=sum(len(set(s)^set(t)) for s,t in zip(changed,ref,strict=True))
    if kind=='exchanged':
        assert moved==2 and list(map(len,ref))==list(map(len,changed))
        assert [len(fn(t))+len(fp(t))for t in (a,b)]==truth[1][:2]
    elif kind in ('decision_left','decision_right','other_copy'):assert moved==1
    else:assert moved==0
    return moved
def stamp(doc):
    return {k:v for k,v in doc.items()if k not in ('source','score_sha256','label_sha256')}
def reuse_grades(did,arm,tag,payload,result,truth,pan,specs,reference_hash):
    anchor=payload['request']['anchor']
    assert result['replay']=='not_checked'
    pairs=[];threshold=[];facts=[]
    assert set(result['pairs'])=={a+'|'+b for a,b in permutations(specs,2)}
    for (a,b),v in truth.items():
        read=result['pairs'][a+'|'+b]
        method=('model_records'if arm=='B6'else 'direct_pair'if a==anchor else 'reverse'if b==anchor else 'new_join')
        group='stored'if a==anchor else 'inverse'if b==anchor else 'new'
        pairs.append(dict(did=did,arm=arm,route=tag,question=group,method=method,left=a,right=b,direct_comparison_intended=int(a==anchor),
             n=len(pan),exact=int(read==v[0]),introduced_fn=len(read[0]),resolved_fn=len(read[1]),introduced_fp=len(read[2]),resolved_fp=len(read[3])))
    assert set(result['facts'])==set(result['thresholds'])==set(specs)
    for m,meta in specs.items():
        got=result['facts'][m]
        required=reference_hash[m]
        assert got['model']==meta['model']and got['unit']==meta['unit']and float(got['cutoff'])==.5 and got['decision']
        assert (got['score_sha256'],got['label_sha256'])==required
        if got['source'] is not None:assert isinstance(got['source'],str)and len(got['source'])==64
        if got['version'] is not None:assert got['version']=='1.0.0'
        if got['pair_permissions']is not None:assert set(got['pair_permissions'])=={'model','scores'}
        facts.append(dict(did=did,arm=arm,route=tag,family=m,model=1,cutoff=1,unit=1,input_hashes=1,decisions=1,stored_scores=int(got['scores']),
            companion_scores=int('companion'in payload),package_version=int(bool(got['version'])),source_fingerprint=int(bool(got['source'])),
            pair_permissions=int(bool(got['pair_permissions']))))
        ref=sorted(x['row_id']for x in pan if float.fromhex(x[m])>=.70)
        moves=sum(.50<=float.fromhex(r[m])<.70 for r in pan)
        keys=result['thresholds'][m]
        exact=(keys==ref and result['changes'][m]==moves)if keys is not None else None
        threshold.append(dict(did=did,arm=arm,route=tag,model=m,n=len(pan),changed= moves,after_positive=len(ref),available=int(keys is not None),
               exact=int(exact)if exact is not None else '',not_run=int(keys is None)))
    return pairs,threshold,facts
def storage(did,arm,tag,payload):
    parts=[decode(x)for d in payload['stock'].values()for x in d.values()]
    comp=[decode(x)for x in payload.get('companion',{}).values()]
    return dict(did=did,arm=arm,route=tag,base_objects=len(payload['stock']),base_files=len(parts),base_bytes=sum(map(len,parts)),added_files=len(comp),
        added_bytes=sum(map(len,comp)),all_files=len(parts+comp),all_bytes=sum(map(len,parts+comp)))
