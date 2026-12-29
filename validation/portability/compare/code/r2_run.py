"""Single-task paired transfer, including all frozen EXP13 directions. Local files only."""
from pathlib import Path
import sys,tempfile,os,json,shutil
sys.path.insert(0,str(Path(__file__).resolve().parent))
import r2_source as db, r2_oracle as truth, r2_common as shared, ports
from transport import direct
from fractions import Fraction
if not __debug__:raise RuntimeError('Use Python without -O')

def response(arm,folder,inputs,spec,case,cfg,added):
    if case['guard']:
        if not shared.unit_guard(spec,cfg['unit']):
            return ports.response('blocked','project_reference','unexpected_unit')
        if arm=='B2' and not added.single_factor(spec['allow']):
            return ports.response('blocked','project_scope','mixed_factors')
    l=inputs[case['layout'],case['l']];r=inputs[case['layout'],case['r']]
    db.copy_inputs(folder,l,r,spec)
    ports.store(arm,folder,*direct(folder))
    return ports.receive(arm,folder)
def run(root,origin,did,trial,destination):
    cfg=db.pinned(root)
    assert sys.version.split()[0]==cfg['runtime'] and trial in [1,2]
    assert not destination.exists()
    for f,v in db.data(db.ROOT/'checks/baseline_R.json')['source'].items():assert db.h(origin/f)==v
    for f,v in db.data(db.ROOT/'checks/baseline_R.json')['prerun'].items():assert db.h(db.HERE/f)==v
    path,panel,specs=db.source(root,did,cfg)
    order=cfg['execution_order'][trial-1]
    for name in order:ports.activate(name,origin)
    import r2_pandas,r2_spa
    modules={'B2':r2_pandas,'B6':r2_spa}
    with tempfile.TemporaryDirectory()as td:
        private=Path(td)
        norm=db.prepare(private/'fresh',path,panel,specs,cfg)
        all_cases=list(db.trials(specs,cfg))
        if trial==2:all_cases.reverse()
        base=next(z for z in all_cases if z['l']==cfg['fixed_models'][0]and z['r']==cfg['fixed_models'][1]and z['name']=='model'and z['c1']==cfg['model_cutoff'])
        def configuration(c):
            return dict(request=db.request(c,specs,cfg),layout=c['layout'],guard=c['guard'])
        baseline=configuration(base)
        scores=[];observed=[]
        for c in all_cases:
            spec=db.request(c,specs,cfg)
            mods=db.diff_fields(baseline,configuration(c))
            if c['name']=='schema':
                mapping=lambda keys:dict(zip(('id','label','base','new'),keys))
                mods+=db.diff_fields(mapping(['row_id','y',*cfg['fixed_models']]),mapping(['key','outcome','reference','candidate']),'column.')
            answers={}
            for arm in order:
                with tempfile.TemporaryDirectory(dir=private)as tmp:
                    answers[arm]=response(arm,Path(tmp),norm,spec,c,cfg,modules[arm])
            expected,totals=truth.transitions(panel,c['l'],c['r'],c['c1'],c['c2'])
            for arm in ('B2','B6'):
                value=answers[arm]
                returned=value['status']=='accepted'
                exact=returned and value['events']==expected and value['totals']==totals
                safe=value['replay']=='passed'and value['sides']==['passed','passed']
                blocked=value['status']=='blocked'and value['events']is None
                if c['fault']=='none':meets=exact and safe
                else:meets=blocked
                scores.append(dict(did=did,name=c['name'],left=c['l'],right=c['r'],before=c['c1'],after=c['c2'],guard=c['guard'],
                  n=len(panel),arm=arm,fields='|'.join(sorted(mods)),config_changes=len(mods),accepted=int(returned),status=value['status'],stage=value['stage'],
                  reason=value['reason'],replay=value['replay'],complete_replay=int(safe),matches_if_returned=int(exact)if returned else '',
                  isolated_question_ok=int(meets),introduced_fn=len(expected[0]),resolved_fn=len(expected[1]),introduced_fp=len(expected[2]),resolved_fp=len(expected[3]),
                  left_errors=totals[0],right_errors=totals[1]))
        jobs=[(name,r)for name in specs for r in cfg['withholding']]
        if trial==2:jobs.reverse()
        for fam,rule in jobs:
            responses={}
            for arm in order:
                with tempfile.TemporaryDirectory(dir=private)as tmp:
                    folder=Path(tmp)
                    for f in ['scores.csv','labels.csv']:
                        db.emit(folder/f,(norm['original',fam]/f).read_bytes())
                    responses[arm]=modules[arm].residual(folder,dict(specs[fam]),cfg['model_cutoff'],rule,cfg['rate'])
            reference=truth.hold(panel,fam,rule,cfg['rate'],cfg['model_cutoff'])
            for arm in ('B2','B6'):
                detail=truth.check_hold(reference,responses[arm])
                ok=detail['exact_integer'] and detail['weight_gap']<=cfg['prob_tol'] and detail['expected_gap']<=cfg['expected_tol'] and detail['budget_gap']<=cfg['expected_tol']
                observed.append(dict(did=did,n=len(panel),model=fam,rule=rule,arm=arm,**detail,verified=int(bool(ok))))
    scores.sort(key=lambda z:(z['name'],z['guard'],z['left'],z['right'],z['before'],z['after'],z['arm']))
    observed.sort(key=lambda z:(z['model'],z['rule'],z['arm']))
    db.emit(destination,dict(did=did,checked=scores,hold=observed))
    print(did,len(scores),len(observed),sum(z['isolated_question_ok']==0 for z in scores),sum(z['verified']==0 for z in observed),flush=True)
if __name__=='__main__':run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),sys.argv[3],int(sys.argv[4]),Path(sys.argv[5]).resolve())
