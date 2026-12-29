"""Adapter for the previously untested B2 both-sources-absent return state.
The existing pair specification and total-identity guards are preserved.
"""
from files14 import get
import ports
def from_pair(folder,ins,allow):
    if any(d.is_dir()for d,_,_ in ins):
        return ports.saved(folder,ins,allow,diagnostic=False)
    path=folder/'pair.json'
    doc=get(path)
    if doc['allow']!=list(allow) or doc['spec']!=[[m,c]for _,m,c in ins]:
        return ports.response('blocked','receipt_check','specification')
    n,left,right,new,resolved=doc['total']
    if left-right!=resolved-new:
        return ports.response('blocked','receipt_check','total_identity')
    total,state,sides=ports.saved_pandas.receive(ports.faults,ins,allow,path)
    assert state=='not_checked'and sides==['missing','missing']and total==doc['total']
    return ports.response('accepted','inputs','missing_inputs',ports.evidence(doc['decisions']),
                          state,sides,paired=n,totals=total[1:])
