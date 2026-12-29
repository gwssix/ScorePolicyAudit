"""Local-only delivery layout and screening. No answers are sent to the recipient."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from files14 import *
from sender import assemble,normalized,byte_length
from oracle import designs
import base64,re,collections
def schema(layer,payload):
    for name,x in payload.items():
        b=base64.b64decode(x,validate=True)
        require(b and not any(bad in b for bad in [b'expected_answer',b'fault_type',b'scenario_id',b'development',b'holdout']), 'extraneous payload')
        if layer!=5:continue
        if name=='contract.json':
            assert set(json.loads(b))=={'transitions','allowed'}
        else:
            assert re.fullmatch(r'(left|right)/(input/(scores\.csv|labels\.csv|manifest\.json)|saved/run-[a-f0-9]{32}/(record\.json|policy\.json|rows\.csv|metrics\.csv))',name)
            if name.endswith('manifest.json'):assert json.loads(b)['seed']=='fixed'
            if name.endswith('record.json'):assert json.loads(b)['manifest']['seed']=='fixed'
    if layer==5:
        assert 'contract.json'in payload
        return
    assert list(payload)==['view.json']
    doc=json.loads(base64.b64decode(payload['view.json']))
    assert set(doc)==[{'rates'},{'matrix'},{'matrix','transitions'},{'matrix','transitions','sides'}][layer-1]
    if layer==1:
        assert len(doc['rates'])==2
        for x in doc['rates']:
            assert x is None or len(x)==3 and all(y is None or re.fullmatch(r'\d{1,3}\.\d\d',y)for y in x)
    else:
        assert len(doc['matrix'])==2 and all(row is None or (len(row)==4 and all(type(v)==int and v>=0 for v in row))for row in doc['matrix'])
    if layer>=3:
        t=doc['transitions'];assert t is None or len(t)==6 and all(type(v)==int and v>=0 for v in t)
    if layer==4:
        for side in doc['sides']:
            assert set(side)=={'task','split','rows'}
            assert all(len(z)==3 and re.fullmatch(r'\d{5}',z[0])and z[1]in(0,1)and z[2]in(0,1)for z in side['rows'])
def verify(base,scenario,level,case):
    series,c,side,missing=scenario
    if level<5 and c in ('intact','reorder_after_save','score_exchange_after_save','input_missing','common_unit','precision_change','undeclared_model'):
        assert base==case,'evidence leaked into a lower layer'
    if level!=5:return
    if c in ('reorder_after_save','score_exchange_after_save','stored_count_change','input_missing'):
        changed=[k for k in sorted(base.keys()|case.keys())if base.get(k)!=case.get(k)]
        if c=='input_missing':assert set(changed)=={side+'/input/'+n for n in ['scores.csv','manifest.json','labels.csv']}
        elif c=='stored_count_change':assert len(changed)==1 and changed[0].startswith(side+'/saved/')and changed[0].endswith('/metrics.csv')
        else:assert changed==[side+'/input/scores.csv']
def build(wheel,src,dest,phase,layout):
    assert not dest.exists()
    runtime_dir(dest/'scratch');room(dest)
    api=load(install(wheel,dest/'engine'))
    records=[];jobs=list(designs(phase));count=0
    for r in parse((src/'basis.csv').read_bytes()):
        n,s=map(int,(r['sample'],r['seed']))
        assert s in (range(201,207)if phase=='development'else range(207,213))
        path=src/'inputs/source'/f'p{n}-{s}.json'
        assert sha(path)==r['input_digest']
        sample=get(path)
        assert len(sample)==n
        with tempfile.TemporaryDirectory(dir=dest/'scratch')as td:
            cache={};base=None
            for pattern in jobs:
                bags=assemble(api,sample,s,pattern,cache,Path(td))
                if pattern[1]=='intact':base=bags
                for layer in range(1,6):
                    size=0;dg='';ref=''
                    if bags:
                        packet=bags[layer-1]
                        schema(layer,packet);verify(base[layer-1],pattern,layer,packet)
                        size=byte_length(packet);dg=normalized(packet)
                        # Content address deduplicates physical storage, never test counts.
                        b=dump(packet);ref=sha(b);p=dest/'parcels'/(ref+'.json')
                        if p.is_file():assert sha(p)==ref
                        else:write(p,b)
                    records.append(dict(n=n,seed=s,series=pattern[0],state=pattern[1],side=pattern[2],missing=pattern[3],
                           level=layer,generated=int(bool(bags)),logical_bytes=size,content_digest=dg,local_ref=ref))
            count+=len(cache)
    assert len(records)==len(jobs)*18*5
    export(dest/'routing.csv',records)
    export(layout,({k:v for k,v in r.items()if k!='local_ref'}for r in records))
    print('deliveries',len(records),'generated',sum(r['generated']for r in records),'unique sender snapshots',count,'distinct payloads',len(list((dest/'parcels').glob('*.json'))))
if __name__=='__main__':
    wheel,source,dest,phase,layout=sys.argv[1:]
    build(Path(wheel),Path(source),Path(dest),phase,Path(layout))
