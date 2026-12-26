# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import argparse,csv,hashlib,io,json,shutil,sys
from pathlib import Path
from decimal import Decimal as D,ROUND_HALF_UP
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'analysis'),str(HERE)]
import artwork
def read(p):return p.read_text(encoding='utf-8-sig')
def save(p,s):p.write_text(s,encoding='utf-8',newline='\n')
def get(p):return json.loads(read(p))
def dump(p,obj):save(p,json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n')
def series(p):return list(csv.DictReader(io.StringIO(read(p))))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fmt(v,places=2):
    return format(D(str(v)).quantize(D(1).scaleb(-places),rounding=ROUND_HALF_UP),'f')
def sign(x):return '$'+format(int(x),'+d')+'$' if int(x) else '0'
def table(name,entries):
    rows='\n'.join(' & '.join(map(str,row))+r' \\' for row in entries)
    return r'\newcommand{\spaRows'+name+'}{%\n'+rows+'\n}\n'
def make(base,new,summary,study,out):
    fixed=get(HERE/'expected.json')
    for target,name in ((new,'aggregate_tables'),(summary,'summary')):
        for key,val in fixed[name].items():
            if sha(target/key)!=val:raise ValueError('check '+key+' before rendering')
    if sha(HERE/'measurements/windows_times.csv')!=fixed['timing_source']:raise ValueError('measurements')
    out.mkdir(parents=True,exist_ok=False)
    source=get(base/'numbers.json')
    fig=get(base/'plots.json')
    stats=get(summary/'summary.json')
    fig['statistics']=stats
    fig['sites']=series(new/'exp01/sites.csv')[1:]
    fig['model_pairs']=series(new/'exp02/pairs.csv')
    fig['threshold_grid']=series(new/'exp03/thresholds.csv')
    for name in ('precision','turns','detection','time_summary','quota'):
        fig[name]=series(summary/(name+'.csv'))
    memories=series(study/'benchmarks/measured/cells.csv')
    fig['memory']=[{j:r[j] for j in ('n','grid','method','mib')} for r in memories]
    a=stats['sites'];b=stats['all'];p=stats['small_example']
    rate=stats['rates']
    codes=dict(Fewer=a['fewer'],More=a['more'],Unchanged=a['unchanged'],Affected=a['new'],Mixed=a['new_in_fewer'],
        MinSite=a['size'][0],MaxSite=a['size'][1],Pairs=b['n'],Near=b['small'],Turns=b['both'],Swept=b['swept'],
        RangeMin=b['gross'][0],RangeMax=b['gross'][1],TieMoving=b['tie_nonzero'],NearCells=b['small_sweep'],
        NearHigh=b['near_gross'][1],BaseTurns=stats['component']['both'],BlendTurns=stats['fusion']['both'],
        Gross=p['gross'],Net=abs(int(p['net'])),New=p['new'],Resolved=p['resolved'],Shared=p['common'],Old=p['before'],
        After=p['after'],PairRate=fmt(100*D(p['gross_rate'])),TP=rate['fn_new_den'],TN=rate['fp_new_den'])
    for name,field in {'FixedPct':'fn_resolved','NewPct':'fn_new','NewFP':'fp_new','GoneFP':'fp_resolved','GrossPct':'gross','NetPct':'net'}.items():
        codes[name]=fmt(D(rate[field+'_rate'])*100)
    precision=fig['precision']
    r,f,c=precision[0],precision[1],precision[4]
    codes.update(OrigSize=r['eligible'],OrigTie=r['split'],OrigDiff=r['diff'],OrigMatched=r['matched'],OrigGap=fmt(r['max_pp'],3),
                 FourTie=f['split'],FourMoved=f['fixed_weight_changes'],FourErr=f['fixed_residual_changes'],
                 CoarseValid=c['eligible'],CoarseTie=c['split'],CoarseDiff=c['diff'],CoarsePairs=c['matched'],
                 CoarseGap=fmt(c['max_pp']),CoarseSwitch=c['switch_total'],FineSwitch=f['switch_total'],
                 Laws=stats['precision_cases']['eligible_laws'],Planned=stats['precision_cases']['laws'],
                 Alloc=stats['precision_cases']['allocations'],Bridge=stats['bridge']['n'])
    # Counts for the examples in Sections 3 and S4. Preserve link to the exact cell.
    detail=series(new/'exp04/allocations.csv')
    gnn=[r for r in detail if r['stream']=='GNN' and r['rule']=='Closest' and r['pct']=='20' and r['digits'] in ('raw','4')]
    if [r['digits'] for r in gnn]!=['raw','4']:raise ValueError('worked precision case')
    first,last=gnn
    if (first['switched'],last['switched'],first['m'],last['m'],last['d'])!=('0','0','1','2','1'):
        raise ValueError('worked precision case boundary')
    codes.update(GnnSlots=last['k'],GnnLocked=last['strict'],GnnRaw=fmt(first['fp_mean'],0),
        GnnRound=fmt(last['fp_mean'],1),GnnHigh=last['fp_maximum'],GnnLow=last['fp_minimum'],
        ShortN=stats['unavailable'][0]['candidates'],ShortSmall=stats['unavailable'][0]['k'],ShortLarge=stats['unavailable'][1]['k'])
    peak=[r for r in series(new/'exp04/contrasts.csv') if r['stream']==c['peak_stream'] and r['digits']=='1' and r['pct']==c['peak_pct']
       and r['error']==c['peak_error'] and r['left']==c['peak_left'] and r['right']==c['peak_right']]
    if len(peak)!=2 or [r['coupling'] for r in peak]!=['shared_rank','independent']:raise ValueError('ordering contrast')
    codes.update(PeakShared=fmt(100*D(peak[0]['lt'])),PeakInd=fmt(100*D(peak[1]['lt'])))
    codes.update(RfFNRise=p['fn_net'],RfFPDrop=-int(p['fp_net']))
    fault=stats['methods']['audit']
    codes.update(Hazards=fault['faults'],Controls=fault['normal'],Blind=fault['ignored'],Failed=fault['failed_replays'],
                 Stops=fault['faults']-fault['failed_replays'],Missed=stats['methods']['inner']['summary_incidental'])
    time_lookup={(r['n'],r['method']):r['median_ms'] for r in fig['time_summary'] if r['group']=='valid'}
    for key,name in [('Inner','inner'),('Check','checked'),('Audit','audit')]:
        codes[key+'Ms']=fmt(time_lookup['all',name])
    codes={k:(format(v,',d').replace(',','{,}') if type(v) is int and v>=1000 else str(v)) for k,v in codes.items()}
    original=read(base/'numbers.tex')
    save(out/'numbers.tex',original+'\n'+''.join(r'\newcommand{\rv'+k+'}{'+v+'}\n' for k,v in sorted(codes.items())))
    shutil.copytree(base/'tables',out/'tables')
    rows=[]
    for x in fig['sites']:
        rows.append([x['group'],x['n'],x['p'],x['fn_new'],x['fn_resolved'],sign(x['fn_net']),
            x['fp_new'],x['fp_resolved'],sign(x['fp_net']),x['gross'],fmt(D(x['gross_rate'])*100,1)])
    entries=table('Sites',rows)
    rows=[]
    for x,t in zip(fig['model_pairs'],fig['turns'],strict=True):
        if (x['left'],x['right'])!=(t['left'],t['right']):raise ValueError('pair table')
        rows.append([x['left'],x['right'],x['new'],x['resolved'],x['common'],sign(x['net']),x['gross'],
                     fmt(D(x['gross_rate'])*100,1),sign(t['lo']),sign(t['hi'])])
    entries+=table('PairGrid',rows)
    rows=[]
    for x in precision:
        name={'OOF':'ABIDE-I','TWO':'Class1','WFNS':'WFNS'}[x['group']]
        rows.append([name,x['digits'],x['switch_total'],x['split']+'/'+x['eligible'],x['diff']+'/'+x['matched'],fmt(x['max_pp'],3)])
    entries+=table('Storage',rows)
    rows=[]
    for n in ['32','128','512','all']:
        rows.append([n.capitalize()]+[fmt(time_lookup[n,m]) for m in ['inner','checked','audit']])
    entries+=table('TrialTime',rows)
    labels={'missing_key':'Missing key','duplicate_key':'Duplicate key','label':'Label changed','split':'Split changed',
        'scale':'Scale changed','model':'Undeclared model','cutoff':'Undeclared cutoff','changed_bytes':'Score file edited',
        'reordered_after':'Rows moved after save','clean':'Permitted scores','reordered_before':'Reordered then saved',
        'allowed_model':'Declared model','allowed_cutoff':'Declared cutoff','shared_false_unit':'False unit on both sides'}
    rows=[]
    for scenario,display in labels.items():
        matches=[q for q in fig['detection'] if q['scenario']==scenario]
        if len(matches)!=3:raise ValueError('scenario')
        rows.append([display]+[q['alerts'] for q in matches]+[matches[-1]['replay_passed'],matches[-1]['replay_failed']])
    entries+=table('Detection',rows)
    save(out/'tables/additions.tex',entries)
    source.update(revision='v21-r1',additional_values=codes,extensions=fixed,
      figures={'01':'workflow and demo','02':'pairs, rates and offsets','03':'sites, model_pairs','04':'ordinal and quota',
               '05':'detection and time_summary','S1':'threshold_grid','S2':'precision and quota','S3':'times and memory'})
    dump(out/'numbers.json',source)
    dump(out/'plots.json',fig)
    artwork.draw(out/'figures',fig,source['values'])
    print(len(codes),'new macros and',len(list((out/'figures').glob('*.pdf'))),'vector figures')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for key,default in dict(base='../derived',new='../expanded',summary='../summary',study='.',out='../revised').items():
        parser.add_argument('--'+key,default=Path(default),type=Path)
    make(**vars(parser.parse_args()))
