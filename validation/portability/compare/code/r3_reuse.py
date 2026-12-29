"""Recipient-side inventory and query execution. No original input folder is available."""
import json,sys,itertools,tempfile
from pathlib import Path
from files14 import sha,parse,EVENTS
from transport import decode,restore
import ports,r3_extract as reader

def summarize_fields(spec,c,scorehash,labelhash,decisions,scores,version,source,allows):
    return dict(model=spec['model'],cutoff=c,unit=spec['unit'],score_sha256=scorehash,label_sha256=labelhash,
        decision=bool(decisions),scores=bool(scores),version=version,source=source,pair_permissions=allows)
def from_json(stocks,request,extra):
    anchor=request['anchor'];facts={};reference={};direct={}
    for name,files in stocks.items():
        with tempfile.TemporaryDirectory()as tmp:
            folder=Path(tmp)
            restore(folder,files)
            doc=json.loads(decode(files['pair.json']))
            ins=[(folder/str(i),m,c)for i,(m,c)in enumerate(doc['spec'])]
            for i,key in enumerate([anchor,name]):
                m,c=doc['spec'][i]
                facts[key]=summarize_fields(m,c,*doc['baseline'][i],doc['decisions'],False,None,None,doc['allow'])
                reference[key]=doc['baseline'][i][0]
            from r3_no_inputs import from_pair
            response=from_pair(folder,ins,tuple(request['question']))
            assert response['status']=='accepted'and response['replay']=='not_checked'
            direct[name]=response['events']
    decisions,labels=reader.snapshots(stocks,anchor)
    scores=reader.add_scores(extra,reference,decisions)if extra else {}
    answers={}
    for left,right in itertools.permutations(request['models'],2):
        pair=reader.combine(decisions,labels,left,right,ports.evidence)
        if left==anchor:assert pair==direct[right]
        answers[left+'|'+right]=pair
    return facts,decisions,labels,scores,answers
def from_runs(stocks,request):
    folders={};facts={};decisions={};scores={};answers={};labels=None
    with tempfile.TemporaryDirectory()as tmp:
        for i,(m,files)in enumerate(stocks.items()):
            parent=Path(tmp)/str(i)
            restore(parent,files)
            f,=parent.glob('*/record.json')
            folders[m]=f.parent
            rec=json.loads(f.read_bytes());meta=rec['manifest']
            p=json.loads((f.parent/'policy.json').read_bytes())
            rr=parse((f.parent/'rows.csv').read_bytes())
            decisions[m]={r['observation_id']:bool(int(r['decision']))for r in rr}
            scores[m]={r['observation_id']:float(r['score'])for r in rr}
            labels0={r['observation_id']:int(r['y_true'])for r in rr}
            if labels is None:labels=labels0
            assert labels==labels0 and len(labels)==len(rr)
            facts[m]=summarize_fields(meta,p['cutoff'],meta['scores_sha256'],rec['labels_sha256'],
             decisions[m],scores[m],rec.get('package_version'),rec.get('source_fingerprint'),rec.get('allow_changes'))
        for left,right in itertools.permutations(request['models'],2):
            x=ports.spa.compare(folders[left],folders[right],allow_changes=request['question'])
            assert x['n']==len(labels)
            answers[left+'|'+right]=[sorted(x[s])for s in EVENTS]
    return facts,decisions,labels,scores,answers
def answer(payload,arm):
    stock=payload['stock'];req=payload['request'];extra=payload.get('companion',{})
    if arm=='B2':values=from_json(stock,req,extra)
    else:
        assert not extra
        values=from_runs(stock,req)
    facts,decisions,labels,scores,answers=values
    assert set(req['models'])==set(decisions)==set(facts)
    assert all(float(f['cutoff'])==.5 for f in facts.values())
    updates={};gap={}
    for m in req['models']:
        if m not in scores:
            updates[m]=None
            continue
        assert reader.apply_later(scores[m],facts[m]['cutoff'])==decisions[m]
        now=reader.apply_later(scores[m],req['cutoff'])
        updates[m]=sorted(u for u,v in now.items() if v)
        gap[m]=sum(1 for u in now if now[u]!=decisions[m][u])
    return dict(facts=facts,pairs=answers,thresholds=updates,changes=gap,replay='not_checked')
