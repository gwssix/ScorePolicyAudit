"""STEP 6. Counterexamples, rejection tests, exact boundary and partition checks."""
from fractions import Fraction as Q
from itertools import product
from exhaustive import load_oracle
from synthetic import save, write
from bounds import bounds, states, classify, validate_unit, match_units

RATES=('0.01','0','0.005','0.02','0.05','0.1')
def run_edge(k):
    oracle=load_oracle(k)
    tests=[]
    def reject(case,op,*args):
        try: op(*args)
        except ValueError as e:
            tests.append(dict(case=case,outcome='rejected',reason=str(e)))
        else: raise AssertionError(case)
    for name,v in [('negative_n',(-1,0,0)),('negative_a',(2,-1,1)),('negative_b',(2,1,-1)),
                   ('a_above_n',(2,3,1)),('b_above_n',(2,1,3)),('float',(2.0,1,1)),
                   ('boolean',(2,1,True)),('missing',(2,1,None))]: reject(name,bounds,*v)
    for name,v in [('descending',(3,2,1,1,'0.5')),('off_support',(3,0,1,2,'0.5')),
                   ('float_rate',(3,0,1,0,.5)),('negative_rate',(3,0,1,0,'-0.01')),
                   ('rate_above_one',(3,0,1,0,'1.00001')),('missing_rate',(3,0,1,0,'')),
                   ('float_obs',(3,0,1,0.0,'0')),('upper_above_n',(3,0,4,1,'1'))]: reject(name,classify,*v)
    z=['01','1'];y=[0,1];s=['X','Y']
    valid=validate_unit(z,y,s)
    match_units(valid,validate_unit(z[::-1],y[::-1],s[::-1]))
    for name,v in [('empty',([],[],[])),('missing_label',(z,y[:1],s)),('null_label',(z,[0,None],s)),
                   ('bad_label',(z,[0,2],s)),('bool_label',(z,[0,True],s)),('missing_site',(z,y,['X',' '])),
                   ('blank_id',(['01',' '],y,s)),('duplicate_id',(['1','1'],y,s))]:
        reject(name,validate_unit,*v)
    for name,v in [('different_ids',(['1','2'],y,s)),('different_labels',(z,[1,0],s)),
                   ('different_sites',(z,y,['X','X'])),('lost_id',(z[:1],y[:1],s[:1]))]:
        reject(name,match_units,valid,validate_unit(*v))
    # Distinct valid joint tables with identical margins. Singleton counts do not imply known identities.
    assert states(2,1,1)==[(0,0,1,1,0),(1,1,0,0,2)]
    assert len(states(3,0,1))==1 and oracle[3,0,1][1,0,0,2,1]==3
    assert states(0,0,0)==[(0,0,0,0,0)] and classify(0,0,0,0,'0')==(None,'NA','NA')
    counted=partition=strict=0
    # Every combination of margins of two disjoint strata, including two empty strata.
    for (x,f),(u,g) in product(oracle.items(),repeat=2):
        together={tuple(a+b for a,b in zip(z1,z2)) for z1 in f for z2 in g}
        split=tuple(v+w for v,w in zip(bounds(*x),bounds(*u)))
        whole=tuple(v+w for v,w in zip(x,u))
        assert tuple(v for col in zip(*together) for v in (min(col),max(col)))==split
        assert {v[0] for v in together}==set(range(split[0],split[1]+1))
        assert {v[4] for v in together}==set(range(split[8],split[9]+1,2))
        assert together<=set(states(*whole))
        strict+=int(len(together)<len(states(*whole)))
        counted+=len(f)*len(g);partition+=1
    assert partition==285**2 and counted==495**2
    tested=zero=0
    for (n,a,b),dist in oracle.items():
        obs={t[0] for t in dist}
        # Check both sides and equality for each attainable count, not just the six design rates.
        rates=set(map(Q,RATES))|{Q(1)}|({Q(k,2*n) for k in range(2*n+1)} if n else set())
        for i in obs:
            for q in sorted(rates):
                actual=classify(n,min(obs),max(obs),i,q)
                if n==0: assert actual==(None,'NA','NA');zero+=1
                else:
                    allowed={x for x in range(n+1) if Q(x,n)<=q}
                    category='meets' if obs<=allowed else ('exceeds' if not obs & allowed else 'unresolved')
                    assert actual==(max(allowed),category,'meets' if i in allowed else 'exceeds')
                tested+=1
    boundary=[]
    for n in (0,1,2,50,99,100,101,199,200,201,290,403,468,871,999,1000):
        for r in RATES:
            expected=max((k for k in range(n+1) if Q(k,n)<=Q(r)),default=None) if n else None
            threshold,status,_=classify(n,0,n,0,r)
            assert expected==threshold
            if n:
                assert classify(n,expected,expected,expected,r)[1:]==('meets','meets')
                if expected<n: assert classify(n,expected+1,n,n,r)[1:]==('exceeds','exceeds')
            boundary.append(dict(n=n,rate=r,allowed=threshold if n else 'NA',result='passed'))
    # 29/100 * 100 rounds just below 29 on common binary64 systems.
    assert classify(100,29,29,29,'0.29')==(29,'meets','meets')
    assert classify(100,0,1,1,'0.01')==(1,'meets','meets')
    assert classify(99,0,1,1,'0.01')==(0,'unresolved','exceeds')
    write(k/'rejected_inputs.csv',tests)
    write(k/'rate_boundaries.csv',boundary)
    obj=dict(rejected_inputs=len(tests),reordered_valid=True,distinct_leading_zeros=True,
             two_partition_margins=partition,ordered_state_sums=counted,narrower= strict,
             synthetic_classifications=tested,empty_rate_cases=zero,boundary_rates=len(boundary),
             expected_disagreements=0,observed_disagreements=0)
    save(k/'edge_summary.json',obj)
    return obj