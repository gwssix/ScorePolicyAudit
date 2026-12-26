# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Synthetic acceptance checks based on documented public behavior. No source imports."""
import csv, json, sys, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import scorepolicyaudit as pkg
assert sys.flags.isolated and Path(pkg.__file__).is_relative_to(Path(sys.prefix))
assert pkg.__version__=="1.0.0"
base=dict(task="fixture-99",cohort="toy",unit="unit",positive_definition="one",window="T0",
          split="test",model="a",checkpoint="fixed",fold="0",seed="1",scale="probability",transform="identity",precision="decimal")
ids=["0003","0041","0000","0076","1009","0091"]
first=["0.5","0.4","0.3","0.6","0.5","0.3"]
second=["0.3","0.7","0.4","0.5","0.4","0.5"]
truth=[1,1,0,0,0,1]
with TemporaryDirectory(dir=Path.cwd(),prefix="qa mixed ") as temp:
    parent=Path(temp);dest=parent/"saved";dest.mkdir()
    def folder(name,values,y=truth,keys=ids,*,permutation=False,group=False,**kwargs):
        inp=parent/name;inp.mkdir()
        with (inp/"scores.csv").open("x",encoding="utf8",newline="") as f:
            write=csv.writer(f).writerow
            write(["observation_id","score"]+["group_id"]*group)
            for j in ([4,1,5,0,3,2] if permutation else range(6)):
                write([keys[j],values[j]]+(["T"+str(j%2)]if group else []))
        if y is not None:
            with (inp/"labels.csv").open("x",encoding="utf8",newline="") as f:
                write=csv.writer(f).writerow
                write(["observation_id","y_true"])
                for j in reversed(range(6)):write([keys[j],y[j]])
        pkg.register(inp,{**base,**kwargs},labeled=y is not None)
        return inp
    def make(where,rule=None,rate="0.5",cutoff="0.50",y=True):
        pol=pkg.freeze(cutoff=cutoff,reason="scratch alpha private")
        rows=pkg.apply(pkg.load_scores(where),pol,withholding=(rule,rate) if rule else None)
        lab=pkg.load_labels(where)if y else None
        return pkg.evaluate(rows,lab,out=dest)
    a0=folder("fixture-a",first)
    b0=folder("fixture-b",second,model="b",permutation=True)
    a,b=make(a0),make(b0)
    change=("model","scores")
    def audit(a,b,opts=change,**kw):
        return pkg.audit_report(a,b,allow_changes=opts,**kw)
    proof={}
    def check(key,cond):
        if not cond:raise AssertionError(key)
        proof[key]=True
    good=audit(a.path,b.path, replay_inputs=(a0,b0))
    check("eligible-with-inputs",good["status"]=="ok" and good["replay"]["status"]=="passed")
    check("reported-without-inputs",audit(a,b)["replay"]["status"]=="not_checked")
    check("failed-replay-flagged",audit(a.path,b.path,replay_inputs=(b0,a0))["status"]=="review")
    check("classifiers-have-no-allocation-law",good["contrast"]["status"]=="not_applicable")
    error0=[int(float(s)>=.5)!=l for s,l in zip(first,truth)]
    error1=[int(float(s)>=.5)!=l for s,l in zip(second,truth)]
    for tag,label in [("fn",1),("fp",0),("total",None)]:
        mask=[j for j in range(6) if label is None or label==truth[j]]
        intro=sum(error1[j] and not error0[j] for j in mask)
        fixed=sum(error0[j] and not error1[j] for j in mask)
        flow=good["movement"]["threshold_errors"][tag]
        check(tag+"-gross-net",flow==dict(introduced=intro,resolved=fixed,net=intro-fixed,gross=intro+fixed,offset_pairs=min(intro,fixed)))
    check("report-no-direct-identifiers",not any(s in json.dumps(good)+pkg.format_report(good) for s in ("fixture-","scratch alpha private","qa mixed","1009","0076")))
    flipped=audit(b,a)
    check("direction",flipped["movement"]["threshold_errors"]["total"]["net"]==-good["movement"]["threshold_errors"]["total"]["net"])
    for label,flags in [("unannounced",()),("model-only",("model",)),("scores-only",("scores",)),("mixed",(*change,"rule"))]:
        check(label,audit(a,b,flags)["status"]=="blocked")
    for label,kw in [("change-target",{"positive_definition":"other"}),("unit",{"unit":"part"}),("window",{"window":"later"}),
             ("scale",{"scale":"real"}),("transform",{"transform":"new"}),("split",{"split":"external"}),("cohort",{"cohort":"other"}),
             ("group",{"group":True}),("id-set",{"keys":ids[:-1]+["9130"]}),("truth",{"y":[1,1,1,0,0,1]})]:
        folder1=folder("bad-"+label,second,model="b",**kw)
        r=audit(a,make(folder1))
        check(label,r["status"]=="blocked" and not r["eligibility"]["eligible"] and r["movement"] is None)
    c=make(folder("unlabeled-a",first,y=None),y=False)
    e=make(folder("unlabeled-b",second,y=None,model="b"),y=False)
    check("both-unlabeled",audit(c,e)["status"]=="ok" and audit(c,e)["movement"]["threshold_errors"] is None)
    check("one-unlabeled",audit(a,e)["status"]=="blocked")
    aa=make(folder("reordered",first,permutation=True))
    check("reordered-equal",audit(a,aa,())["movement"]["decision_changes"]==0)
    check("byte-check",pkg.replay(a.path,inputs=parent/"reordered",out=dest)["status"]=="FAIL")
    left,right=make(a0,"Random"),make(a0,"Closest")
    change_rule=audit(left,right,("rule",))
    check("rule-only",change_rule["contrast"]["status"]=="ok" and change_rule["movement"]["decision_changes"]==0)
    check("quota-shortage",audit(make(a0,"Highest-below","1"),make(a0,"Random","1"),("rule",))["status"]=="blocked")
    check("cli-demo",subprocess.run([sys.executable,"-I","-B","-m","scorepolicyaudit","demo"],capture_output=True).returncode==0)
    for x,flags,expected in [("check",[],2),("check",["--allow",*change],0),("report",["--json","--allow",*change,"--inputs",a0,b0],0),
                              ("report",["--json","--allow",*change,"--inputs",b0,a0],3)]:
        response=subprocess.run([sys.executable,"-I","-B","-m","scorepolicyaudit",x,a.path,b.path,*flags],capture_output=True)
        check(x+"-"+str(expected), response.returncode==expected and bool(json.loads(response.stdout)))
    print(json.dumps(dict(test_count=len(proof),tests=proof,wheel_only=True,synthetic=True),sort_keys=True))

