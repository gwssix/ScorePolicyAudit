"""Standalone EXP15 verifier. No experimental, pandas, DVC, NeMo, TFMA, or package imports."""
from pathlib import Path
from collections import defaultdict,Counter
from decimal import Decimal
from fractions import Fraction
import base64,hashlib,json,io,zipfile,zlib,csv,math,re,statistics,itertools,random,sys
def data(f):return json.loads(Path(f).read_bytes())
def csvfile(f):return list(csv.DictReader(io.StringIO(Path(f).read_text(encoding='utf-8-sig'))))
def getbin(f):return json.loads(zlib.decompress(Path(f).read_bytes()))
def digest(b):return hashlib.sha256(b).hexdigest()
def decode(b):return base64.b64decode(b,validate=True)
def raw(d,key):return decode(d[key])
def obj(d,key):return json.loads(raw(d,key))
def table(d,key):return list(csv.DictReader(io.StringIO(raw(d,key).decode('utf8'))))
def canon(items):return json.dumps(items,sort_keys=True,allow_nan=False,separators=(',',':')).encode()+b'\n'
def projected(v,keys):
    return tuple(v[k]for k in keys)
def norm(files):
    result={}
    directories=set()
    for name,strdata in files.items():
        x=decode(strdata)
        if name.endswith('record.json'):
            doc=json.loads(x)
            uid=doc.pop('run_id')
            assert re.fullmatch('run-[a-f0-9]{32}',uid)and doc.pop('output')==uid
            assert '/'+uid+'/'in name and doc['package_version']=='1.0.0'
            directories.add(uid)
            x=canon(doc)
        key=re.sub('/run-[a-f0-9]{32}/','/run-#/',name)
        assert key not in result
        result[key]=digest(x)
    assert len(directories)==len({x.split('/')[1]for x in files if '/run-'in x})
    return result
def headerless(files,side):
    scores=table(files,f'{side}/scores.csv');labels=table(files,f'{side}/labels.csv')
    return [(v['observation_id'],Decimal(v['score']),int(u['y_true']))for v,u in zip(scores,labels,strict=True)
        if u['observation_id']==v['observation_id']]
def count_table(files,scope):
    specs=obj(files,'spec.json')
    vectors=[]
    for side in (0,1):
        loc=defaultdict(list)
        scores=table(files,f'{side}/scores.csv');labels=table(files,f'{side}/labels.csv')
        limit=Decimal(specs['cutoffs'][side])
        if scope=='B4':
            for v,y in zip(scores,labels,strict=True):
                assert v['observation_id']==y['observation_id']
                loc[v['observation_id']]=[(int(Decimal(v['score'])>=limit),int(y['y_true']))]
        else:
            targets=defaultdict(list)
            for y in labels:targets[y['observation_id']].append(int(y['y_true']))
            for v in scores:
                for y in targets[v['observation_id']]:loc[v['observation_id']].append((int(Decimal(v['score'])>=limit),y))
        vectors.append(loc)
    left,right=vectors
    groups=[[]for _ in range(4)];a=b=n=0
    for key in sorted(set(left)&set(right)):
        for (x,y),(z,y2)in itertools.product(left[key],right[key]):
            first=int(x!=y);last=int(z!=(y2 if scope=='B4'else y))
            n+=1;a+=first;b+=last
            if first!=last:
                slot=(0 if y==1 else 2)+(0 if last else 1)
                groups[slot].append(key)
    return dict(n=n,events=groups,totals=[a,b,len(groups[0])+len(groups[2]),len(groups[1])+len(groups[3])])
def confirm_store(files,pack,method,state):
    fail=state in ('duplicate_key','missing_key','label_change','undeclared_model','undeclared_cutoff','precision_change')
    if method=='B4':return
    if method in ('B2','B3'):
        if fail:assert 'stop.json'in pack;return
        p=obj(pack,'pair.json')
        raw_sides=[headerless(files,i) for i in [0,1]]
        decisions=[[x[0],int(x[1]>=Decimal('.50')),int(y[1]>=Decimal('.50')),x[2]]for x,y in zip(*raw_sides,strict=True)]
        assert p['decisions']==decisions
        assert p['total']==[len(decisions)]+count_table(files,'B2')['totals']
        assert p['baseline']==[[digest(raw(files,f'{s}/{k}.csv'))for k in ('scores','labels')]for s in (0,1)]
        return
    assert method=='B6'
    if state=='duplicate_key':assert 'stop.json'in pack
    specs=obj(files,'spec.json')
    for i in [0,1]:
        folders=[k[:-len('record.json')]for k in pack if k.startswith('saved'+str(i)+'/') and k.endswith('/record.json')]
        if not folders:assert state=='duplicate_key';continue
        f,=folders
        rec=obj(pack,f+'record.json')
        assert rec['results']=={k:digest(raw(pack,f+k))for k in ['rows.csv','metrics.csv']}
        assert rec['policy_sha256']==digest(raw(pack,f+'policy.json'))
        assert rec['manifest_sha256']==digest(raw(pack,f'{i}/manifest.json'))
        manifest=obj(pack,f'{i}/manifest.json')
        assert manifest==rec['manifest']
        assert all(manifest[k]==v for k,v in specs['meta'][i].items())
        for name in ['scores','labels']:
            assert manifest[name+'_sha256']==digest(raw(files,f'{i}/{name}.csv'))
        target=headerless(files,i);rules=Decimal(specs['cutoffs'][i])
        expected={key:(int(x>=rules),t)for key,x,t in target}
        actual=table(pack,f+'rows.csv')
        assert len(actual)==len(target)==len(expected)
        assert {a['observation_id']:(int(a['decision']),int(a['y_true']))for a in actual}==expected
        metrics={x['metric']:x for x in table(pack,f+'metrics.csv')}
        for label,term in enumerate(('fp','fn')):
            want=sum(zz==label and pp!=zz for pp,zz in expected.values())
            assert Decimal(metrics[term]['value'])==want and Decimal(metrics[term]['numerator'])==want
def expected(key,files,post,method):
    n,seed,group,state,side,missing=key
    invalid=state in ('missing_key','duplicate_key','label_change','undeclared_model','undeclared_cutoff','precision_change')
    if method=='B4':
        return 'returned','unsupported',count_table(files,method)
    if method in ('B0','B1'):
        if missing!='-':return 'unavailable','unsupported',None
        if method=='B1'and invalid:return 'blocked','unsupported',None
        return 'accepted','unsupported',count_table(post,method)
    if invalid or state=='stored_count_change':return 'blocked','not_run',None
    status='partial'if missing!='-'else 'failed'if files!=post else 'passed'
    return 'accepted',status,count_table(files,method)
def inspect(batch,arms=('B0','B1','B2','B3','B4','B6')):
    idx=data(batch/'index.json');ref=data(batch/'map.json')
    sends=getbin(batch/'initial.z');incoming=getbin(batch/'current.z')
    assert set(ref.values())==sends.keys() and ref.keys()==idx.keys()==incoming.keys()
    records={};signatures={};original={};logical=0;side=0
    for method in arms:
        a=batch/method
        saved=getbin(a/'saved.z')if (a/'saved.z').exists()else {}
        received=getbin(a/'delivery.z');actual=getbin(a/'answers.z')
        assert received.keys()==actual.keys()==idx.keys()
        checked=set()
        for ticket,key in idx.items():
            code=tuple(key);src=ref[ticket];before=sends[src];after=incoming[ticket]
            assert digest(canon(before))==src
            if method in ('B2','B3','B4','B6') and src not in checked:
                confirm_store(before,saved[src],method,code[3])
                original[(src,method)]=digest(canon(norm(saved[src])))
                logical+=len(saved[src])
                checked.add(src)
            status,replay,truth=expected(code,before,after,method)
            reply=actual[ticket]
            assert (reply['status'],reply['replay'])==(status,replay),(code,method,reply['status'],reply['replay'])
            if truth is None:assert reply['events']is None
            else:
                assert reply['events']==truth['events'],(method,code)
                if 'paired'in reply:assert reply['paired']==truth['n']
                if 'totals'in reply:assert reply['totals']==truth['totals']
                if 'changes'in reply:assert reply['changes']==truth['totals'][2:]
            if method in ('B2','B3','B6')and replay in ('passed','partial','failed'):
                root=['passed','passed']
                for i,who in enumerate(('left','right')):
                    if code[-1]==who:root[i]='missing'
                    elif any(after[f'{i}/{f}.csv']!=before[f'{i}/{f}.csv']for f in ['scores','labels']):root[i]='failed'
                assert root==reply['sides']
                side+=2
            assert (code,method)not in records
            records[code,method]=reply
            signatures[code,method]=digest(canon(norm(received[ticket])))
    return records,signatures,original,dict(conditions=len(idx),source_packets=len(sends),
            method_conditions=len(records),archived_fields=logical,sides=side,projected_packets=len(signatures))

def verify_times(folder,statistics_csv,summary_csv,samples_csv):
    docs=[data(f)for f in sorted(folder.glob('measure-*.json'))]
    short=csvfile(summary_csv);long=csvfile(statistics_csv);tr=csvfile(samples_csv)
    assert len(short)==28 and len(long)==448 and len(docs)==168
    gen=random.Random(9241501)
    previous=0;groups=defaultdict(list);times=iter(docs)
    seen=0
    samples=defaultdict(list)
    for item in tr:
        samples[int(item['sequence'])].append(item)
    for n,r in itertools.product([32,128,512,10000],range(6)):
        sequence=list(range(7));gen.shuffle(sequence)
        for j,k in enumerate(sequence,1):
            seen+=1;v=next(times)
            assert (v['n'],v['seed'],v['round'],v['position'],v['method'],v['sequence'])==(n,301,r,j,'B'+str(k),seen)
            assert previous<=v['start_utc_ns']<v['stop_utc_ns']
            previous=v['stop_utc_ns']
            assert v['warmup']==int(r==0)
            if r:groups[n,k].append(v)
            a=samples[seen]
            assert len(a)==len(v['sample_traces'])
            for i,(record,(offset,rss,processes,probe))in enumerate(zip(a,v['sample_traces'],strict=True),1):
                assert int(record['sample'])==i and float(record['offset_ms'])==offset
                assert int(record['tree_rss_bytes'])==rss and int(record['processes'])==processes
                assert float(record['probe_ms'])==probe and int(record['active'])==int(0<=offset<=v['elapsed_ms'])
            assert max(int(s['tree_rss_bytes'])for s in a)==v['peak_tree_bytes']
            assert max((int(s['tree_rss_bytes'])for s in a if int(s['active'])),default=None)==v['active_peak_bytes']
            assert int(v['elapsed_ms']<50)==v['short']
    assert len(groups)==28 and all(len(v)==5 for v in groups.values())
    checks=0
    for row in long:
        series=groups[int(row['n']),int(row['method'][1])]
        field=row['field'];values=[x[field]for x in series if x[field]is not None]
        assert len(values)==int(row['nonmissing'])
        entry,=[x for x in short if x['n']==row['n']and x['method']==row['method']]
        q=('q1','median','q3','iqr')
        if not values:
            assert entry[field]=='' and all(row[k]==''for k in q)
        else:
            l,med,h=statistics.quantiles(values,n=4,method='inclusive')if len(values)>1 else [values[0]]*3
            assert math.isclose(float(entry[field]),statistics.median(values),rel_tol=0,abs_tol=1e-9)
            for name,expected in zip(q,[l,med,h,h-l]):
                assert math.isclose(float(row[name]),expected,rel_tol=0,abs_tol=1e-9)
        checks+=1
    return dict(runs=len(docs),measured=sum(len(v)for v in groups.values()),summaries=checks,samples=len(tr))
def verify_rates(folder,info,report):
    raw_input=getbin(folder/'initial.z')
    inputs=getbin(folder/'current.z')
    route=data(folder/'map.json')
    idx=data(folder/'index.json')
    vector={}
    for k,(n,seed,kind,state,side,missing)in idx.items():
        if state not in ('intact','score_exchange_after_save'):continue
        key=(n,seed,'start'if state=='intact'else side)
        f=inputs[k]
        first=headerless(f,0);second=headerless(f,1)
        v=[(x,y,z)for (a,x,z),(b,y,t)in zip(first,second,strict=True)if a==b and z==t]
        assert len(v)==n and key not in vector
        vector[key]=v
    assert set(map(tuple,info['route'].values()))==set(vector)
    fields=['neg_to_neg','neg_to_pos','pos_to_neg','pos_to_pos']
    checked=0;diff=0;reference=0
    for seq,key in info['route'].items():
        vals=vector[tuple(key)]
        for y,mode in itertools.product([0,1],['raw','aligned']):
            diag=[(x,z)for x,z,t in vals if t==y]
            b=report['metrics'][seq][mode][str(y)]
            def pos(z):return int(z>Decimal('0.5')if mode=='raw'else z>=Decimal('0.5'))
            tab=Counter((pos(x),pos(z))for x,z in diag)
            assert b['examples']==len(diag)
            for j,field in enumerate(fields):
                k=tab[j//2,j%2]
                assert b[field]==k
                diff=max(diff,abs(Fraction(k,len(diag))-Fraction.from_float(b[field+'_flip_rate'])))
            diff=max(diff,abs(Fraction(tab[1,0]+tab[0,1],len(diag))-Fraction.from_float(b['flip_rate'])))
            checked+=1
        if key[2]=='start':
            for method in ('B2','B6'):
                p=[k for k,j in idx.items()if j[:2]==key[:2]and j[3]=='intact']
                assert len(p)==1
                ev=count_table(raw_input[route[p[0]]],method)['events']
                result=report['reference'][method][seq]
                assert result['events_sha']==digest(canon(ev))and result['counts']==list(map(len,ev))
                assert result['replay']=='passed'and result['status']=='accepted'
                reference+=1
    assert diff<=Fraction(1,10**12)
    return dict(input_pairs=len(vector),metrics_rows=checked,integer_fields=5*checked,rate_fields=5*checked,
        max_error_vs_fraction=float(diff),same_guest=reference)
def verify_tables(records,f):
    rows=csvfile(f)
    assert len(rows)==len(records)
    pairs=set()
    for r in rows:
        k=(int(r['n']),int(r['seed']),r['series'],r['state'],r['side'],r['missing'])
        i=(k,r['arm'])
        assert i not in pairs
        pairs.add(i)
        answer=records[i];sets=answer['events']
        for v,w in [('outcome','status'),('stage','stage'),('reason','reason'),('replay','replay')]:
            assert r[v]==answer[w]
        if sets is None:assert r['returned']=='0'
        else:assert list(map(len,sets))==[int(r[name+'_n'])for name in ('introduced_fn','resolved_fn','introduced_fp','resolved_fp')]
    return len(pairs)
def verify_primary(records,path):
    pairs={}
    for (k,a),record in records.items():
        if a not in ('B2','B6')or k[2]!='core'or k[3]not in ['intact','score_exchange_after_save','input_missing','reorder_after_save','stored_count_change']:continue
        pairs.setdefault(k,{})[a]=int(record['events']is not None)
    assert len(pairs)==90
    checks=csvfile(path)
    for r in checks:
        pos={'n':0,'seed':1,'state':3}
        members=[y for key,y in pairs.items()if r['slice']=='all'or r['value']==str(key[pos[r['slice']]])]
        c=Counter((b['B6'],b['B2'])for b in members)
        assert [int(r[q])for q in ('n','both','only_a','only_b','neither')]==[len(members),c[1,1],c[1,0],c[0,1],c[0,0]]
        assert abs(Fraction(c[1,0]-c[0,1],len(members))*100-float(r['a_minus_b_pp']))<=1e-12
    return len(checks)