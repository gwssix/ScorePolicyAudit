"""Blinded reader, one projection per process. No generator, routing or answer imports."""
import csv,sys,os,tempfile,io,json,hashlib,base64,math
from pathlib import Path
from decimal import Decimal
from collections import Counter
from fractions import Fraction

def read_csv(b):return list(csv.DictReader(io.StringIO(b.decode())))
def empty():
    return dict(eligibility='undetermined',reason='insufficient_fields',stage='coverage',replay='not_checked',
                events=None,candidate=None,current=None,report=None,file='not_checked',left='not_checked',right='not_checked',
                finding='none',basis='none')
def stop(out,stage,reason):
    out.update(eligibility='blocked',reason=reason,stage=stage)
    return out
def align(rows):
    keyed=[]
    for seq in rows:
        d={k:(p,y)for k,p,y in seq}
        if len(d)!=len(seq):return 'duplicate_key',None
        keyed.append(d)
    a,b=keyed
    if a.keys()!=b.keys():return 'id_mismatch',None
    if any(a[k][1]!=b[k][1]for k in a):return 'label_mismatch',None
    parts=[[],[],[],[]];counts=[0]*6
    for k in sorted(a):
        p,y=a[k];q=b[k][0]
        if p!=q:
            pos=(2 if y==0 else 0)+(1 if y==q else 0)
            parts[pos].append(k)
            counts[(3 if y==0 else 0)+(1 if y==q else 0)]+=1
        elif p!=y:counts[5 if y==0 else 2]+=1
    return '',(parts,counts)
def summary(row):
    counts=Counter((pred,truth)for k,pred,truth in row)
    return [counts[(1,1)],counts[(0,1)],counts[(1,0)],counts[(0,0)]]
def lower(doc,level):
    out=empty()
    if level==1:
        a,b=doc['rates']
        if None in (a,b):out['finding']='incomplete_summary'
        else:out['report']=[str(Decimal(y)-Decimal(x))if x is not None and y is not None else None for x,y in zip(a,b)]
        return out
    m=doc['matrix']
    if level==4:
        left,right=doc['sides']
        if any(left[t]!=right[t]for t in ('task','split')):return stop(out,'context','different_task_or_split')
        data=[left['rows'],right['rows']]
        fail,ok=align(data)
        if fail:return stop(out,'key_check',fail)
        out['candidate']=ok[0]
        if list(map(summary,data))!=m or ok[1]!=doc['transitions']:
            return stop(out,'integrity','summary_conflict')
        out.update(events=ok[0],stage='declaration',reason='scope_unverified',basis='conditional_rows')
        return out
    if None in m:
        out['finding']='incomplete_summary';return out
    a,b=m
    if sum(a[:2])!=sum(b[:2])or sum(a[2:])!=sum(b[2:]):
        out['finding']='unequal_strata';out['reason']='no_common_denominator';out['stage']='margins'
        return out
    limits=[]
    for i,j in [(1,0),(2,3)]:
        limits.extend([[max(0,b[i]-a[i]),min(b[i],a[j])],[max(0,a[i]-b[i]),min(a[i],b[j])]])
    if level==2:
        out['report']=limits
        certain_empty=all(y==0 for x,y in limits)
    else:
        t=doc['transitions']
        if t is None:
            out['finding']='missing_transitions';return out
        for off,i,j in [(0,1,0),(3,2,3)]:
            new,old,common=t[off:off+3]
            if (min(new,old,common,a[j]-new)<0 or old+common!=a[i] or new+common!=b[i]):
                return stop(out,'integrity','summary_conflict')
        out['report']=t
        certain_empty=sum(t[i]for i in (0,1,3,4))==0
    if certain_empty:out.update(events=[[],[],[],[]],basis='proved_empty')
    return out
def materialize(files,base):
    for key,value in files.items():
        target=(base/key).resolve()
        if not target.is_relative_to(base):raise ValueError('packet path')
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb')as stream:stream.write(value)
def diagnostic(base,dirs):
    # A separate read-only calculation for distinguishing byte order and decision changes.
    # It does not re-register inputs or override a failed native replay.
    result=[]
    for name,hist in zip(('left','right'),dirs):
        src=base/name/'input'
        cut=Decimal(json.loads((hist/'policy.json').read_bytes())['cutoff'])
        scores=read_csv((src/'scores.csv').read_bytes());truth=read_csv((src/'labels.csv').read_bytes())
        labels={r['observation_id']:int(r['y_true'])for r in truth}
        if len(scores)!=len(labels) or len(truth)!=len(labels) or {r['observation_id']for r in scores}!=labels.keys():return None
        result.append([(q['observation_id'],int(Decimal(q['score'])>=cut),labels[q['observation_id']])for q in scores])
    fail,pair=align(result)
    return None if fail else pair[0]
def native(files,api,base):
    out=empty()
    materialize(files,base)
    contract=json.loads(files['contract.json'])
    allow=tuple(contract['allowed'])
    inputs=[];dirs=[];raw=[]
    for name in ('left','right'):
        src=base/name/'input'
        runs=list((base/name/'saved').glob('run-*/record.json'))
        if not runs:
            try:api.load_scores(src)
            except api.AuditError as ex:
                if not str(ex).startswith('duplicate ID at row '):raise
                out.update(replay='not_run',finding=name)
                return stop(out,'ingestion','duplicate_key')
            raise ValueError('missing record without expected registration failure')
        record,=runs
        hist=record.parent;dirs.append(hist)
        inputs.append(src if src.is_dir()else None)
        raw.append([(r['observation_id'],int(r['decision']),int(r['y_true'])) for r in read_csv((hist/'rows.csv').read_bytes())])
    fail,candidate=align(raw)
    if not fail:out['candidate']=candidate[0]
    complete=all(inputs)
    report=api.audit_report(*dirs,allow_changes=allow,replay_inputs=inputs if complete else None)
    gate=report['eligibility']
    if not gate['eligible']:
        issue=gate['issues'][0]
        assert report['replay']['status']=='not_checked'
        out.update(replay='not_run',finding=issue.get('side')or ','.join(issue.get('fields',[])) or 'none')
        return stop(out,'record' if issue['code']=='invalid_run' else 'eligibility',issue['code'])
    events=api.compare(*dirs,allow_changes=allow)
    cat=[sorted(events[k])for k in ('introduced_fn','resolved_fn','introduced_fp','resolved_fp')]
    if fail or cat!=candidate[0] or contract['transitions']!=candidate[1]:
        return stop(out,'integrity','saved_transitions_conflict')
    out.update(events=cat,basis='native_compare',eligibility='accepted',stage='done',reason='ok')
    if not complete:
        assert report['replay']['status']=='not_checked'
        try:api.audit_report(*dirs,allow_changes=allow,replay_inputs=inputs)
        except api.AuditError as e:assert 'both original input' in str(e)
        else:raise ValueError('partial pair accepted')
        out.update(stage='inputs',reason='missing_input',replay='partial',file='missing')
        for i,name in enumerate(('left','right')):
            if inputs[i] is None:out[name]='missing';continue
            one=api.replay(dirs[i],inputs=inputs[i],out=base/'check')
            out[name]='passed' if one['status']=='PASS' else 'failed'
        return out
    states=report['replay']['sides']
    same=[]
    for name,src,r in zip(('left','right'),inputs,dirs):
        rec=json.loads((r/'record.json').read_bytes());m=rec['manifest']
        h={k:hashlib.sha256((src/(k+'.csv')).read_bytes()).hexdigest()for k in ['scores','labels']}
        same.append(all(h[k]==m[k+'_sha256']for k in h) and hashlib.sha256((src/'manifest.json').read_bytes()).hexdigest()==rec['manifest_sha256'])
        out[name]=states[name]['status']
    out['file']='same' if all(same)else 'different'
    out['replay']=report['replay']['status']
    if out['replay']!='passed':
        out['stage']='replay';out['reason']='input_mismatch'
        out['finding']='|'.join(k+'_'+str(v['stage']) for k,v in states.items()if v['status']=='failed')
    out['current']=diagnostic(base,dirs)
    return out


def isolate(root,runtime):
    # Local I/O discipline for the research reader, not a general-purpose sandbox.
    import socket
    import functools
    permitted=(root.as_posix().lower()+'/',runtime.as_posix().lower()+'/',Path(sys.base_prefix).as_posix().lower()+'/')
    def guard(event,args):
        if event in ('socket.connect','subprocess.Popen','os.system'):raise PermissionError(event)
        if event not in ('open','os.listdir','os.scandir')or not args:return
        p=args[0]
        if p is None or isinstance(p,int):return
        s=os.path.abspath(os.fsdecode(p)).replace('\\','/').lower().rstrip('/')+'/'
        if not s.startswith(permitted):raise PermissionError('outside reader scope')
    sys.addaudithook(guard)
    try:open(Path(__file__).resolve(),'rb')
    except PermissionError:pass
    else:raise ValueError('failed boundary sentinel')
def main():
    assert not sys.flags.optimize and sys.flags.isolated and sys.flags.no_site
    level=int(sys.argv[1]);root=Path.cwd().resolve()
    assert not any(root.iterdir())
    engine=Path(sys.argv[2]).resolve() if level==5 else root
    api=None
    tempfile.tempdir=str(root)
    if level==5:
        sys.path.insert(0,str(engine))
        import scorepolicyaudit as api
        from scorepolicyaudit._record import source_fingerprint
        assert api.__version__=='1.0.0'and Path(api.__file__).resolve().parents[1]==engine
        assert source_fingerprint()=='93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081'
    isolate(root,engine)
    assert all(k not in sys.modules for k in ['oracle','files14','sender','delivery','prepare'])
    for line in sys.stdin:
        doc={k:base64.b64decode(v,validate=True)for k,v in json.loads(line).items()}
        if level<5:
            assert set(doc)=={'view.json'}
            r=lower(json.loads(doc['view.json']),level)
        else:
            with tempfile.TemporaryDirectory(dir=root)as directory:
                r=native(doc,api,Path(directory))
        print(json.dumps(r,separators=(',',':'),sort_keys=True))
    assert not any(root.iterdir())
if __name__=='__main__':main()
