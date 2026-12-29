"""Create strictly projected, synthetic handovers. No oracle or answers."""
from files14 import *
from decimal import Decimal,ROUND_HALF_EVEN
import base64
SIDE=['left','right']
def matrix(items):
    # Reject a duplicate before calculating a single-run summary.
    rows=[(p,z)for k,p,z in items]
    if len(set(k for k,p,z in items))!=len(items):return None
    return [rows.count(v)for v in ((1,1),(0,1),(1,0),(0,0))]
def rates(m):
    if m is None:return None
    tp,fn,fp,tn=m
    def pc(x,n):
        return str((100*Decimal(x)/Decimal(n)).quantize(Decimal('0.01'),rounding=ROUND_HALF_EVEN)) if n else None
    return [pc(tp+tn,sum(m)),pc(tp,tp+fn),pc(tn,fp+tn)]
def transitions(records):
    rows=[{k:(bool(p),bool(y))for k,p,y in rows} for rows in records]
    a,b=rows
    if len(a)!=len(records[0])or len(b)!=len(records[1])or a.keys()!=b.keys():return None
    counts=[0]*6
    for k,(p,y)in a.items():
        q,t=b[k]
        if t!=y:return None
        if p==q==y:continue
        slot=2 if p==q else 0 if p==y else 1
        counts[(0 if y else 3)+slot]+=1
    return counts
def select_swap(vectors,idx):
    # Earliest pair in file order, same ground truth and other model decision.
    other=vectors[1-idx];focus=vectors[idx]
    lookup={};best=None
    for j,(k,s,y)in enumerate(focus):
        code=(y,other[j][1]//50>0,s>=50)
        i=lookup.get((code[0],code[1],not code[2]))
        if i is not None and (best is None or (i,j)<best):best=(i,j)
        lookup.setdefault(code,j)
    if best is None:return None
    i,j=best;r=list(focus)
    r[i]=(focus[i][0],focus[j][1],focus[i][2]);r[j]=(focus[j][0],focus[i][1],focus[j][2])
    return r
def packet(files):
    return {name:base64.b64encode(b).decode('ascii')for name,b in files.items()}
def byte_length(bundle):return sum(len(base64.b64decode(b,validate=True))for b in bundle.values())
def normalized(bundle):
    # Compare receipts without depending on generated directory names. Never used to replay.
    result={}
    for n,x in bundle.items():
        parts=n.split('/')
        if len(parts)==4 and parts[1]=='saved':
            r=parts[2];parts[2]='run'
            if parts[-1]=='record.json':
                data=json.loads(base64.b64decode(x));assert data['output']==data['run_id']==r
                data['output']=data['run_id']='run'
                x=base64.b64encode(dump(data)).decode()
        name='/'.join(parts);assert name not in result
        result[name]=x
    return sha(dump(result))
def native(api,root,v,m,limit):
    register(api,root/'input',v,m)
    try:evaluate(api,root/'input',root/'saved',limit)
    except api.AuditError as ex:
        if not str(ex).startswith('duplicate ID at row '):raise
        assert len({q[0]for q in v})<len(v)
    return {f.relative_to(root).as_posix():f.read_bytes() for f in sorted(root.rglob('*')) if f.is_file()}
def assemble(api,sample,seed,design,cache,scratch):
    series,state,side,absent=design
    v=[[(k,z[i],z[2]) for k,*z in sample]for i in range(2)]
    idx=0 if side=='left'else 1
    pos=(seed*17+5)%len(sample)
    changed=v[idx];k,s,y=changed[pos]
    if state=='missing_key':changed.pop(pos)
    if state=='duplicate_key':changed.append(changed[pos])
    if state=='label_change':changed[pos]=(k,s,1-y)
    limits=[50,50]
    if state=='undeclared_cutoff':limits[idx]=60
    headers=[meta('base'),meta('alternative')]
    allow=['model','scores']
    if state=='undeclared_model':
        allow=['scores']
        if idx==0:headers.reverse()
    if state=='precision_change':headers[idx]['precision']='decimal'
    if state=='common_unit':
        for m in headers:m['unit']='batch'
    data=[[(k,int(s>=cut),y)for k,s,y in f] for f,cut in zip(v,limits)]
    mat=list(map(matrix,data));move=transitions(data)
    if state=='stored_count_change':
        assert mat[idx][3]>0
        mat[idx][2]+=1;mat[idx][3]-=1
    views=[{'rates':list(map(rates,mat))},{'matrix':mat},{'matrix':mat,'transitions':move},
           {'matrix':mat,'transitions':move,'sides':[
               dict(task=h['task'],split=h['split'],rows=r) for h,r in zip(headers,data)]}]
    handovers=[packet({'view.json':dump(view)})for view in views]
    physical={'contract.json':dump({'allowed':allow,'transitions':move})}
    for i,folder in enumerate(SIDE):
        key=sha(dump([v[i],headers[i],limits[i]]))
        if key not in cache:
            cache[key]=native(api,scratch/f'w{len(cache)}',v[i],headers[i],limits[i])
        records=dict(cache[key])
        if i==idx:
            if state=='reorder_after_save':records['input/scores.csv']=scorefile(list(reversed(v[i])))
            if state=='score_exchange_after_save':
                variant=select_swap(v,idx)
                if variant is None:return None
                records['input/scores.csv']=scorefile(variant)
            if state=='stored_count_change':
                target,=[n for n in records if n.endswith('/metrics.csv')]
                records[target]=altered_metric(records[target])
        for name,payload in records.items():
            if not (absent==folder and name.startswith('input/')):
                physical[folder+'/'+name]=payload
    handovers.append(packet(physical))
    return handovers
