"""Sender of authentic records. It does not receive expected outcomes."""
from pathlib import Path
import sys,json,tempfile,io,csv
sys.path.insert(0,str(Path(__file__).resolve().parent))
from files14 import dump,sha,write,parse,table
from transport import direct,restore,packet,encode,decode
import ports,r2_source as db
def paired(arm,base,request,inputs):
    with tempfile.TemporaryDirectory(dir=base)as d:
        p=Path(d)
        write(p/'spec.json',dump(request))
        for i,folder in enumerate(inputs):
            for f in ('scores.csv','labels.csv'):write(p/str(i)/f,(folder/f).read_bytes())
        ports.store(arm,p,*direct(p))
        assert not (p/'stop.json').exists()
        return packet(p)
def req(left,right,c='0.50',allow=('model','scores')):
    return dict(meta=[dict(left),dict(right)],cutoffs=['0.50',c],allow=list(allow))
def one(folder,m,out):
    spa=ports.spa
    spa.register(folder,dict(m))
    policy=spa.freeze(cutoff='0.50',reason='fixed audit test')
    r=spa.evaluate(spa.apply(spa.load_scores(folder),policy),spa.load_labels(folder),out=out)
    return packet(r.path.parent)
def public(root,did,base,arm):
    cfg=db.pinned(root)
    path,panel,specs=db.source(root,did,cfg)
    x=db.prepare(base/'materials',path,panel,specs,cfg,with_alternate=False)
    folders={m:x['original',m] for m in specs}
    a,b=cfg['fixed_models'];left=folders[a];right=folders[b]
    request=req(specs[a],specs[b])
    originals={}
    stock={}
    if arm=='B2':
        for m in specs:
            if m==a:continue
            record=paired(arm,base,req(specs[a],specs[m]),[left,folders[m]])
            stock[m]={'pair.json':record['pair.json']}
            if m==b:originals['model']=record
    else:
        for m,fd in folders.items():stock[m]=one(fd,specs[m],base/('audit_'+m))
        orig={'spec.json':encode(dump(request))}
        for i,m in enumerate((a,b)):
            orig.update({str(i)+'/'+k:z for k,z in packet(folders[m]).items()})
            orig.update({'saved'+str(i)+'/'+k:z for k,z in stock[m].items()})
        originals['model']=orig
    originals['cutoff']=paired(arm,base,req(specs[a],specs[a],'0.70',['cutoff']),[left,left])
    bad=req(specs[a],specs[b])
    for m in bad['meta']:m['unit']=cfg['changed_unit']
    originals['unit']=paired(arm,base,bad,[left,right])
    # A different internally coherent file set, produced by running the unchanged method.
    changed=base/'alternate';changed.mkdir()
    contents=parse((right/'scores.csv').read_bytes())
    contents[0]['score']='1.0'if float(contents[0]['score'])<.50 else '0.0'
    write(changed/'scores.csv',table(list(contents[0]),(list(r.values())for r in contents)))
    write(changed/'labels.csv',(right/'labels.csv').read_bytes())
    other=paired(arm,base,request,[left,changed])
    if arm=='B6':
        for k in list(other):
            if k.startswith('saved0/'):del other[k]
        other.update({k:v for k,v in originals['model'].items()if k.startswith('saved0/')})
    originals['other']=other
    # The added companion is reserved for the score-retaining scenario, never sent to the base receiver.
    support={m:encode((fd/'scores.csv').read_bytes())for m,fd in folders.items()}if arm=='B2'else {}
    index=dict(anchor=a,models=sorted(specs),question=['model','scores'],cutoff='0.70')
    return originals,dict(stock=stock,request=index),support
def synthetic(base,arm,n,index):
    import r1_fixture as fx
    plan=db.data(db.ROOT/'checks/r1_plan.json')
    before,_,_,_=fx.build(n,fx.stream(plan['master_seed'])[n,index])
    with tempfile.TemporaryDirectory(dir=base)as d:
        p=Path(d);restore(p,before)
        ports.store(arm,p,*direct(p))
        assert not (p/'stop.json').exists()
        return packet(p)
