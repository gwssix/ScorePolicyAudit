"""Only the controller can select the perturbation. No evaluation answers used."""
from files14 import fixture,meta,scorefile,altered_metric,parse,sha,dump
from sender import select_swap
from transport import encode,decode,new_inputs
import json
def before(n,seed,design,custom=None):
    _,state,side,missing=design
    seq=fixture(n,seed) if custom is None else custom
    v=[[(k,z[i],z[2])for k,*z in seq] for i in range(2)]
    idx=int(side!='left')
    pos=(seed*17+5)%len(seq)
    change=v[idx]
    k,s,t=change[pos]
    if state=='missing_key':change.pop(pos)
    if state=='duplicate_key':change.append(change[pos])
    if state=='label_change':change[pos]=(k,s,1-t)
    cuts=[50,50]
    if state=='undeclared_cutoff':cuts[idx]=60
    headers=[meta('base'),meta('alternative')]
    allow=['model','scores']
    if state=='undeclared_model':
        allow=['scores']
        if idx==0:headers.reverse()
    if state=='precision_change':headers[idx]['precision']='decimal'
    if state=='common_unit':
        for m in headers:m['unit']='batch'
    orig=new_inputs(v,headers,cuts,allow)
    now=dict(orig)
    name=f'{idx}/scores.csv'
    if state=='reorder_after_save':now[name]=encode(scorefile(change[::-1]))
    if state=='score_exchange_after_save':
        value=select_swap(v,idx)
        assert value is not None
        now[name]=encode(scorefile(value))
    if missing!='-':
        ix=int(missing=='right')
        for f in ('scores.csv','labels.csv'):del now[f'{ix}/{f}']
    return orig,now
def deliver(now,archive,arm,design):
    _,state,side,missing=design
    idx=int(side!='left')
    dest=dict(now)
    if arm in ('B0','B1'):return dest
    if arm=='B4':dest={}
    for k,v in archive.items():
        assert k not in dest
        if missing!='-' and k.startswith(str(int(missing=='right'))+'/'):continue
        dest[k]=v
    if state=='stored_count_change':
        if arm in ('B2','B3'):
            doc=json.loads(decode(dest['pair.json']))
            doc['total'][1+idx]+=1
            dest['pair.json']=encode(json.dumps(doc,allow_nan=False).encode())
        elif arm=='B6':
            path,=[k for k in dest if k.startswith('saved'+str(idx)+'/')and k.endswith('/metrics.csv')]
            dest[path]=encode(altered_metric(decode(dest[path])))
        elif arm=='B4':
            path='saved'+str(idx)+'/eval-qa.json'
            doc=json.loads(decode(dest[path]))
            doc['benchmark']['scores']['accuracy']['value']-=1/len(decode(dest['saved'+str(idx)+'/results.jsonl']).splitlines())
            dest[path]=encode(dump(doc))
    return dest