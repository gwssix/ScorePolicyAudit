"""Verify the unmodified v1.0.0 wheel against the public test panels, in memory."""
from common import *
from types import MappingProxyType
def prepare(path):
    wheel=path.resolve(strict=True)
    require(sha(wheel.read_bytes())==WHEEL and 'scorepolicyaudit' not in sys.modules,'wheel identity, use clean process')
    sys.path.insert(0,str(wheel))
    import scorepolicyaudit as spa
    from scorepolicyaudit.core import Scores,Labels
    from scorepolicyaudit.validation import _table,check_manifest,encode
    require(Path(spa.__file__).parents[1]==wheel and spa.__version__=='1.0.0','wrong installed version')
    return spa,Scores,Labels,_table,check_manifest,encode
def work(task):
    desc,panel,wheel=task
    if not hasattr(work,'api'):work.api=prepare(wheel)
    spa,Scores,Labels,_table,check_manifest,encode=work.api
    d=desc['did'];t=desc['task'];src=desc['source']
    keys,truth,rec,chosen=inputdata(panel,desc)
    n=len(keys);positives={k for k,y in zip(keys,truth,strict=True) if y}
    assert len(positives)==int(desc['P'])
    labels_raw=('observation_id,y_true\n'+''.join(f'{k},{y}\n'for k,y in zip(keys,truth,strict=True))).encode()
    labels=Labels(MappingProxyType(_table(labels_raw,'y_true')),sha(labels_raw))
    assert dict(zip(keys,truth,strict=True))==_table(labels_raw,'y_true')
    prepared={};model_rows=[];comparisons=[];identity_sets=0
    for mod in chosen:
        fam=mod['family'];arr=tuple(float.fromhex(z[fam])for z in rec)
        assert all(math.isfinite(u) and 0<=u<=1 for u in arr)
        assert seq(x.hex()for x in arr)==mod['vector_sha256']
        text=('observation_id,score\n'+''.join(f'{k},{v!r}\n'for k,v in zip(keys,arr,strict=True))).encode()
        model=src+'-'+t+'-'+mod['public_id']
        meta=dict(task='binary-openml-'+t,cohort='openml-'+d+'-version-'+desc['dataset_version'],
          positive_definition='source-class-'+desc['event'],unit='original-test-row',window='as-recorded',
          split='external',model=model,checkpoint='as-archived-with-configuration',fold='repeat0-test0',
          seed='not-harmonized-between-configurations',precision='binary64',scale='probability',
          transform='published-probability-aligned-to-task-event',schema_version='1',scores_sha256=sha(text),labels_sha256=sha(labels_raw))
        check_manifest(meta);ids,values,groups=_table(text,'score',meta)
        assert ids==keys and tuple(v.hex() for v in values)==tuple(x.hex()for x in arr)
        prepared[fam]=Scores(ids,values,groups,MappingProxyType(meta),sha(encode(meta)))
    for cutoff in CUTS:
        policy=spa.freeze(cutoff=cutoff,reason='EXP13 fixed threshold with no withholding')
        audit={};pred={};sets={}
        for f,scores in prepared.items():
            raw=spa.apply(scores,policy)
            assert not any(raw.allocation.weights) and tuple(int(x>=float(cutoff))for x in scores.values)==raw.decisions
            predicted={k for k,y in zip(keys,raw.decisions,strict=True)if y}
            pred[f]=predicted
            result=spa.evaluate(raw,labels)
            fn=positives-predicted;fp=predicted-positives
            assert result.metrics['fn'].value==len(fn) and result.metrics['fp'].value==len(fp)
            audit[f]=result;sets[f]=(fn,fp)
            model_rows.append(dict(did=d,cutoff=cutoff,family=f,n=n,P=len(positives),FN=len(fn),FP=len(fp),
                TP=len(positives)-len(fn),TN=n-len(positives)-len(fp),errors=len(fn)+len(fp),
                equals_cutoff=sum(v==float(cutoff) for v in scores.values),withheld=0))
        for left,right in itertools.permutations(prepared,2):
            comp=spa.compare(audit[left],audit[right],allow_changes=('scores','model'))
            assert comp['n']==n and comp['evaluated'] and not comp['weight_changed_ids']
            assert comp['changed_fields']==['model','scores']
            an,ap=sets[left];bn,bp=sets[right]
            checks=dict(changed_ids=pred[left]^pred[right],introduced_fn=bn-an,resolved_fn=an-bn,introduced_fp=bp-ap,resolved_fp=ap-bp)
            for k,v in checks.items():
                assert len(comp[k])==len(v) and set(comp[k])==v
                identity_sets+=1
            comparisons.append(dict(did=d,cutoff=cutoff,left=left,right=right,n=n,P=len(positives),
               error_before=len(an)+len(ap),error_after=len(bn)+len(bp),changed=len(comp['changed_ids']),
               new_FN=len(comp['introduced_fn']),resolved_FN=len(comp['resolved_fn']),
               new_FP=len(comp['introduced_fp']),resolved_FP=len(comp['resolved_fp'])))
    return model_rows,comparisons,identity_sets
def run(panels,wheel,dest,workers=1):
    import concurrent.futures as cf
    l=lock();tasks=[(d,panels,wheel)for d in data()]
    assert workers in (1,2,3)
    if workers==1:out=[work(v)for v in tasks]
    else:
        # The parent must know the same wheel for typed exceptions from Windows workers.
        work.api=prepare(wheel)
        with cf.ProcessPoolExecutor(max_workers=workers)as pool:out=list(pool.map(work,tasks))
    a=[r for m,_,_ in out for r in m]
    b=[r for _,p,_ in out for r in p]
    counts=sum(z for _,_,z in out)
    assert len(a)==l['selected_models']*3 and len(b)==l['directed_all_thresholds']
    assert sum(t['n']for t in a)==l['decision_cells_one_threshold']*3 and counts==len(b)*5
    dst=dest/'tables'
    out_csv(dst/'decisions.csv',a)
    out_csv(dst/'directions.csv',b)
    summary=dict(software='ScorePolicyAudit 1.0.0',wheel_sha256=WHEEL,selection_lock=SEAL,
       test_tasks=len(tasks),model_evaluations=len(a),decision_cells=sum(q['n']for q in a),
       cutoff_ties=sum(q['equals_cutoff']for q in a),withheld=sum(q['withheld']for q in a),
       directional_comparisons=len(b),identity_sets_checked=counts,identity_mismatches=0,
       interpretation='Verified stored-score comparisons only. Upstream model fitting and original producer logs not replayed.')
    out_json(dest/'checks/product.json',summary)
    return summary
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('panels',type=Path);p.add_argument('wheel',type=Path)
    p.add_argument('dest',type=Path);p.add_argument('--workers',type=int,default=1)
    q=p.parse_args();print(run(q.panels,q.wheel,q.dest,q.workers))
