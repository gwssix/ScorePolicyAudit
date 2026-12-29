"""Read the one previously frozen input in memory, never export participant data."""
from pathlib import Path
from itertools import combinations
from types import MappingProxyType
import hashlib, zipfile, io, csv, sys, math
from bounds import validate_unit, match_units

INPUT='e88dae0567cf204b5a164152a8a19c419ed7fb1bf89297dc5c5ad7bd1a9357f2'
WHEEL='d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d'
STRICT='53222a6baecd99d9e4f9fb0500100d88a9e27ad98ddb1068e06fe3d7100e5113'
COLUMNS=('svm','gnn','rf','lr','pheno','fusion_svm+pheno','fusion_gnn+svm+pheno')
NAMES=('SVM','GNN','RF','LR','PHENO','SP','GSP')
CUTS=('0.50','0.30','0.70')
LEGACY=tuple('0.%02d'%n for n in range(10,91,5))
PAIRS=tuple(combinations(NAMES,2))
DIRECTIONS=tuple(p for a,b in PAIRS for p in ((a,b),(b,a)))
SITES=tuple('S%02d'%i for i in range(1,18))
TYPES=('FN','FP')
def sha(data):
    return hashlib.sha256(data).hexdigest()
def verified(path,expected):
    value=path.read_bytes()
    if sha(value)!=expected: raise ValueError('unexpected input file digest')
    return value
def open_source(path):
    with zipfile.ZipFile(io.BytesIO(verified(path,INPUT))) as f:
        member=f.read('predictions/oof_strict.csv')
    if sha(member)!=STRICT: raise ValueError('unexpected strict CSV digest')
    reader=csv.DictReader(io.StringIO(member.decode('utf8')))
    assert len(reader.fieldnames)==10 and set(reader.fieldnames)==set(COLUMNS)|{'site','subject_id','label'}
    rows=list(reader)
    assert all(set(row)==set(reader.fieldnames) and row['label'] in ('0','1') for row in rows)
    truth=tuple(int(r['label']) for r in rows)
    source_ids=tuple(r['subject_id'] for r in rows)
    levels=sorted(set(r['site'] for r in rows))
    assert len(levels)==17 and all(s and s.strip() for s in levels)
    mapping=dict(zip(levels,SITES,strict=True))
    sites=tuple(mapping[r['site']] for r in rows)
    unit=validate_unit(source_ids,truth,sites)
    assert len(unit)==len(rows)==871 and sum(truth)==403
    texts={}
    for key,col in zip(NAMES,COLUMNS,strict=True):
        # No row deletion or imputation. All columns must cover the same complete cohort.
        valid=[r for r in rows if r[col] and math.isfinite(float(r[col])) and 0<=float(r[col])<=1]
        match_units(unit,validate_unit([r['subject_id'] for r in valid],[int(r['label']) for r in valid],
                                      [mapping[r['site']] for r in valid]))
        texts[key]=tuple(r[col] for r in rows)
    return truth,sites,texts

def bits(flags):
    return sum(1<<i for i,flag in enumerate(flags) if flag)
def group_masks(sites):
    masks={s:bits(x==s for x in sites) for s in SITES}
    assert all(masks.values()) and sum(v.bit_count() for v in masks.values())==len(sites)
    assert sum(masks.values())==(1<<len(sites))-1
    return masks

def run_release(wheel,truth,sites,texts):
    """Use pinned wheel APIs. Build the canonical CSV bytes and frozen snapshots in memory."""
    wheel=wheel.resolve(strict=True)
    verified(wheel,WHEEL)
    if 'scorepolicyaudit' in sys.modules: raise ValueError('use a fresh process')
    sys.path.insert(0,str(wheel))
    import scorepolicyaudit as spa
    from scorepolicyaudit.core import Scores, Labels
    from scorepolicyaudit.validation import _table, check_manifest, encode
    assert Path(spa.__file__).parents[1]==wheel and spa.__version__=='1.0.0'
    keys=tuple('%05d'%j for j in range(1,len(truth)+1))
    pos=bits(truth);all_rows=(1<<len(keys))-1
    classes={'FN':pos,'FP':all_rows^pos}
    lb=('observation_id,y_true\n'+''.join(f'{i},{y}\n' for i,y in zip(keys,truth,strict=True))).encode()
    labels=Labels(MappingProxyType(_table(lb,'y_true')),sha(lb))
    inputs={}
    for name in NAMES:
        sc=('observation_id,score\n'+''.join(f'{i},{x}\n' for i,x in zip(keys,texts[name],strict=True))).encode()
        meta=dict(task='fixed-binary-ABIDE-I-strict',cohort='ABIDE-I-strict',positive_definition='label=1',
                  unit='participant',window='as-recorded',split='external',model=name,checkpoint='not-linked-per-row',
                  fold='pooled-17-LOSO',seed='not-linked-per-row',precision='binary64',scale='real',
                  transform='exported-OOF-raw',schema_version='1',scores_sha256=sha(sc),labels_sha256=sha(lb))
        check_manifest(meta)
        ids,values,groups=_table(sc,'score',meta)
        assert ids==keys and values==tuple(map(float,texts[name]))
        inputs[name]=Scores(ids,values,groups,MappingProxyType(meta),sha(encode(meta)))
    masks={};checks=comparisons=ties=0
    for cut in LEGACY:
        decisions={};runs={};errors={}
        policy=spa.freeze(cutoff=cut,reason='fixed public example')
        for name,sc in inputs.items():
            raw=spa.apply(sc,policy)
            assert raw.decisions==tuple(int(float(x)>=float(cut)) for x in texts[name])
            ties+=sum(x==float(cut) for x in sc.values)
            assert not any(raw.allocation.weights)
            runs[name]=spa.evaluate(raw,labels)
            decisions[name]=bits(raw.decisions)
            errors[name]=decisions[name]^pos
            for typ,cover in classes.items():
                assert (errors[name]&cover).bit_count()==runs[name].metrics[typ.lower()].value
            checks+=1
        masks[cut]=errors
        for left,right in DIRECTIONS if cut in CUTS else PAIRS:
            c=spa.compare(runs[left],runs[right],allow_changes=('scores','model'))
            assert c['changed_fields']==['model','scores'] and c['evaluated'] and c['n']==len(keys)
            assert not c['weight_changed_ids']
            da,db=errors[left],errors[right]
            def validate(which,mask):
                expected={k for j,k in enumerate(keys) if (mask>>j)&1}
                assert len(c[which])==len(expected) and set(c[which])==expected
            validate('changed_ids',da^db)
            for typ,cover in classes.items():
                validate('introduced_'+typ.lower(),cover&db&~da)
                validate('resolved_'+typ.lower(),cover&da&~db)
            comparisons+=1
    assert (checks,comparisons)==(119,420)
    audit=dict(wheel_sha256=WHEEL,input_sha256=INPUT,csv_sha256=STRICT,software=spa.__version__,
               people=len(keys),positive=sum(truth),negative=len(keys)-sum(truth),sites=len(set(sites)),
               unique_keys=len(set(keys)),streams=len(texts),missing=0,scored_inputs=checks,
               decisions=checks*len(keys),equal_to_cutoff=ties,product_comparisons=comparisons,
               comparisons_by_cut='42 directions at each of the 3 study cutoffs, 21 pairs at each of 14 reference cutoffs',
               identity_checks_per_comparison=5,identity_set_mismatches=0,raw_outputs_written=False)
    return classes,masks,audit