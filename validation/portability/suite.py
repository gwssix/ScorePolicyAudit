"""Rebuild verification inputs from public sources. Only status and digests go to the console."""
from pathlib import Path
import csv,sys,subprocess,io,os,hashlib,json,shutil,tempfile,math,argparse,traceback,gzip,platform
BASE=Path(__file__).resolve().parent
REPO=BASE.parents[1]
sys.path.insert(0,str(BASE))
from verification import EXPECTED,CONFIG
from public_inputs import REQUESTS
if not __debug__:raise RuntimeError("Assertions required")
def sha(p):
    with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(p.read_bytes())
def emit(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb')as f:f.write(v if isinstance(v,bytes)else (json.dumps(v,sort_keys=True,ensure_ascii=True,indent=2)+'\n').encode())
def csv_data(name):
    fields,rows=REQUESTS[name]
    out=io.StringIO()
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(fields);writer.writerows(rows)
    return out.getvalue().encode()
def receipt(name,**v):
    print('CHECK930 '+json.dumps(dict(check=name,system=platform.system(),python=platform.python_version(),**v),
                               separators=(',',':'),allow_nan=False,sort_keys=True),flush=True)
def inventory(where):
    return {p.relative_to(where).as_posix():sha(p)for p in sorted(where.rglob('*'))if p.is_file()}
def sub(script,*args,py=None,cwd=None,isolated=True,timeout=900):
    flags=['-I']if isolated else ['-E','-s']
    interp=Path(py or sys.executable)
    process=subprocess.run([interp,*flags,'-B','-X','utf8',script,*map(str,args)],cwd=cwd or script.parent,
        env=dict(os.environ,PATH=str(interp.parent)+os.pathsep+os.environ['PATH']),
        capture_output=True,timeout=timeout)
    if process.returncode:
        # Never print a traced statement, a row, a key or the text of a parser exception.
        import re
        lines=process.stderr.decode('utf8','replace')
        trace=re.findall(r'File "[^"]*?([a-zA-Z_]+\.py)", line (\d+)',lines)
        errs=re.findall(r'(?m)^([A-Za-z]+(?:Error|Exception))\b',lines)
        receipt(script.name,status='failed',code=process.returncode,frames=trace[-6:],errors=errs[-3:])
        raise RuntimeError('child failed')
    return process.stdout.decode('utf8','replace')
def stage(root):
    root.mkdir(parents=True)
    assert shutil.disk_usage(root).free>=10*2**30
    for p in BASE.rglob('*.py'):
        emit(root/p.relative_to(BASE),p.read_bytes())
    for rel,cfg in CONFIG.items():emit(root/rel,cfg)
    for rel,key in [('external/output/tables/sources.csv','sources'),('external/output/tables/models.csv','models'),
                    ('history/tables/expected.csv','expected'),('compare/tables/r3_design.csv','r3_design')]:
        emit(root/rel,csv_data(key))
    for k,v in CONFIG['external/output/checks/selection_lock.json']['files'].items():assert sha(root/'external/output'/k)==v
    emit(root/'bridge/faults.py',(REPO/'reproduction/extensions/faults.py').read_bytes())
    for k,v in EXPECTED['origin'].items():assert sha(root/'bridge'/k)==v
    for k,v in CONFIG['requests/checks/source_pins.json'].items():assert sha(root/'compare/code'/k)==v
    receipt('setup',status='passed',sources=len(REQUESTS['sources'][1]),models=len(REQUESTS['models'][1]))
def analytic(d,wheel,original):
    # Keep the two original wheel imports in separate interpreters.
    sys.stdout.write(sub(BASE/'bounds_worker.py',d,wheel,original))
def compute_bounds(d,wheel,original):
    m=d/'bounds/code';sys.path.insert(0,str(m))
    from synthetic import run_oracle
    checks=d/'math/checks';tab=d/'math/tables';checks.mkdir(parents=True);tab.mkdir()
    run_oracle(checks)
    from exhaustive import compare
    from edge import run_edge
    compare(checks,checks);run_edge(checks)
    from paired import run_pooled
    from partition import run_sites
    loc,y,mask,observations,summaries,_,_=run_pooled(original,wheel,tab,checks)
    run_sites(loc,y,mask,observations,summaries,tab,checks)
    from tolerance import run_rates
    run_rates(tab,checks)
    q=json.loads(sub(m/'independent.py','--deposit',original,'--data',d/'math').strip().splitlines()[-1])
    emit(checks/'independent.json',q)
    actual=inventory(d/'math')
    for k,v in EXPECTED['math'].items():
        if k=='checks/independent.json':
            assert not q['mismatches'] and not q['release_or_study_imported']
        else:assert actual[k]==v,k
    assert set(actual)==set(EXPECTED['math'])
    receipt('EXP12',status='passed',matched=len(actual)-1,independent=q['mismatches'],historical_file=False)
def history(d,wheel):
    code=d/'history/code';reports=0
    for part in ('development','validation'):
        wd=d/('h_'+part);wd.mkdir()
        a,z,m,b=wd/'prepared',wd/'delivery',wd/'reader',wd/'scored';a.mkdir()
        sub(code/'prepare.py',a,part)
        sub(code/'delivery.py',wheel,a,z,part,z/'layout.csv')
        sub(code/'dispatch.py',wheel,z,m,1)
        sub(code/'grading.py',z,m,b,part)
        sources=[a/'basis.csv',z/'layout.csv',*sorted(b.glob('*.csv'))]
        pins={'tables/'+part+'_'+p.name:sha(p)for p in sources}
        pins['checks/'+part+'.json']=sha(b/'validation.json')
        sub(code/'independent.py','--phase',part,'--source',z,'--answers',m/'responses.jsonl',
            '--results',b,'--out',wd/'audit.json')
        q=load(wd/'audit.json')
        assert q['mismatches']==0 and q['api_not_imported']
        assert pins==EXPECTED['handover'][part]
        reports+=len(pins)
    receipt('EXP14',status='passed',files=reports,legacy_replay=False)
def sources(d,cache=None):
    raw=d/'external/local'
    out=d/'external/output'
    sys.path.insert(0,str(out/'code'))
    import recover
    if cache:
        assert not os.environ.get('GITHUB_ACTIONS')
        shutil.copytree(cache/'files',raw/'files')
        shutil.copytree(cache/'metadata/tab',raw/'metadata/tab')
    task=REQUESTS['sources'];model=REQUESTS['models']
    desc=[dict(zip(task[0],r))for r in task[1]]
    choices=[dict(zip(model[0],r))for r in model[1]]
    reader=recover.make_reader(raw,not cache)
    passed=[]
    for t in desc:
        did=t['did']
        try:
            data=recover.recover_one(t,[x for x in choices if x['did']==did],reader)
            assert hashlib.sha256(data).hexdigest()==t['panel_sha256']
            emit(raw/'panels'/(did+'.csv'),data);passed.append(did)
        except Exception as e:
            tb=traceback.extract_tb(e.__traceback__)
            receipt('upstream',status='unavailable',public_source=did,error=type(e).__name__,
                    http=getattr(e,'code',None),line=tb[-1].lineno,origin=t['source'])
    receipt('panels',status='passed'if len(passed)==30 else 'partial',verified=len(passed),total=len(desc))
    return passed
def panel_math(d,wheel):
    data=d/'external/local/panels';out=d/'external/output/code';sys.path.insert(0,str(out))
    import product,identify,estimates
    result=d/'estimate'
    a=product.run(data,wheel,result,1)
    b=identify.identify(result)
    c=estimates.estimate(result)
    q=inventory(result)
    wrong=sorted(k for k,v in EXPECTED['generalization'].items()if q.get(k)!=v)
    sub(out/'independent.py',data,result,d/'external_audit.json',isolated=False)
    if wrong:receipt('EXP13-diff',status='failed',tables=wrong)
    assert q==EXPECTED['generalization']
    receipt('EXP13',status='passed',files=len(q),cells=a['decision_cells'],directions=a['directional_comparisons'],
           tolerance=b['tolerance_cells'],resamples=c['replicates'])
def round_scores(d,wheel,original,tasks):
    subset=tasks+(['ABIDE']if original.is_file()else [])
    if not subset:raise ValueError('inputs unavailable')
    extra=[]if len(subset)==31 else ['--scope','custom','--tasks',*subset]
    target=d/'rounded'
    sub(d/'rounding/code/reproduce16.py','--exp13',d/'external','--deposit',original,'--wheel',wheel,
        '--out',target,'--workers',1,'--reverse',*extra,timeout=900)
    actual=inventory(target/'tables')
    if not extra:
        if actual!=EXPECTED['rounding']:
            receipt('EXP16-diff',status='failed',tables=[k for k,v in EXPECTED['rounding'].items()if actual.get(k)!=v])
        assert actual==EXPECTED['rounding']
    receipt('EXP16',status='passed'if not extra else 'partial',tables=len(actual),groups=len(subset),full=not bool(extra))
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--inputs',type=Path)
    parser.add_argument('--scope',choices=['all','prepare','history','external','math'],default='all')
    args=parser.parse_args()
    if os.getenv('GITHUB_ACTIONS'):assert not (args.cache or args.inputs)
    assert sys.version_info[:3]==(3,11,9)
    dest=args.root.resolve()
    wheel=REPO/'archives/scorepolicyaudit-1.0.0-py3-none-any.whl'
    assert sha(wheel)==EXPECTED['software']
    stage(dest)
    if args.scope=='prepare':return
    issues=[]
    def check(name,fn,*values):
        try:return fn(*values)
        except Exception as e:
            issues.append(name)
            tb=traceback.extract_tb(e.__traceback__)
            receipt(name,status='failed',issue=type(e).__name__,frames=[(Path(v.filename).name,v.lineno)for v in tb[-6:]])
    if args.scope in ('all','history'):check('EXP14',history,dest,wheel)
    dep=dest/'raw/Zenodo_Deposit.zip'
    if args.scope in ('all','math','external'):
        sys.path.insert(0,str(REPO/'reproduction'))
        import verify_release
        manifest=REPO/'reproduction/public_inputs.csv'
        assert sha(manifest)==verify_release.EXPECTED['study']['public_inputs.csv']
        emit(dest/verify_release.STUDY/'public_inputs.csv',manifest.read_bytes())
        check('source-files',verify_release.public_files,dest,args.inputs)
        if dep.exists():
            assert sha(dep)==CONFIG['rounding/code/settings16.json']['deposit']
            if args.scope!='external':check('EXP12',analytic,dest,wheel,dep)
        else:issues.append('archive missing')
    if args.scope in ('all','external'):
        groups=check('input-recovery',sources,dest,args.cache)or []
        if len(groups)==30:check('EXP13',panel_math,dest,wheel)
        else:issues.append('external input missing')
        check('EXP16',round_scores,dest,wheel,dep,groups)
    if issues:
        receipt('suite',status='incomplete',stopped=issues)
        raise SystemExit(1)
    receipt('suite',status='passed',scope=args.scope)
if __name__=='__main__':main()