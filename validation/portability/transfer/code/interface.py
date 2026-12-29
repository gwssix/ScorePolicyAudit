"""Reproducible command-line controls for the fixed NeMo Evaluator release."""
import sys,os,json,subprocess,time,tempfile,importlib.metadata
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import ports,project,oracle,transport
from files14 import dump,write,get,export,sha
def trial(cwd,records,stored,names,drop):
    transport.restore(cwd,records)
    for name,payload in stored.items():
        if drop and name.endswith('1/results.jsonl'):continue
        if names and name.endswith('1/eval-qa.json'):
            doc=json.loads(transport.decode(payload))
            doc['benchmark']['name']='second'
            payload=transport.encode(dump(doc))
        write(cwd/name,transport.decode(payload))
    cli=Path(sys.executable).with_name('nel.exe'if os.name=='nt'else 'nel')
    proc=subprocess.run([str(cli),'compare','saved0/eval-qa.json','saved1/eval-qa.json','--no-report',
            '--output','paired.json'],cwd=cwd,capture_output=True,timeout=180)
    write(cwd/'console.log',proc.stdout+b'\n'+proc.stderr)
    assert proc.returncode in (0,1,2) and (cwd/'paired.json').is_file(),proc.stderr[-360:]
    doc=get(cwd/'paired.json')
    r=ports.flip(doc)
    return r,proc.returncode,doc
def main(path,n,seed):
    assert importlib.metadata.version('nemo-evaluator')=='0.3.0.post1'
    path.mkdir()
    expect=oracle.array(n,seed)
    revised=oracle.exchange(expect,'right')
    baseline=oracle.expected(expect)
    current=oracle.expected(revised)
    assert sum(len(set(a)^set(b))for a,b in zip(baseline,current))==2
    rows=[]
    for kind in ('intact','benchmark_mismatch','partial_key','duplicate_key','input_changed_only',
                 'converted_again','summary_changed_only','record_missing'):
        state={'partial_key':'missing_key','duplicate_key':'duplicate_key','input_changed_only':'score_exchange_after_save',
            'converted_again':'score_exchange_after_save','summary_changed_only':'stored_count_change'}.get(kind,'intact')
        pat=('core',state,'right','-')
        before,after=project.before(n,seed,pat)
        with tempfile.TemporaryDirectory()as td:
            p=Path(td)
            transport.restore(p,after if kind=='converted_again'else before)
            ports.store('B4',p,*ports.direct(p))
            packet=project.deliver(after,ports.retain('B4',p),'B4',pat)
        target=path/kind;target.mkdir()
        r,rc,doc=trial(target,after,packet,kind=='benchmark_mismatch',kind=='record_missing')
        reported=r['events']is not None
        msg=doc.get('warnings',[])
        if kind=='benchmark_mismatch':assert any('Benchmark mismatch'in q for q in msg) and reported
        if kind=='record_missing':assert not reported and msg
        else:
            assert reported and r['paired']==n-int(kind=='partial_key')
            if kind not in ('partial_key','converted_again'):assert r['events']==baseline
            if kind=='converted_again':assert r['events']==current and r['events']!=baseline
        rows.append(dict(n=n,seed=seed,condition=kind,exit=rc,verdict=doc.get('verdict',''),
            warnings=len(msg),name_mismatch=int(any('Benchmark mismatch'in q for q in msg)),
            flip_report=int(reported),paired=r.get('paired',''),base_sets=int(r['events']==baseline)if reported else '',
            vs_new_sets=int(r['events']==current)if kind in ('input_changed_only','converted_again')else '',
            raw_changed=int(before!=after),converted_again=int(kind=='converted_again'),
            bench_accuracy_changed=int(kind=='summary_changed_only'),technical_failure=0))
    export(path/'interface.csv',rows)
if __name__=='__main__':main(Path(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]))