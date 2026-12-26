# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Public inputs and aggregate-only comparisons. Python 3.11+.
Run with -I -B. Package bytes are checked before the first calculation.
"""
import argparse,csv,hashlib,io,itertools,json,math,os,sys,tempfile,time,zipfile
from decimal import Decimal,ROUND_HALF_EVEN
from pathlib import Path
HERE=Path(__file__).resolve().parent
PLAN=json.loads((HERE/'plan.json').read_bytes())
STREAMS=PLAN['streams']
def require(condition,why):
    if not condition: raise ValueError(why)
def digest(data):
    return hashlib.sha256(data).hexdigest()
def write(path,rows):
    with path.open('x',encoding='utf-8',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        for r in rows:
            require(r.keys()==rows[0].keys(),'inconsistent aggregate keys')
            w.writerow(r)
def read(path):
    with path.open('r',encoding='utf-8',newline='') as fp:return list(csv.DictReader(fp))
def save(path,value):
    path.write_text(json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n',encoding='utf8',newline='\n')
def init(a):
    global spa,inputs
    if a.library: sys.path.insert(0,str(a.library.resolve(strict=True)))
    import scorepolicyaudit as spa
    sys.path.insert(0,str((a.study/'kit').resolve(strict=True)))
    import inputs
    inputs.verify_package(spa)
    for key,v in PLAN['source_sha256'].items():
        f=a.raw/key
        require(f.is_file() and not f.is_symlink() and f.stat().st_size<27000000 and digest(f.read_bytes())==v,'source alignment')
def sources(raw):
    with zipfile.ZipFile(raw/'Zenodo_Deposit.zip') as archive:
        data=archive.read('predictions/oof_strict.csv')
    require(digest(data)==PLAN['strict_sha256'],'internal CSV')
    full=list(csv.DictReader(io.StringIO(data.decode('utf8'))))
    require(len(full)==len(set(r['subject_id'] for r in full))==871 and
            sum(int(r['label']) for r in full)==403 and all(r['subject_id'] and r['site'] and r['label'] in {'0','1'} for r in full),'cohort')
    levels=sorted(set(r['site'] for r in full))
    require(len(levels)==17,'site coverage')
    streams={}
    for key,col in zip(STREAMS,PLAN['columns'],strict=True):
        # Unique in-memory keys are shared across columns. No source identifiers are written.
        streams[key]=[(f'{j:05}',r[col],int(r['label']),levels.index(r['site'])+1) for j,r in enumerate(full,1)]
        require(all(0<=Decimal(x[1])<=1 for x in streams[key]),'range')
    old,_=inputs.panels(raw)
    for m in STREAMS[:2]:
        for j in range(18):
            a=[(s,y) for _,s,y,g in streams[m] if not j or g==j]
            b=[(i.score,i.truth) for i in old[m.lower(),j]]
            require(a==b,'original panel alignment')
    for name,items,n in [('TWO',old['two',0],500),('WFNS',inputs.wfns(raw),113)]:
        require(len(items)==n,'second source size')
        streams[name]=[(f'{j:05}',o.score,int(o.truth),0) for j,o in enumerate(items,1)]
    return streams
def meta(name,group=0,precision='binary64',digits='raw'):
    cohort,unit,positive,fold,transform=('ABIDE-I-strict','participant','label=1',f'site-{group}' if group else 'pooled-17-LOSO','exported-OOF')
    if name in ('TWO','WFNS'):
        typ=name=='WFNS'
        cohort,unit,positive,fold,transform=('pROC-aSAH' if typ else 'two-class','original-file-row',
             'outcome=Poor' if typ else 'label=1','not-applicable','(grade-1)/4' if typ else 'stored-score')
    return dict(task='fixed-binary-'+cohort,cohort=cohort,positive_definition=positive,unit=unit,
                window='as-recorded',split='external',model=name,checkpoint='not-linked-per-row',fold=fold,
                seed='not-linked-per-row',precision=precision,scale='real',transform=transform+'-'+str(digits))
def prepare(folder,rows,metadata):
    folder.mkdir()
    for fn,field,idx in (('scores','score',1),('labels','y_true',2)):
        write(folder/(fn+'.csv'),[{'observation_id':x[0],field:x[idx]} for x in rows])
    spa.register(folder,metadata)
    return spa.load_scores(folder)
def trial(folder,sc,cut='0.50',withholding=None):
    pol=spa.freeze(cutoff=cut,reason='fixed public example')
    decisions=spa.apply(sc,pol,withholding=withholding)
    return spa.evaluate(decisions,spa.load_labels(folder))
def movement(left,right,group,cut):
    c=spa.compare(left,right,allow_changes=('scores','model'))
    require(c['changed_fields']==['model','scores'] and c['evaluated'] and not c['weight_changed_ids'],'paired eligibility')
    start,end=left.rows.scores.meta['model'],right.rows.scores.meta['model']
    n,p=c['n'],int(left.metrics['p'].value)
    row=dict(group=group,left=start,right=end,kind='fusion' if {start,end}&{'SP','GSP'} else 'component',
             cutoff=cut,n=n,p=p,neg=n-p)
    for typ in ('fn','fp'):
        a,b=int(left.metrics[typ].value),int(right.metrics[typ].value)
        new,gone=len(c['introduced_'+typ]),len(c['resolved_'+typ])
        require(a-gone==b-new>=0,'common partition')
        row.update({typ+'_'+k:v for k,v in dict(before=a,after=b,new=new,resolved=gone,common=a-gone,net=b-a).items()})
    for s in ('before','after','new','resolved','common','net'):
        row[s]=sum(row[t+'_'+s] for t in ('fn','fp'))
    row['gross']=len(c['changed_ids'])
    require(row['gross']==row['new']+row['resolved'] and row['net']==row['after']-row['before'],'paired identity')
    row.update(gross_rate=row['gross']/n,net_rate=row['net']/n,small_net=int(100*abs(row['net'])<=n))
    return row
def compare_all(num,tmp,src,out):
    results=[]
    groups=list(range(18)) if num==1 else [0]
    names=STREAMS[:2] if num==1 else STREAMS
    for g in groups:
        base={}
        for name in names:
            path=tmp/(name+str(g))
            dataset=[item for item in src[name] if not g or item[3]==g]
            base[name]=(path,prepare(path,dataset,meta(name,g)))
        for cut in PLAN['cutoffs'] if num==3 else ['0.50']:
            calc={n:trial(*base[n],cut) for n in names}
            for a,b in itertools.combinations(names,2):
                results.append(movement(calc[a],calc[b],f'S{g:02}' if g else 'pool',cut))
    require(len(results)==[0,18,21,357][num],'experiment size')
    if num==1:
        for key,x in results[0].items():
            if isinstance(x,int) and key!='small_net':
                require(x==sum(r[key] for r in results[1:]),'pooled counts')
    else:
        carry=read(out.parent/f'exp{num-1:02}'/('sites.csv' if num==2 else 'pairs.csv'))
        middle=[{k:str(v) for k,v in r.items()} for r in results if r['cutoff']=='0.50']
        require(middle[:1]==carry[:1] if num==2 else middle==carry,'anchor')
    write(out/['','sites.csv','pairs.csv','thresholds.csv'][num],results)
def rates(out):
    profiles=[]
    for typ,exp,file in [('sites',1,'sites.csv'),('pairs',2,'pairs.csv')]:
        for r in read(out.parent/f'exp{exp:02}'/file):
            rec=dict(source=typ,group=r['group'],left=r['left'],right=r['right'])
            for name,num,pop,minus in [('fn_resolved','fn_resolved','fn_before',None),('fn_new','fn_new','p','fn_before'),
                ('fp_resolved','fp_resolved','fp_before',None),('fp_new','fp_new','neg','fp_before'),
                ('resolved','resolved','before',None),('new','new','n','before'),('gross','gross','n',None),('net','net','n',None)]:
                x=int(r[num]);n=int(r[pop])-(int(r[minus]) if minus else 0)
                rec.update({name+'_num':x,name+'_den':n,name+'_rate':x/n if n else 'NA'})
            profiles.append(rec)
    require(len(profiles)==39,'rate rows')
    write(out/'rates.csv',profiles)
def main():
    ap=argparse.ArgumentParser()
    for f in ['study','raw','out','library']:
        ap.add_argument('--'+f,type=Path,required=f!='library')
    ap.add_argument('--experiment',default=0,type=int,choices=range(7))
    a=ap.parse_args()
    init(a)
    sys.path.insert(0,str(HERE))
    src=sources(a.raw)
    for num in ([a.experiment] if a.experiment else range(1,7)):
        out=a.out/f'exp{num:02}'
        out.mkdir(parents=True,exist_ok=False)
        with tempfile.TemporaryDirectory(dir=out) as d:
            tmp=Path(d)
            if num<=3:compare_all(num,tmp,src,out)
            elif num==4:
                import precision
                precision.run(sys.modules[__name__],tmp,src,out)
            elif num==5:
                import faults
                faults.run(sys.modules[__name__],tmp,out)
            else: rates(out)
        print('EXP-%02d completed'%num,flush=True)
if __name__=='__main__':main()
