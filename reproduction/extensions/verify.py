# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Independent aggregate reconstruction for the extended SoftwareX analysis.
Uses standard Python only. No product, kit, experiment or plotting imports.
"""
import argparse,csv,io,itertools,json,sys,hashlib,zipfile
from collections import Counter,defaultdict
from fractions import Fraction as Q
from pathlib import Path
from decimal import Decimal
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from distribution import compare,enumerate_toy

COLUMNS=dict(SVM='svm',GNN='gnn',RF='rf',LR='lr',PHENO='pheno',SP='fusion_svm+pheno',GSP='fusion_gnn+svm+pheno')
CUTS=[f'0.{i:02}' for i in range(10,91,5)]
BUDGETS=(1,5,10,15,20,25,30)
RULES=('Closest','Highest','Highest-below','Random')
COUNTS=Counter()
DIFF=defaultdict(int)

def require(v,detail):
    if not v: raise ValueError(detail)
def verify(a,b,category,err='exact'):
    COUNTS[category]+=1
    if err=='exact' or b is None:
        require(str(a)==('' if b is None else str(b)),category+' disagrees')
    else:
        diff=abs(Q(a)-Q(b))
        DIFF[err]=max(DIFF[err],diff)
        require(diff<=Q(1,10**(10 if err=='count' else 12)),category+' outside '+err+' tolerance')
def csvrows(path):
    with path.open(encoding='utf8',newline='') as f:return list(csv.DictReader(f))
def table(path,keys,n):
    rows=csvrows(path)
    res={tuple(x[k] for k in keys.split()):x for x in rows}
    require(len(res)==len(rows)==n,path.stem+' size/duplicate key')
    return res
def load(raw,analysis):
    sys.path.insert(0,str(analysis.resolve(strict=True)))
    import independent
    ref=independent.unpack(raw)
    with zipfile.ZipFile(raw/'Zenodo_Deposit.zip') as q:
        b=q.read('predictions/oof_strict.csv')
    require(hashlib.sha256(b).hexdigest()=='53222a6baecd99d9e4f9fb0500100d88a9e27ad98ddb1068e06fe3d7100e5113','strict export')
    rows=list(csv.DictReader(io.StringIO(b.decode())))
    require(len(rows)==871 and len(set(x['subject_id'] for x in rows))==871,'keys')
    levels=sorted(set(x['site'] for x in rows))
    require(len(levels)==17,'sites')
    groups={'pool':set(range(871))}
    for idx,level in enumerate(levels):
        groups[f'S{idx+1:02}']={i for i,r in enumerate(rows) if r['site']==level}
    source={name:[(row[var],int(row['label'])) for row in rows] for name,var in COLUMNS.items()}
    for name,refname in [('TWO','two'),('WFNS','ordinal')]:
        source[name]=[(repr(v),y) for v,y in ref[refname,0]]
    return source,groups

def movement(source,groups,new,legacy):
    sites=table(new/'exp01/sites.csv','group',18)
    pairs=table(new/'exp02/pairs.csv','left right',21)
    grid=table(new/'exp03/thresholds.csv','left right cutoff',357)
    rates=table(new/'exp06/rates.csv','source group left right',39)
    truth={i for i,(_,v) in enumerate(source['SVM']) if v}
    scores={n:list(map(lambda r:float(r[0]),source[n])) for n in COLUMNS}
    def one(l,r,cut,g,which,row):
        ids=groups[g];n=len(ids);pos=truth&ids;neg=ids-pos
        a,b=({i for i in ids if scores[t][i]>=float(cut)} for t in (l,r))
        v={'group':g,'left':l,'right':r,'cutoff':cut,'n':n,'p':len(pos),'neg':len(neg),
            'kind':'fusion' if {l,r}&{'SP','GSP'} else 'component'}
        for typ,x,y in [('fn_',pos-a,pos-b),('fp_',neg&a,neg&b),('',pos^a,pos^b)]:
            for label,i in [('before',len(x)),('after',len(y)),('new',len(y-x)),('resolved',len(x-y)),
                            ('common',len(x&y)),('net',len(y)-len(x))]:
                v[typ+label]=i
        v['gross']=len(a^b);v['small_net']=int(abs(Q(v['net'],n))<=Q(1,100))
        for name,x in v.items():verify(row[name],x,which)
        for k in ['net','gross']:verify(row[k+'_rate'],Q(v[k],n),which,'fraction')
        if which=='grid':return
        entry=rates[which,g,l,r]
        risk={'fn_new':len(pos&a),'fn_resolved':len(pos-a),'fp_new':len(neg-a),'fp_resolved':len(neg&a),
              'new':n-len(pos^a),'resolved':len(pos^a),'gross':n,'net':n}
        for key,den in risk.items():
            verify(entry[key+'_num'],v[key],'rates')
            verify(entry[key+'_den'],den,'rates')
            if den:verify(entry[key+'_rate'],Q(v[key],den),'rates','fraction')
            else:verify(entry[key+'_rate'],'NA','rates')
    for g in groups:one('SVM','GNN','0.50',g,'sites',sites[g,])
    for a,b in itertools.combinations(COLUMNS,2):
        one(a,b,'0.50','pool','pairs',pairs[a,b])
        for c in CUTS:one(a,b,c,'pool','grid',grid[a,b,c])
    old=table(legacy/'panels.csv','model panel rule',185)
    for idx,g in enumerate(groups):
        for arm,side in [('svm','before'),('gnn','after')]:
            ref=old[arm,str(idx),'None']
            for key in ('fn','fp'):
                verify(sites[g,][key+'_'+side],ref[key],'legacy_events')
    return old
def ranking(values,rule,k):
    groups=defaultdict(set)
    for j,val in enumerate(values):
        if rule=='Highest-below' and val>=0.5:continue
        metric=0 if rule=='Random' else abs(val-(Q(1,2) if isinstance(val,Q) else .5)) if rule=='Closest' else -val
        groups[metric].add(j)
    count=sum(len(s) for s in groups.values())
    if count<k:return count,None
    strict=set()
    for edge in sorted(groups):
        g=groups[edge]
        if len(strict)+len(g)>=k:
            return count,(strict,g,k-len(strict))
        strict.update(g)
    raise ValueError('missing boundary')
def selected(triple,errors):
    a,b,d=triple
    return len(a&errors)+Q(d*len(b&errors),len(b))
def changes(left,right,n):
    if left is None or right is None:return None
    def levels(triple):
        a,b,d=triple
        levels={Q(1):set(a),Q(0):set(range(n))-a-b}
        levels.setdefault(Q(d,len(b)),set()).update(b)
        return levels
    a,b=levels(left),levels(right)
    return n-sum(len(b.get(value,set())&subset) for value,subset in a.items())
def mistakes(val,truth):
    flag={i for i,x in enumerate(val) if x>=.5}
    return flag,{'fn':truth-flag,'fp':flag-truth}
def precision(source,new,old):
    folder=new/'exp04'
    profiles=table(folder/'profiles.csv','stream digits',45)
    allocs=table(folder/'allocations.csv','stream digits pct rule',1260)
    bridge=table(folder/'bridge.csv','stream rule pct',252)
    contrasts=table(folder/'contrasts.csv','stream digits pct left right error coupling',7560)
    gaps=table(folder/'gaps.csv','stream digits pct left right error',3780)
    cases=Counter()
    for name,rows in source.items():
        n=len(rows)
        labels={i for i,(_,y) in enumerate(rows) if y}
        source_values=[Q(x) for x,y in rows]
        binary=[float(x) for x,y in rows]
        baseline,base_err=mistakes(source_values,labels)
        binary_pos,_=mistakes(binary,labels)
        initial={}
        for digit in ['raw','4','3','2','1']:
            if digit=='raw':v=source_values
            else:
                factor=10**int(digit)
                v=[Q(round(x*factor),factor) for x in source_values]
            pred,err=mistakes(v,labels)
            switched=len(pred^baseline)
            profile=profiles[name,digit]
            for k,val in dict(n=n,positive=len(labels),different_values=len(set(v)),switched=switched,
              to_positive=len(pred-baseline),to_negative=len(baseline-pred),
              binary64_disagreement=len(binary_pos^baseline) if digit=='raw' else None,fn=len(err['fn']),fp=len(err['fp'])).items():
                verify(profile[k],val,'profiles')
            for pct in BUDGETS:
                k=(pct*n*2+100)//200
                pref=(name,digit,str(pct))
                selections={}
                for rule in RULES:
                    rec=allocs[pref+(rule,)]
                    cand,triple=ranking(v,rule,k)
                    selections[rule]=triple
                    if digit=='raw':
                        initial[rule,pct]=triple
                        direct=bridge[name,rule,str(pct)]
                        _,historic=ranking(binary,rule,k)
                        verify(direct['decisions_changed'],len(binary_pos^baseline),'bridge')
                        verify(direct['availability_changed'],int((historic is None)!=(triple is None)),'bridge')
                        verify(direct['weight_changes'],changes(historic,triple,n),'bridge')
                    original=initial[rule,pct]
                    strict,b,d=triple or (set(),set(),0)
                    status='ok' if triple else 'shortage'
                    cases['allocation_'+status]+=1
                    for col,value in dict(n=n,k=k,switched=switched,candidates=cand,status=status,
                      strict=len(strict),m=len(b),d=d,split=int(0<d<len(b)),raw_feasible=int(original is not None),
                      weight_changes=changes(original,triple,n)).items():verify(rec[col],value,'allocations')
                    for kind,e in err.items():
                        before=base_err[kind]
                        vals=dict(count=len(e),minimum=None,mean=None,maximum=None,delta=None,decision=None,weight=None)
                        if triple:
                            mid=len(e)-selected(triple,e)
                            vals.update(minimum=len(e-strict)-min(d,len(e&b)),mean=mid,
                                        maximum=len(e-strict)-max(0,d-len(b-e)))
                            if original:
                                a=len(before)-selected(original,before)
                                b0=len(e)-selected(original,e)
                                vals.update(delta=mid-a,decision=b0-a,weight=mid-b0)
                        for col,value in vals.items():
                            tag='exact' if col in ('minimum','maximum','count') else 'count'
                            verify(rec[kind+'_'+col],value,'allocation_fields',tag)
                        if digit=='raw' and pct==20 and name in ('SVM','GNN','TWO'):
                            prev=old[name.lower(),'0',rule]
                            verify(prev['remaining_'+kind],vals['mean'],'legacy_means','count')
                for left,right in itertools.combinations(RULES,2):
                    one,two=selections[left],selections[right]
                    for kind in ('fn','fp'):
                        key=pref+(left,right,kind)
                        pair=[]
                        for shared in (True,False):
                            row=contrasts[key+('shared_rank' if shared else 'independent',)]
                            status='ok' if one and two else 'shortage'
                            cases['contrast_'+status]+=1
                            for col,value in dict(n=n,k=k,switched=switched,status=status,method='exact' if one and two else None).items():
                                verify(row[col],value,'law_keys')
                            if not one or not two:
                                for col in ('minimum','maximum','mean','lt','eq','gt','reversal'):verify(row[col],None,'missing_law')
                                continue
                            lo,hi,mu,l,e,g=compare(one,two,err[kind],shared)
                            verify(row['minimum'],lo,'extremes')
                            verify(row['maximum'],hi,'extremes')
                            verify(row['mean'],mu,'means','count')
                            for col,val in [('lt',l),('eq',e),('gt',g),('reversal',l if mu>0 else g if mu<0 else None)]:
                                verify(row[col],val,'sign_probabilities','probability')
                            pair.append((l,e,g))
                        gap=max(abs(x-y) for x,y in zip(*pair)) if pair else None
                        for col,val in dict(n=n,k=k,switched=switched,status=status,differs=int(gap>Q(1,10**12)) if pair else None).items():
                            verify(gaps[key][col],val,'coupling_keys')
                        verify(gaps[key]['gap'],gap,'coupling_gaps','probability')
    return dict(cases)
def faults(new):
    cases=['missing_key','duplicate_key','label','split','scale','model','cutoff','changed_bytes','reordered_after']
    normal=['clean','reordered_before','allowed_model','allowed_cutoff']
    blind='shared_false_unit'
    fixtures=cases+normal+[blind]
    methods=['inner','checked','audit']
    results=table(new/'exp05/trials.csv','scenario method n seed',1512)
    costs=table(new/'exp05/times.csv','scenario method n seed',1512)
    rotations=Counter()
    # Expected outcomes are based on the contract, not the observed method statuses.
    for case,m,n,seed in itertools.product(fixtures,methods,(32,128,512),range(101,113)):
        key=(case,m,str(n),str(seed))
        row=results[key]
        timing=costs[key]
        valid=case in normal
        group='valid' if valid else 'unobservable' if case==blind else 'fault'
        post=case in ('changed_bytes','reordered_after')
        cause='ok' if valid else 'external_only' if case==blind else 'integrity' if post else case
        hit=case in cases and m!='inner'
        code='unavailable' if m=='inner' else ('failed' if post else 'not_checked') if hit else 'passed'
        correct=None if hit and not post else int(case not in ('missing_key','duplicate_key'))
        for field,val in dict(group=group,expected=cause,cause=cause if hit else 'ok',alert=int(hit),correct_reason=int(hit) if case in cases else None,
                              replay=code,summary_matches=correct,records_match=correct).items():
            verify(row[field],val,'synthetic_'+field)
        verify(timing['group'],group,'timing')
        require(int(timing['elapsed_ns'])>0,'clock')
        rotations[case,m,n,int(timing['order'])]+=1
    require(len(rotations)==14*3*3*3 and set(rotations.values())=={4},'order balance')
    for case,n,seed in itertools.product(fixtures,(32,128,512),range(101,113)):
        require({int(costs[case,m,str(n),str(seed)]['order']) for m in methods}=={1,2,3},'method sequence')
    return dict(trials=len(results),per_method_faults=324,valid=144,external_only=36)
def main():
    p=argparse.ArgumentParser()
    for name in ['raw','analysis','legacy','new']:
        p.add_argument('--'+name,required=True,type=Path)
    args=p.parse_args()
    toy=enumerate_toy()
    src,part=load(args.raw,args.analysis)
    old=movement(src,part,args.new,args.legacy)
    result=precision(src,args.new,old)
    trial=faults(args.new)
    print(json.dumps(dict(checked=dict(COUNTS),placements=toy,cases=result,synthetic=trial,
             largest_difference={k:float(v) for k,v in DIFF.items()},no_audit_or_kit_imports=True),sort_keys=True,indent=2))
if __name__=='__main__':main()
