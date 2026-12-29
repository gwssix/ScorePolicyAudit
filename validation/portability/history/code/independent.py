"""Second audit of file content and identities. Standard library only.
It rebuilds facts from the received bytes, without calling any producer, reader or scoring module.
"""
from collections import Counter,defaultdict
from pathlib import Path
from fractions import Fraction as F
import argparse,hashlib,json,base64,sys,io,csv,re,statistics,math,itertools
def rows(b):
    if isinstance(b,Path):b=b.read_bytes()
    return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
def digest(b):return hashlib.sha256(b).hexdigest()
def fixture(n,s):
    # Direct recomputation from the published integer specification.
    truth={};left={};right={}
    for j in range(n):
        idx='%05d'%j
        truth[idx]=int(divmod(23*j+17*s,47)[1] in range(22))
        left[idx]=F(divmod(j*37+11*s+7,101)[1],100)
        right[idx]=F(divmod(j*53+19*s+3,101)[1],100)
    return truth,left,right
def events(t,a,b):
    positive={k for k,y in t.items()if y}
    old={k for k,y in t.items() if y!=a[k]}
    new={k for k,y in t.items() if y!=b[k]}
    return [sorted((new-old)&positive),sorted((old-new)&positive),sorted((new-old)-positive),sorted((old-new)-positive)]
def counts(t,p):
    P=sum(t.values());m=sum(p.values());n=len(t)
    v=sum(t[k]*p[k]for k in t)
    return [v,P-v,m-v,n-m-P+v]
def transform(raw):
    return {k:int(v>=F(1,2))for k,v in raw.items()}
def cross(t,a,b):
    return [sum(1 for k,y in t.items() if y==cat and a[k]==l and b[k]==r)
        for cat,l,r in [(1,1,0),(1,0,1),(1,0,0),(0,0,1),(0,1,0),(0,1,1)]]
def decode(pack):
    return {k:base64.b64decode(v,validate=True)for k,v in json.loads(pack).items()}
def ratio(num,den):
    a,b=divmod(10000*num,den)
    return F(a+int(2*b>den or (2*b==den and a%2==1)),100)
def check_projection(body,l,t,a,b,c,side,obs):
    doc=json.loads(body['view.json'])
    cm=[counts(t,a),counts(t,b)];moves=cross(t,a,b)
    if c=='stored_count_change':
        v=cm[int(side=='right')];v[2]+=1;v[3]-=1
    if l==1:
        given=[[F(s) for s in r]for r in doc['rates']]
        expect=[[ratio(x+d,len(t)),ratio(x,x+y),ratio(d,d+z)]for x,y,z,d in cm]
        assert given==expect
        assert [F(x)for x in obs['report']]==[q-p for p,q in zip(*expect)]
        return
    assert doc['matrix']==cm
    if l==2:
        check=[]
        for i,j in [(1,0),(2,3)]:
            x,y=[s[i] for s in cm]
            population=sum(cm[0][v]for v in (i,j))
            possibilities=[(y-z,x-z)for z in range(min(x,y)+1)if x+y-z<=population]
            for w in zip(*possibilities):check.append([min(w),max(w)])
        assert obs['report']==check
    if l>2:
        assert doc['transitions']==moves
        if l==3 and c!='stored_count_change':assert obs['report']==moves
    if l==4:
        for r,expected in zip(doc['sides'],[a,b]):
            assert len(r['rows'])==len(t) and {k:z for k,v,z in r['rows']}==t
            assert {k:v for k,v,z in r['rows']}==expected
def check_full(body,c,side,missing,obs,t,x,y,h):
    a,b=transform(x),transform(y)
    cw=json.loads(body['contract.json'])
    assert cw['transitions']==cross(t,a,b)
    assert set(cw['allowed'])=={'scores','model'}
    original=[x,y];pred=[a,b]
    current=[];exists=[];stale=0;ids_of_change=0
    for num,name in enumerate(('left','right')):
        pre=name+'/saved/'
        hist={k.rsplit('/',1)[1]:q for k,q in body.items() if k.startswith(pre)}
        rec=json.loads(hist['record.json']);assert rec['manifest']['seed']=='fixed'
        assert rec['source_fingerprint']=='93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081'
        assert digest(hist['rows.csv'])==rec['results']['rows.csv']
        assert digest(hist['policy.json'])==rec['policy_sha256']
        changed=rec['results']['metrics.csv']!=digest(hist['metrics.csv'])
        assert changed==(c=='stored_count_change' and name==side);stale+=changed
        metrics={z['metric']:z for z in rows(hist['metrics.csv'])}
        assert F(metrics['fp']['value'])==counts(t,pred[num])[2]+int(changed)
        assert F(metrics['fn']['value'])==counts(t,pred[num])[1]
        old=rows(hist['rows.csv'])
        assert len(old)==len(t) and {z['observation_id']:int(z['y_true'])for z in old}==t
        assert {z['observation_id']:F(z['score'])for z in old}==original[num]
        assert {z['observation_id']:int(z['decision'])for z in old}==pred[num]
        path=name+'/input/'
        if name==missing:
            assert not any(k.startswith(path)for k in body)
            continue
        source=body[path+'scores.csv'];yy=body[path+'labels.csv'];m=body[path+'manifest.json']
        assert digest(m)==rec['manifest_sha256'] and digest(yy)==rec['labels_sha256']
        assert {r['observation_id']:int(r['y_true'])for r in rows(yy)}==t
        changed=rec['manifest']['scores_sha256']!=digest(source)
        rewrite=c in ('score_exchange_after_save','reorder_after_save') and side==name
        assert changed==rewrite
        recs=rows(source);s={r['observation_id']:F(r['score'])for r in recs}
        assert len(recs)==len(s)==len(t)and s.keys()==t.keys()
        assert list(s)==(list(reversed(t))if rewrite and c=='reorder_after_save'else list(t))
        if not rewrite or c=='reorder_after_save':assert s==original[num]
        else:
            aa,bb=[k for k in s if s[k]!=original[num][k]]
            assert (s[aa],s[bb])==(original[num][bb],original[num][aa])
            assert t[aa]==t[bb] and pred[1-num][aa]==pred[1-num][bb] and pred[num][aa]!=pred[num][bb]
        current.append(transform(s));exists.append(name)
    assert stale==int(c=='stored_count_change')
    if len(current)==2 and not stale:
        ce=events(t,*current)
        assert obs['current']==ce
        assert [counts(t,v)for v in current]==[counts(t,v)for v in pred]
        assert cross(t,*current)==cw['transitions']
        assert list(map(len,ce))==list(map(len,h))
        ids_of_change=sum(len(set(u)^set(v))for u,v in zip(ce,h))
        assert ids_of_change==2*int(c=='score_exchange_after_save')
    else:assert obs['current'] is None
    return ids_of_change
def check_invalid(body,c,side,omitted,t,x,y,ans):
    contract=json.loads(body['contract.json'])
    internal=c!='common_unit'
    assert ans['eligibility']==('blocked'if internal else 'accepted')
    assert ans['replay']==('not_run'if internal else 'passed')
    assert ('model' in contract['allowed'])==(c!='undeclared_model')
    assert 'cutoff' not in contract['allowed']
    for i,name in enumerate(['left','right']):
        hist={k.rsplit('/',1)[1]:v for k,v in body.items() if k.startswith(name+'/saved/')}
        present=name!=omitted
        active=side==name
        assert (name+'/input/scores.csv'in body)==present
        if active and c=='duplicate_key':
            assert not hist
            ids=[v['observation_id']for v in rows(body[name+'/input/scores.csv'])]
            assert len(ids)==len(t)+1 and set(ids)==t.keys()
            continue
        m=json.loads(hist['record.json'])['manifest'];lim=F(json.loads(hist['policy.json'])['cutoff'])
        assert m['unit']==('batch'if c=='common_unit'else'widget')
        assert m['precision']==('decimal'if active and c=='precision_change' else 'binary64')
        assert lim==(F(3,5)if active and c=='undeclared_cutoff'else F(1,2))
        assert m['model']==('alternative'if (active if c=='undeclared_model'else i==1)else'base')
        recs=rows(hist['rows.csv'])
        labels={v['observation_id']:int(v['y_true'])for v in recs}
        assert len(recs)==len(labels)==len(t)-int(active and c=='missing_key')
        assert labels.keys()<=t.keys()and sum(t[k]!=v for k,v in labels.items())==int(active and c=='label_change')
        assert all(F(z['score'])==[x,y][i][z['observation_id']] for z in recs)
        assert all(int(z['decision'])==int(F(z['score'])>=lim)for z in recs)
    if c=='common_unit':
        assert ans['events']==events(t,transform(x),transform(y))


def verify(source,answers,results,phase):
    assert not sys.flags.optimize
    assert all(k not in sys.modules for k in ['sender','oracle','recipient','grading','scorepolicyaudit'])
    routing=rows(source/'routing.csv')
    recv=[json.loads(line)for line in answers.read_bytes().splitlines()]
    observed=rows(results/'outcomes.csv')
    assert len(recv)==len(observed)==len(routing)==(2700 if phase=='validation' else 1080)
    calls=Counter();signed={};changelist=[];refs={};allbytes=0
    primary={'intact','input_missing','reorder_after_save','score_exchange_after_save','stored_count_change'}
    for (i,response),r,o in zip(recv,routing,observed,strict=True):
        assert routing[i]==r
        for k in ('n','seed','series','state','side','missing','level'):assert o[k]==r[k]
        n,s,l=map(int,(r['n'],r['seed'],r['level']))
        c,side,group,missing=[r[k]for k in ('state','side','series','missing')]
        assert s in (range(201,207)if phase=='development'else range(207,213))
        assert int(o['primary'])==(group=='core'and c in primary)
        assert o['eligibility']==response['eligibility'] and o['replay']==response['replay']
        packet=(source/'parcels'/(r['local_ref']+'.json')).read_bytes()
        assert digest(packet)==r['local_ref']
        body=decode(packet);size=sum(len(v)for v in body.values());allbytes+=size
        assert size==int(o['logical_bytes'])
        if r['local_ref']in signed:assert signed[r['local_ref']]==response
        signed[r['local_ref']]=response
        if (n,s)not in refs:refs[n,s]=fixture(n,s)
        truth,x,y=refs[n,s]
        a,b=transform(x),transform(y);expected=events(truth,a,b)
        calls['packets']+=1
        if c in primary:
            calls['past_valid']+=1
            if l<5:check_projection(body,l,truth,a,b,c,side,response)
            else:
                calls['native_valid']+=1
                delta=check_full(body,c,side,missing,response,truth,x,y,expected)
                if c=='score_exchange_after_save':
                    changelist.append(delta)
                    assert int(o['fresh_set_diff'])==delta
                assert response['replay']=={'intact':'passed','stored_count_change':'not_run','input_missing':'partial'}.get(c,'failed')
            if l>=4:assert response['candidate']==expected
            delivered=response['events']
            if delivered is not None:
                assert delivered==expected
                calls['sets_compared']+=4
                calls['event_members_checked']+=sum(map(len,expected))
            assert int(o['exact_sets'])==int(delivered==expected)
            assert int(o['abstained_sets'])==int(delivered is None)
            assert int(o['wrong_sets'])==0
            if group=='core':calls['primary_cells']+=1
        elif l==5:
            calls['native_nonprimary']+=1
            check_invalid(body,c,side,missing,truth,x,y,response)
    assert len(refs)==18 and calls['primary_cells']==450
    assert len(changelist)==(36 if phase=='validation'else 18)
    assert all(x==2 for x in changelist)
    return dict(split=phase,checked=dict(calls),identical_exposures=len(observed)-len(signed),
       compared_bytes=allbytes,swapped_pairs=len(changelist),changed_set_members=sum(changelist),
       all_summaries_unchanged_under_swap=True,integrity_conflict_checked=True,api_not_imported=True,mismatches=0)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    for x in ('source','answers','results','out'):a.add_argument('--'+x,type=Path,required=True)
    a.add_argument('--phase',choices=['development','validation'],required=True)
    arg=a.parse_args()
    doc=verify(arg.source,arg.answers,arg.results,arg.phase)
    with arg.out.open('x',encoding='utf8',newline='\n')as fp:fp.write(json.dumps(doc,sort_keys=True,indent=2)+'\n')
    print(doc)