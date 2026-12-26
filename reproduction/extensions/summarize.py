# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Prespecified summaries for figures, tables and case checks.
"""
import argparse,csv,itertools,json,statistics
from pathlib import Path
def need(test,msg):
    if not test:raise ValueError(msg)
def rows(path):
    with path.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def write(path,series):
    with path.open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(series[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(series)
def values(rows,key):return [int(x[key]) for x in rows]
def total(rows,key):return sum(values(rows,key))
def extrema(rows,key):
    field=values(rows,key)
    return [min(field),max(field)]
def stratum(key,field,data):
    return [x for x in data if x[key]==field]
def make(src,time_source,dest):
    dest.mkdir(exist_ok=False,parents=True)
    summary={}
    pool,*sites=rows(src/'exp01/sites.csv')
    summary['sites']=dict(n=len(sites),size=extrema(sites,'n'),positive=extrema(sites,'p'),
        fewer=sum(int(x['fn_net'])<0 for x in sites),more=sum(int(x['fn_net'])>0 for x in sites),
        unchanged=sum(int(x['fn_net'])==0 for x in sites),new=sum(int(x['fn_new'])>0 for x in sites),
        new_in_fewer=sum(int(x['fn_net'])<0 and int(x['fn_new'])>0 for x in sites),
        fn_range=extrema(sites,'fn_net'),fp_range=extrema(sites,'fp_net'))
    pairs=rows(src/'exp02/pairs.csv')
    grid=rows(src/'exp03/thresholds.csv')
    need(pairs[0]==pool and len(pairs)==21 and len(grid)==357,'agreement of main pair')
    turns=[]
    for p in pairs:
        a,b=p['left'],p['right']
        subset=[x for x in grid if x['left']==a and x['right']==b]
        signed=values(subset,'net')
        turns.append(dict(left=a,right=b,kind=p['kind'],lo=min(signed),hi=max(signed),
            negative=sum(x<0 for x in signed),tie=signed.count(0),positive=sum(x>0 for x in signed),
            both=int(min(signed)<0<max(signed)),net_at_half=p['net'],gross_at_half=p['gross'],
            gross_min=min(values(subset,'gross')),gross_max=max(values(subset,'gross'))))
    write(dest/'turns.csv',turns)
    summary['small_example']=min(pairs,key=lambda x:abs(int(x['net'])))
    for kind in ('component','fusion','all'):
        sub,sweep,info=(q if kind=='all' else stratum('kind',kind,q) for q in [pairs,grid,turns])
        near=stratum('small_net','1',sweep)
        summary[kind]=dict(n=len(sub),gross=extrema(sub,'gross'),small=total(sub,'small_net'),
          net=extrema(sub,'net'),both=total(info,'both'),swept=len(sweep),
          tie=sum(x['net']=='0' for x in sweep),tie_nonzero=sum(x['net']=='0' and x['gross']!='0' for x in sweep),
          small_sweep=len(near),near_gross=extrema(near,'gross'),near_nonzero=sum(x['gross']!='0' for x in near))
    a,g,p,b=[rows(src/'exp04'/(name+'.csv')) for name in ('allocations','gaps','profiles','bridge')]
    summary['bridge']=dict(n=len(b),differences=sum(sum(int(r[k] or 0) for k in ('weight_changes','decisions_changed','availability_changed'))>0 for r in b))
    summary['unavailable']=[{k:r[k] for k in ('stream','rule','pct','digits','candidates','k')} for r in a if r['status']=='shortage']
    precision=[];heat=[];effects=[]
    for label,n in [('OOF','871'),('TWO','500'),('WFNS','113')]:
        for digit in ['raw','4','3','2','1']:
            def select(data):
                return [q for q in data if q['n']==n and q['digits']==digit]
            ranked=[q for q in select(a) if q['rule']!='Random']
            ok=stratum('status','ok',ranked)
            compared=stratum('status','ok',select(g))
            fixed=[x for x in ok if x['switched']=='0' and x['raw_feasible']=='1']
            effect=lambda q:any(abs(float(q[z+'_delta']))>1e-10 for z in ('fn','fp'))
            worst=max(compared,key=lambda x:float(x['gap']))
            precision.append(dict(group=label,digits=digit,streams=len(select(p)),switch_total=total(select(p),'switched'),
                switch_max=max(values(select(p),'switched')),ranked=len(ranked),eligible=len(ok),split=total(ok,'split'),
                matched=len(compared),diff=total(compared,'differs'),max_pp=100*float(worst['gap']),
                peak_stream=worst['stream'],peak_pct=worst['pct'],peak_left=worst['left'],peak_right=worst['right'],peak_error=worst['error'],
                fixed_decisions=len(fixed),fixed_weight_changes=sum(int(x['weight_changes'])>0 for x in fixed),
                fixed_residual_changes=sum(effect(x) for x in fixed)))
            for pct in ('1','5','10','15','20','25','30'):
                valid=stratum('pct',pct,ok);subset=stratum('pct',pct,compared)
                heat.append(dict(group=label,digits=digit,pct=pct,eligible=len(valid),split=total(valid,'split'),
                    matched=len(subset),diff=total(subset,'differs'),max_pp=max(100*float(x['gap']) for x in subset)))
            for q in ok:
                if q['raw_feasible']=='1':
                    for kind in ('fn','fp'):
                        effects.append(dict(stream=q['stream'],digits=digit,pct=q['pct'],rule=q['rule'],metric=kind,
                            switched=q['switched'],split=q['split'],raw_change=q[kind+'_delta'],
                            decision=q[kind+'_decision'],allocation=q[kind+'_weight']))
    write(dest/'precision.csv',precision)
    write(dest/'quota.csv',heat)
    write(dest/'effects.csv',effects)
    summary['precision_cases']=dict(valid=sum(x['status']=='ok' for x in a),allocations=len(a),laws=2*len(g),eligible_laws=2*sum(x['status']=='ok' for x in g))
    trials=rows(src/'exp05/trials.csv')
    times=rows(time_source)
    need({tuple(x[k] for k in ['n','seed','scenario','method','group']) for x in trials}==
        {tuple(x[k] for k in ['n','seed','scenario','method','group']) for x in times} and len(times)==1512,'timing coverage')
    alerts=[];timing=[];summary['methods']={}
    for method in ('inner','checked','audit'):
        actual=stratum('method',method,trials)
        for case in dict.fromkeys(x['scenario'] for x in actual):
            pick=stratum('scenario',case,actual);g=pick[0]['group']
            alerts.append(dict(method=method,scenario=case,group=g,n=len(pick),alerts=total(pick,'alert'),
               misses=len(pick)-total(pick,'alert') if g=='fault' else None,
               accurate=total(pick,'correct_reason') if g=='fault' else None,
               replay_failed=sum(q['replay']=='failed' for q in pick),replay_passed=sum(q['replay']=='passed' for q in pick),
               replay_untested=sum(q['replay'] in ('unavailable','not_checked') for q in pick)))
        faults,clean,blind=(stratum('group',q,actual) for q in ('fault','valid','unobservable'))
        summary['methods'][method]=dict(detected=total(faults,'alert'),faults=len(faults),attributed=total(faults,'correct_reason'),
            false_blocks=total(clean,'alert'),normal=len(clean),ignored=len(blind)-total(blind,'alert'),
            accepted_replays=sum(q['replay']=='passed' for q in clean),
            failed_replays=sum(q['replay']=='failed' for q in faults),
            summary_incidental=sum(q['summary_matches']=='1' for q in faults))
        for category,n in itertools.product(('valid','fault','unobservable'),('32','128','512','all')):
            pick=[float(q['elapsed_ns'])/1e6 for q in times if q['group']==category and q['method']==method and n in ('all',q['n'])]
            lo,mid,hi=statistics.quantiles(pick,n=4,method='inclusive')
            timing.append(dict(method=method,group=category,n=n,cases=len(pick),median_ms=mid,p25_ms=lo,p75_ms=hi))
    write(dest/'detection.csv',alerts)
    write(dest/'time_summary.csv',timing)
    summary['rates']=rows(src/'exp06/rates.csv')[0]
    with (dest/'summary.json').open('x',encoding='utf8',newline='\n') as f:
        f.write(json.dumps(summary,sort_keys=True,indent=2,allow_nan=False)+'\n')
    print('All six experiment summaries generated.')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for q in ['src','times','out']:parser.add_argument('--'+q,type=Path,required=True)
    args=parser.parse_args()
    make(args.src,args.times,args.out)
