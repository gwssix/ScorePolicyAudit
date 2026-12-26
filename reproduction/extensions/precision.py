# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Controlled rounding of public score representations, no model fitting.
"""
from decimal import Decimal, ROUND_HALF_EVEN
from itertools import combinations,product
from math import fsum
def rounded(v,d):
    return v if d=='raw' else format(Decimal(v).quantize(Decimal(1).scaleb(-d),rounding=ROUND_HALF_EVEN),'f')
def error_vector(run,truth,typ):
    return [int(y==int(typ=='fn') and y!=p) for y,p in zip(truth,run.rows.decisions,strict=True)]
def allocation(s,fields,run,original,truth):
    w=run.rows.allocation
    base=original.rows.allocation.weights
    ok=w.weights is not None
    s.require(ok==(w.candidates>=w.k) and (not ok or abs(fsum(w.weights)-w.k)<1e-10),'quota')
    row=dict(**fields,rule=w.rule,status='ok' if ok else 'shortage',candidates=w.candidates,
             strict=w.strict,m=w.m,d=w.d,split=int(0<w.d<w.m),raw_feasible=int(base is not None),
             weight_changes=sum(abs(x-y)>1e-12 for x,y in zip(base,w.weights)) if ok and base else None)
    for typ in ('fn','fp'):
        mean=run.metrics['remaining_'+typ].value
        y0=error_vector(original,truth,typ)
        y1=error_vector(run,truth,typ)
        total=decision=weight=None
        if ok and base:
            total=mean-original.metrics['remaining_'+typ].value
            decision=fsum((e1-e0)*(1-a) for e0,e1,a in zip(y0,y1,base,strict=True))
            weight=fsum(e1*(a-b) for e1,a,b in zip(y1,base,w.weights,strict=True))
            s.require(abs(decision+weight-total)<1e-10,'residual decomposition')
        row.update({typ+'_'+k:v for k,v in dict(count=sum(y1),minimum=run.metrics[typ+'_min'].value,
            mean=mean,maximum=run.metrics[typ+'_max'].value,delta=total,decision=decision,weight=weight).items()})
    return row
def law(s,fields,a,b,metric,coupling):
    ref=dict(**fields,left=a.rows.allocation.rule,right=b.rows.allocation.rule,error=metric,coupling=coupling)
    if a.rows.allocation.weights is None or b.rows.allocation.weights is None:
        return dict(**ref,status='shortage',method=None,minimum=None,mean=None,maximum=None,lt=None,eq=None,gt=None,reversal=None)
    r=s.spa.contrast_bounds(a,b,metric='remaining_'+metric,coupling=coupling,probability_method='exact')
    s.require(r['status']=='ok' and r['used_method']=='exact' and r['direction']=='right_minus_left','exact contrast unavailable')
    c,p=r['bounds'],r['probability']
    s.require(abs(fsum(float(p[key]) for key in ['lt','eq','gt'])-1)<1e-12,'probability sum')
    s.require(abs(float(c['mean'])-(b.metrics['remaining_'+metric].value-a.metrics['remaining_'+metric].value))<1e-10,'sign')
    return dict(**ref,status='ok',method=r['used_method'],minimum=c['min'],mean=c['mean'],maximum=c['max'],
                lt=p['lt'],eq=p['eq'],gt=p['gt'],reversal=p['reversal'])
def run(s,tmp,src,out):
    allocs,results,gaps,profiles,bridge=[],[],[],[],[]
    plan=s.PLAN
    for name in plan['streams']+plan['references']:
        rows=src[name];n=len(rows)
        truth=[o[2] for o in rows]
        initial={}
        oldfolder=tmp/(name+'-binary64')
        old=s.prepare(oldfolder,rows,s.meta(name))
        olddec=s.trial(oldfolder,old).rows.decisions
        for dig in plan['digits']:
            encoded=[(j,rounded(score,dig),y,g) for j,score,y,g in rows]
            f=tmp/(name+'-'+str(dig))
            sc=s.prepare(f,encoded,s.meta(name,precision='decimal',digits=dig))
            fixed=s.trial(f,sc)
            p=fixed.rows.decisions
            if dig=='raw':rawdec=p
            up=sum(b>a for a,b in zip(rawdec,p))
            down=sum(b<a for a,b in zip(rawdec,p))
            profiles.append(dict(stream=name,digits=dig,n=n,positive=sum(truth),different_values=len(set(sc.values)),
              switched=up+down,to_positive=up,to_negative=down,binary64_disagreement=sum(b!=a for a,b in zip(olddec,p)) if dig=='raw' else None,
              fn=fixed.metrics['fn'].value,fp=fixed.metrics['fp'].value))
            for pct in plan['percent']:
                rate=f'{pct/100:.2f}'
                key=dict(stream=name,digits=dig,n=n,pct=pct,k=(n*pct+50)//100,switched=up+down)
                this={}
                for rule in plan['rules']:
                    trial=s.trial(f,sc,withholding=(rule,rate))
                    s.require(trial.rows.decisions==p and trial.rows.allocation.k==key['k'],'policy')
                    this[rule]=trial
                    if dig=='raw':
                        initial[rule,pct]=trial
                        historical=s.trial(oldfolder,old,withholding=(rule,rate))
                        wa,wb=historical.rows.allocation.weights,trial.rows.allocation.weights
                        bridge.append(dict(stream=name,rule=rule,pct=pct,decisions_changed=sum(a!=b for a,b in zip(olddec,p)),
                          availability_changed=int((wa is None)!=(wb is None)),
                          weight_changes=sum(x!=y for x,y in zip(wa,wb)) if wa and wb else None))
                    allocs.append(allocation(s,key,trial,initial[rule,pct],truth))
                for (one,two),metric in product(combinations(plan['rules'],2),plan['metrics']):
                    a,b=this[one],this[two]
                    pair=[law(s,key,a,b,metric,mode) for mode in plan['couplings']]
                    results.extend(pair)
                    gap=None
                    if pair[0]['status']=='ok':
                        gap=max(abs(Decimal(pair[0][f])-Decimal(pair[1][f])) for f in ('lt','eq','gt'))
                    gaps.append(dict(**key,left=one,right=two,error=metric,status=pair[0]['status'],gap=gap,
                        differs=None if gap is None else int(gap>Decimal('1e-12'))))
        print('Completed grid for',name,flush=True)
    for file,data,count in [('profiles',profiles,45),('allocations',allocs,1260),('contrasts',results,7560),
                            ('gaps',gaps,3780),('bridge',bridge,252)]:
        s.require(len(data)==count,'grid size')
        s.write(out/(file+'.csv'),data)
