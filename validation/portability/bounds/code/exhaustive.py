"""Verify all integer states against the sealed enumeration; no real data."""
import csv, math
from collections import defaultdict
from synthetic import save, write

def load_oracle(folder):
    with (folder/'oracle.csv').open(encoding='utf-8',newline='') as stream:
        lines = list(csv.DictReader(stream))
    data = defaultdict(dict)
    for row in lines:
        cells = tuple(int(row[c]) for c in ('I','R','C','T','D'))
        margins = tuple(int(row[c]) for c in ('n','a','b'))
        assert cells not in data[margins]
        data[margins][cells] = int(row['multiplicity'])
    return dict(data)

def compare(checked, out):
    reference = load_oracle(checked)
    assert set(reference)=={(n,a,b) for n in range(9) for a in range(n+1) for b in range(n+1)}
    # The reference file must already be complete before loading the analytic code.
    from bounds import bounds, states
    by_n=[]; details=[]
    for n in range(9):
        pairs=joint=point=0
        for a in range(n+1):
            for b in range(n+1):
                truth=reference[n,a,b]
                vals=states(n,a,b)
                assert len(set(vals))==len(vals) and set(vals)==set(truth)
                endpoints=tuple(x for col in zip(*truth) for x in (min(col),max(col)))
                assert endpoints==bounds(n,a,b)
                assert sorted({v[4] for v in truth})==list(range(endpoints[8],endpoints[9]+1,2))
                assert {v[0] for v in truth}==set(range(endpoints[0],endpoints[1]+1))
                assert len(truth)==1+min(a,b,n-a,n-b)
                for (i,r,c,t,d),freq in truth.items():
                    assert (i+r+c+t,c+r,c+i,i+r,i-r)==(n,a,b,d,b-a)
                    assert (r,i,c,t,d) in reference[n,b,a]
                    assert d-endpoints[8]==2*min(i,r)
                    assert freq == math.factorial(n)//math.prod(math.factorial(v) for v in (i,r,c,t))
                pairs+=sum(truth.values());joint+=len(vals);point+=int(len(vals)==1)
                details.append(dict(n=n,a=a,b=b,ordered_vectors=sum(truth.values()),joint_states=len(vals),
                                    **dict(zip('I_lo I_hi R_lo R_hi C_lo C_hi T_lo T_hi D_lo D_hi'.split(),endpoints))))
        assert pairs==4**n and joint==math.comb(n+3,3)
        by_n.append(dict(n=n,ordered_vectors=pairs,margins=(n+1)**2,states=joint,point_identified=point,
                         non_unique=(n+1)**2-point,integer_mismatches=0))
    write(out/'synthetic_by_n.csv',by_n)
    write(out/'synthetic_ranges.csv',details)
    summary={key:sum(r[key] for r in by_n) for key in by_n[0] if key!='n'}
    summary.update(state_coordinates=5,endpoint_checks=len(details)*10,method='explicit enumeration of both binary vectors, one common-label stratum')
    assert (summary['ordered_vectors'],summary['margins'],summary['states'])==(87381,285,495)
    save(out/'synthetic_summary.json',summary)
    return summary