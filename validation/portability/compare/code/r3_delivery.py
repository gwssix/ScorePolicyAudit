"""Apply only the frozen handover states, never send a fault label to a receiver."""
from files14 import table,parse,dump,altered_metric
from transport import encode,decode
from r3_envelope import inventory
import json
def btab(rr):return table(list(rr[0]),(list(r.values())for r in rr))
def artifact(x,side,name):
    key,=[k for k in x if k.startswith('saved'+str(side)+'/')and k.endswith('/'+name)]
    return key
def count(doc,arm,side):
    if arm=='B2':
        data=json.loads(decode(doc['pair.json']))
        data['total'][1+side]+=1
        doc['pair.json']=encode(dump(data))
    else:
        k=artifact(doc,side,'metrics.csv')
        doc[k]=encode(altered_metric(decode(doc[k])))
def decision(doc,arm,side,swap=None):
    if arm=='B2':
        obj=json.loads(decode(doc['pair.json']))
        seq=obj['decisions']
        if swap:
            z={q[0]:q for q in seq};a,b=[z[t]for t in swap]
            assert a[3]==b[3]and a[1]==b[1]and a[2]!=b[2]and side==1
            a[2],b[2]=b[2],a[2]
        else:seq[0][1+side]=not seq[0][1+side]
        doc['pair.json']=encode(dump(obj))
    else:
        name=artifact(doc,side,'rows.csv')
        seq=parse(decode(doc[name]))
        if swap:
            z={q['observation_id']:q for q in seq};a,b=[z[t]for t in swap]
            assert a['y_true']==b['y_true']and a['decision']!=b['decision']
            for key in a:
                if key!='observation_id':a[key],b[key]=b[key],a[key]
        else:seq[0]['decision']=str(1-int(seq[0]['decision']))
        doc[name]=encode(btab(seq))
def scenarios(records,arm,cases):
    for r in cases:
        name=r['state'];kind=name.split('_')[0]
        i=int(r['side']=='right')
        before=records['unit'] if name=='unit'else records[r['request']]
        after=dict(records['other']if name=='other_copy'else before)
        if kind=='withdraw':
            spec=json.loads(decode(after['spec.json']))
            spec['allow']=['scores'] if r['request']=='model'else []
            after['spec.json']=encode(dump(spec))
        if kind in ('label','score','reorder'):
            key=str(i)+('/labels.csv'if kind=='label'else '/scores.csv')
            d=parse(decode(after[key]))
            if kind=='reorder':d.reverse()
            elif kind=='score':d[0]['score']='0.0'if float(d[0]['score'])>=.50 else '1.0'
            else:d[0]['y_true']=str(1-int(d[0]['y_true']))
            after[key]=encode(btab(d));assert before[key]!=after[key]
        if kind=='count':
            for j in ([0,1]if r['side']=='both' else [i]):count(after,arm,j)
        if kind=='decision':decision(after,arm,i)
        for side in [0,1]:
            if int(r['originals'])==0 or(kind=='missing'and side==i):
                after={k:v for k,v in after.items()if not k.startswith(str(side)+'/')}
        assert sum(str(a)+'/scores.csv'in after for a in [0,1])==int(r['originals'])
        prior=inventory(before)
        assert (prior!=inventory(after))==(kind in ('count','decision')or name=='other_copy')
        yield name,after,dict(pins=prior,unit='original-test-row')
def balanced(record,arm,slot):
    compact={k:v for k,v in record.items()if not k.startswith(('0/','1/'))}
    receipt=dict(pins=inventory(record),unit='widget')
    yield 'unmodified',compact,receipt
    altered=dict(compact)
    decision(altered,arm,1,slot)
    assert inventory(altered)!=receipt['pins']
    yield 'exchanged',altered,receipt
