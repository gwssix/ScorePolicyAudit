"""Programmatic recipient. Only inputs and requested comparisons are provided."""
from pathlib import Path
import sys,os,json,tempfile,collections
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
if not __debug__:raise RuntimeError('Assertions required')
def monitor(origin):
    # Runtime evidence of which file opens occurred. This is not an OS security boundary.
    work=os.path.normcase(os.path.abspath(os.getcwd()))
    base=os.path.normcase(str(HERE))
    sources=os.path.normcase(str(origin))
    interp=os.path.normcase(str(Path(sys.prefix)))
    runtime=os.path.normcase(str(Path(sys.base_prefix)))
    n=collections.Counter()
    local={'files14.py','transport.py','ports.py','r3_receiver.py','r3_envelope.py','r3_reuse.py','r3_extract.py','r3_no_inputs.py'}
    prior={'saved_pandas.py','faults.py','event_source.py'}
    external=set()
    def inside(name,folder):return name==folder or name.startswith(folder+os.sep)
    def spy(event,args):
        if event!='open'or not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
        path=os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
        file=os.path.basename(path)
        if inside(path,work):n['workspace']+=1
        elif inside(path,interp)or inside(path,runtime):n['interpreter']+=1
        elif inside(path,base)and(file in local or file.split('.')[0]+'.py'in local and file.endswith('.pyc')):
            n['recipient_source']+=1
        elif inside(path,sources)and(file in prior or file.split('.')[0]+'.py'in prior and file.endswith('.pyc')):
            n['frozen_source']+=1
        elif file in ('nul','null'):n['os_null']+=1
        else:
            external.add(path)
            if inside(path,os.path.normcase(str(HERE.parent.parent.parent))):
                raise RuntimeError('unexpected study access')
    sys.addaudithook(spy)
    return n,external
def inspect_delivery(arm,files,receipt):
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)
        if receipt is not None:
            side=evidence_mismatch(files,receipt['pins'])
            if side is not None:return ports.response('blocked','prior','prior_file_mismatch',detail=side)
        restore(p,files)
        ins,allow=direct(p)
        if receipt is not None and any(m['unit']!=receipt['unit']for _,m,_ in ins):
            return ports.response('blocked','prior','unexpected_unit',detail='both')
        if arm=='B2':
            from r3_no_inputs import from_pair
            return from_pair(p,ins,allow)
        if any(s[0].is_dir()for s in ins):return ports.receive('B6',p)
        # No original is present: do not call replay or invent a replay.
        pair=[next((p/f'saved{i}').glob('*/record.json')).parent for i in (0,1)]
        rpt=ports.spa.audit_report(*pair,allow_changes=allow)
        gate=rpt['eligibility']
        if not gate['eligible']:
            first=gate['issues'][0]
            return ports.response('blocked','record_check',first['code'],detail=first.get('side')or','.join(first.get('fields',[])))
        assert rpt['replay']['status']=='not_checked'
        comp=ports.spa.compare(*pair,allow_changes=allow)
        sets=[sorted(comp[v])for v in EVENTS]
        u=rpt['movement']['threshold_errors']['total']
        totals=[int(sum(rpt[k]['metrics'][key]['value']for key in ('fn','fp')))for k in ('left','right')]+[u['introduced'],u['resolved']]
        return ports.response('accepted','inputs','missing_inputs',sets,'not_checked',['missing','missing'],totals=totals)
def main(arm,kind,origin):
    global ports,restore,direct,evidence_mismatch,EVENTS
    counts,outside=monitor(origin)
    import ports
    from transport import restore,direct,pack,unpack
    from files14 import EVENTS
    from r3_envelope import evidence_mismatch
    ports.activate(arm,origin)
    req=unpack(Path('request.bin'))
    if kind=='history':
        replies={}
        for ticket,doc in req.items():
            assert set(doc)in ({'payload'},{'payload','evidence'})
            replies[ticket]=inspect_delivery(arm,doc['payload'],doc.get('evidence'))
    else:
        assert kind=='reuse'
        import r3_reuse
        replies=r3_reuse.answer(req,arm)
    pack(Path('reply.bin'),replies)
    assert not outside,('unexpected opens',len(outside),sorted({Path(x).suffix for x in outside})[:6])
    print(json.dumps(dict(pid=os.getpid(),opened=dict(counts),other_paths=len(outside),kind=kind,arm=arm)),flush=True)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],Path(sys.argv[3]).resolve())
