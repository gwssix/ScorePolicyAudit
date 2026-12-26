# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Rebuild all article numbers, table bodies and plot inputs from checked results.
Run with Python 3.11+ in normal mode. See README.md for the input contract.
"""
import argparse, ast, csv, hashlib, io, json, re, statistics, struct, zipfile, zlib
from decimal import Decimal as D, getcontext
from fractions import Fraction as Q
from pathlib import Path

def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def js(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))

def records(p):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def fmt(x,n=3):
    return format(D(str(x)),f".{n}f")

def only(seq):
    x,=seq
    return x

def latex_num(x):
    return format(x,",").replace(",","{,}") if type(x)==int else str(x)

def equal(x,y,tol="1e-12"):
    if abs(D(str(x))-D(str(y)))>D(tol):
        raise ValueError((x,y))

def make(study,results,raw,out):
    if not __debug__:
        raise RuntimeError("Checks require normal mode")
    getcontext().prec=65
    e=Path(__file__).parent/"evidence"
    b=study/"benchmarks/measured"
    wheel=only((study/"kit/wheel").glob("*.whl"))
    assert sha(wheel)=="d8f31e03e1c2cdd5c9187eff91739358791e922f65abc705ab343a5044feea5d"
    for item in records(study/"public_inputs.csv"):
        src=raw/item["file"]
        assert src.parent.resolve()==raw.resolve() and src.stat().st_size==int(item["bytes"])
        assert sha(src)==item["sha256"]
    checks={}
    for folder,head in [(results,"tables"),(b,"benchmarks/measured"),(e,"evidence")]:
        for p in sorted(folder.iterdir()):
            if p.suffix in {".csv",".json"}:
                checks[head+"/"+p.name]=sha(p)
    for p in (study/"kit/expected").glob("*"):
        assert p.is_file() and sha(p)==sha(results/p.name),p.name
    sy=js(study/"benchmarks/synthetic.json")
    checks["benchmarks/synthetic.json"]=sha(study/"benchmarks/synthetic.json")
    checks["kit/wheel/"+wheel.name]=sha(wheel)
    checks["public_inputs.csv"]=sha(study/"public_inputs.csv")
    macros,source,fig,tables={},{},{},{}
    def add(origin,**fields):
        for name,value in fields.items():
            assert name.isalpha() and name not in macros
            macros[name]=latex_num(value)
            source[name]=origin
    def tab(name,rs):
        tables[name]="".join(" & ".join(map(str,row))+r" \\"+"\n" for row in rs)
    with zipfile.ZipFile(wheel) as z:
        def sample(group,file):
            buf=z.read(f"scorepolicyaudit/samples/{group}/{file}.csv")
            return list(csv.DictReader(io.StringIO(buf.decode("utf-8-sig"))))
        def mapping(group,file,field):
            return {x["observation_id"]:x[field] for x in sample(group,file)}
        lab=mapping("alpha","labels","y_true")
        assert lab==mapping("beta","labels","y_true") and sorted(lab)==list("ABCD")
        one,two=(mapping(g,"scores","score") for g in ("alpha","beta"))
        demo=[dict(key=i,y=int(lab[i]),a=one[i],b=two[i]) for i in sorted(lab)]
        assert [r["key"] for r in demo if (D(r["a"])>=D(".5"))!=(D(r["b"])>=D(".5"))]==["A","C"]
        assert [sum((D(r[f])>=D(".5"))!=bool(r['y']) for r in demo) for f in ("a","b")]==[2,2]
        fig["demo"]=demo
        tree=ast.parse(z.read("scorepolicyaudit/_contrast_plan.py"))
        limits={n.targets[0].id:n.value.value for n in ast.walk(tree)
                if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                and isinstance(n.value,ast.Constant) and isinstance(n.value.value,int)}
        assert limits["_EXACT_ROWS"]==1_000_000
        add("wheel / _contrast_plan.py",SwitchWork=limits["AUTO_WORK"],DefaultWork=limits["_DIRECT_RESERVATION"],
            DefaultStates=limits["_BASE_STATES"],ExactStates=limits["MAX_STATES"],ExactWork=limits["MAX_WORK"],Frontier=limits["MAX_FRONTIER"])
    version=sy["version"]
    assert version=="1.0.0"
    add("benchmarks/synthetic.json",Version=version,PythonTime=sy["test_host"]["python"],PythonFlow=sy["workflow_tools"]["python"],
        Num=sy["workflow_tools"]["numpy"],Pandas=sy["workflow_tools"]["pandas"])
    audit=js(results/"audits.json")
    assert sorted(a["status"] for a in audit.values())==["blocked"]*2+["ok"]*5
    assert all(a["replay"]["status"]=="passed" for a in audit.values() if a["status"]=="ok")
    assert audit["undeclared"]["eligibility"]["issues"][0]["code"]=="undeclared_or_protected"
    assert audit["shortage"]["status"]=="blocked" and audit["model"]["contrast"]["status"]=="not_applicable"
    model=js(results/"models.json")
    pair=records(results/"figure2.csv")
    for row in pair:
        tag=row["error"].lower()
        obs=audit["model"]["movement"]["threshold_errors"][tag]
        for field in ("introduced","resolved","net","gross"):
            assert obs[field]==int(row["changed" if field=="gross" else field])
        assert int(row["svm"])==int(row["common"])+int(row["resolved"])
        assert int(row["gnn"])==int(row["common"])+int(row["introduced"])
        if tag!="total":
            add("tables/figure2.csv + audits.json",**{tag.upper()+a:int(row[c]) for a,c in
                zip(("A","B","Added","Removed","Shared","Net"),("svm","gnn","introduced","resolved","common","net"))})
    assert model["changed"]==model["introduced"]+model["resolved"]==audit["model"]["movement"]["decision_changes"]
    assert model["net"]==model["introduced"]-model["resolved"]
    assert model["n"]==model["both_correct"]+model["changed"]+model["common"]
    add("tables/models.json + audits.json",N=model["n"],Fixed=model["resolved"],New=model["introduced"],Net=model["net"],
        Changed=model["changed"],Correct=model["both_correct"],Common=model["common"],Cut=model["cutoff"])
    fig["pairs"]=pair
    tab("models",([*list(x.values())[:-1],"$"+format(int(x["net"]),"+d")+"$"] for x in pair))
    panel=js(results/"panels.json")
    lines=records(results/"panels.csv")
    pooled=records(results/"pooled.csv")
    assert panel["build"]=="93dae0d6f7fd6da3e5309eba28cd07d73e6480d57871a9ef750be0a270b70081" and panel["version"]==version
    assert len(lines)==5*panel["panels"]==panel["strict_replays"]==panel["conditions"]
    assert len({(x["model"],x["panel"],x["rule"]) for x in lines})==len(lines)
    assert sum(x["available"]=="True" for x in lines)==panel["available"]
    ranked=[x for x in lines if x["rule"] not in ("None","Random") and x["available"]=="True"]
    assert not any(0<int(x["d"])<int(x["m"]) for x in ranked)
    short=records(results/"shortages.csv")
    assert len(short)==panel["insufficient"] and all(x["rule"]=="Highest-below" and int(x["shortfall"])>0 for x in short)
    assert len(set(panel["site_sum_k"].values()))==1
    add("tables/panels.json + panels.csv + shortages.csv",Panels=panel["panels"],Replayed=len(lines),Feasible=panel["available"],
        Short=len(short),NRank=len(ranked),Sites=sum(x["model"]=="svm" and x["rule"]=="None" and x["panel"]!="0" for x in lines),
        NPos=int(only(x for x in lines if x["model"]=="svm" and x["rule"]=="None" and x["panel"]=="0")["p"]),
        NTwo=panel["matched_two_class_calls"],PooledK=panel["pooled_k"],SameQuota=panel["site_sum_k"]["svm"],
        InsuffSVM=sum(x["model"]=="svm" for x in short),InsuffGNN=sum(x["model"]=="gnn" for x in short),
        PanelDecisions=panel["decision_checks"],PanelWeights=panel["weight_checks"])
    tab("pooled",(list(x.values()) for x in pooled))
    offsets=records(results/"svm_contributions.csv")
    for x in offsets:
        r=audit["svm_"+fmt(D(x["pct"])/100,2)]["movement"]["expected_residual"][x["error"].lower()]
        for key,target in (("decrease","decrease"),("increase","increase"),("net_closest_minus_random","net")):
            equal(x[key],r[target])
        for which in ("increase","decrease"):
            q=Q(x[which+"_fraction"])
            equal(x[which],D(q.numerator)/D(q.denominator),"1e-30")
        equal(D(x["increase"])-D(x["decrease"]),x["net_closest_minus_random"],"1e-30")
    f=only(x for x in offsets if x["pct"]=="1" and x["error"]=="FP")
    w=only(x for x in offsets if x["pct"]=="1" and x["error"]=="FN")
    large=only(x for x in offsets if x["pct"]=="20" and x["error"]=="FN")
    assert f["partial_m"]==pooled[0]["ties_at_cutoff"] and f["k"]==f["partial_d"]
    add("tables/svm_contributions.csv + audits.json",SmallK=int(f["k"]),NSVMties=int(f["partial_m"]),SmallDownRows=int(f["decreased_rows"]),
        SmallUpRows=int(f["increased_rows"]),SmallDrop=fmt(f["decrease"]),SmallRise=fmt(f["increase"]),
        SmallNet=fmt(-D(f["net_closest_minus_random"])),SmallFN=fmt(w["net_closest_minus_random"]),
        RhoCount=int(large["closest_fixed_errors"]),RhoMinus=fmt(large["decrease"],2),RhoPlus=fmt(large["increase"],2),
        RhoNet=fmt(-D(large["net_closest_minus_random"]),2))
    fig["offsets"]=f

    o=js(results/"ordinal.json")
    ov=records(results/"ordinal_both.csv")
    sc=records(results/"figure3.csv")
    assert [x for x in ov if x["coupling"]=="shared_rank"]==sc
    od={(int(x["pct"]),x["coupling"]):x for x in ov}
    assert len(od)==2*len(sc)==20
    ordinal=[]
    for s in sc:
        pct=int(s["pct"])
        c=od[pct,"independent"]
        assert all(c[field]==s[field] for field in ("k","n","mean_fraction","min","max"))
        for x in (s,c):
            equal(sum(D(x[j]) for j in ("lt","eq","gt")),1,"1e-32")
            assert x["left"]=="Closest" and x["right"]=="Highest"
            if not D(x["mean"]): assert not x["reversal"]
            else: assert D(x["reversal"])==D(x["lt" if D(x["mean"])>0 else "gt"])
        ordinal.append((pct,s["k"],"$["+s["min"]+","+s["max"]+"]$","$"+fmt(s["mean"])+"$",
            *[fmt(s[j],5) for j in ("lt","eq","gt")],fmt(s["reversal"],5) if s["reversal"] else "n.d.",
            *[fmt(c[j],5) for j in ("lt","eq","gt")]))
    tab("ordinal",ordinal)
    fig["ordinal"]=ov
    u=od[25,"shared_rank"]
    v=od[25,"independent"]
    for x in (u,v):
        z=audit["ordinal_"+x["coupling"]]
        assert all(z["contrast"]["probability"][j]==x[j] for j in ("lt","eq","gt"))
        assert z["contrast"]["probability"]["reversal"] is None
        assert all(z[h]["metrics"]["remaining_fp"]["value"]==8 for h in ("left","right"))
    # Read two fixed, validated XDR vectors from the pinned source without object deserialization.
    data=zlib.decompress((raw/"aSAH.RData").read_bytes(),31)
    assert hashlib.sha256(data).hexdigest()=="e2640999e478d5d72c65ebbc1d95741d5db544ec27dc02240e71847500ff5d9f"
    y,g=(struct.unpack_from(">113i",data,i) for i in (652,2182))
    grade={i:(g.count(i),sum(a==1 and k==i for a,k in zip(y,g))) for i in range(1,6)}
    assert len(g)==o["n"] and y.count(2)==o["outcomes_positive"]
    assert sum(grade[i][1] for i in (3,4,5))==o["fp"]
    assert grade[2][0]+grade[4][0]==int(u["left_m"]) and grade[4][0]==int(u["right_m"])
    assert grade[3][0]+int(u["left_d"])==grade[5][0]+int(u["right_d"])==int(u["k"])
    closest=o["fp"]-grade[3][1]-Q(int(u["left_d"])*grade[4][1],int(u["left_m"]))
    highest=o["fp"]-grade[5][1]-Q(int(u["right_d"])*grade[4][1],int(u["right_m"]))
    assert closest==highest==8 and D(u["mean"])==0 and int(u["overlap"])==grade[4][0]
    def pc(row,key,n=2):
        return fmt(D(row[key])*100,n)
    add("tables/ordinal.json + ordinal_both.csv + audits.json",OrdinalN=o["n"],OrdinalPos=o["outcomes_positive"],OrdinalFP=o["fp"],
        ZeroK=int(u["k"]),Tie=pc(u,"eq"),BetterH=pc(u,"lt"),BetterC=pc(u,"gt"),TieIndependent=pc(v,"eq"),
        Different=fmt(100*(1-D(u["eq"])),2),GapSame=fmt(100*(D(u["eq"])-D(v["eq"])),2),
        CM=int(u["left_m"]),CD=int(u["left_d"]),HM=int(u["right_m"]),HD=int(u["right_d"]),
        MinSame=int(u["min"]),MaxSame=int(u["max"]),RemainSame=int(highest))
    add("pROC aSAH.RData / WFNS and outcome",FirstC=grade[3][0],FirstH=grade[5][0],FirstCFP=grade[3][1],FirstHFP=grade[5][1],
        FPClosestBoundary=grade[4][1],FPCommonBoundary=grade[4][1])
    sens=js(results/"sensitivity.json")
    cv=records(results/"curves.csv")
    assert len(cv)*2==sens["laws"]==len(records(results/"probabilities.csv"))
    su,ex=sens["public"],sens["external"]
    sv=[x for x in cv if x["model"]=="svm" and x["panel"]=="0"]
    ext=[x for x in cv if x["model"]=="ordinal"]
    assert set(int(x["k"]) for x in sv)==set(range(1,18))|{panel["pooled_k"]}
    assert D(only(x for x in sv if int(x["k"])==panel["pooled_k"])["gap_pp"])==0
    for data0,meta in [([x for x in cv if x["model"]!="ordinal"],su),(ext,ex)]:
        assert len(data0)==meta["cases"] and sum(D(x["gap_pp"])!=0 for x in data0)==meta["different_negative"]
        equal(max(abs(D(x["gap_pp"])) for x in data0),meta["max_pp"])
    fig["curves"]={"svm":[x for x in sv if int(x["k"])<=17],"wfns":ext}
    sn=only(x for x in sv if x["k"]==f["k"])
    extmax=max(ext,key=lambda x:D(x["gap_pp"]))
    add("tables/curves.csv + sensitivity.json",PublicCases=su["cases"],PublicSplit=su["split"],PublicDifferent=su["different_negative"],
        PublicFixed=su["split"]-su["different_law"],PublicMax=fmt(su["max_pp"],2),PublicAt=su["max_abs_at"]["k"],
        SVMS=pc(sn,"lt_shared",3),SVMI=pc(sn,"lt_independent",3),ExtK=int(extmax["k"]),ExtS=pc(extmax,"lt_shared",3),
        ExtI=pc(extmax,"lt_independent",3),ExtCases=ex["cases"],ExtDifferent=ex["different_negative"],ExtMax=fmt(ex["max_pp"],2))
    ab,cd=records(results/"five_rows.csv")
    assert ab["coupling"]=="shared_rank" and cd["coupling"]=="independent" and ab["mean"]==cd["mean"]
    add("tables/five_rows.csv",ToyShared=fmt(ab["lt"],2),ToyIndependent=fmt(cd["lt"],2),HypSharedZero=fmt(ab["eq"],2),
        HypSharedGreater=fmt(ab["gt"],2),HypIndepZero=fmt(cd["eq"],2),HypIndepGreater=fmt(cd["gt"],2),HypMean=fmt(ab["mean"],2))

    acc=js(b/"checks.result.json")
    full=js(e/"exhaustive.json")
    assert acc["failures"]==full["mismatches"]==0 and full["total"]==full["feasible"]+full["unavailable"]
    err=max(max(z.values()) for z in acc["max_vs_exact"].values())
    add("benchmarks/measured/checks.result.json",Samples=acc["counts"]["random"],SmallOK=acc["counts"]["toy"],
        SmallShort=acc["counts"]["insufficient"],MaxDiff=fmt(D(str(err))*10**16,2))
    add("evidence/exhaustive.json",Exhaustive=full["total"],FourOK=full["feasible"],FourShort=full["unavailable"])
    tr=[r for r in records(b/"trial_results.csv") if r["design"] in {"extension","required"}]
    cells={(int(x["n"]),x["grid"],x["method"]):x for x in records(b/"cells.csv")}
    ns=sorted(set(x[0] for x in cells))
    assert len(cells)==len(ns)*9==90 and len(tr)==len(cells)*3
    assert len(records(b/"primary.csv"))==42
    for (n,g,mode),cell in cells.items():
        ts=[z for z in tr if int(z["n"])==n and z["grid"]==g and z["mode"]==mode]
        assert len(ts)==3 and {x["rep"] for x in ts}=={"1","2","3"}
        assert all(x["status"]=="ok" and x["used"]==cell["used"] for x in ts)
        assert len({x["result_sha256"] for x in ts})==1
        equal(statistics.median(D(x["seconds"]) for x in ts),cell["median"])
        equal(max(D(x["peak_mib"]) for x in ts),cell["mib"])
    cost=[]
    for n in ns:
        line=[format(n,",")]
        for g in ("0.1","0.01","continuous"):
            line.extend((fmt(cells[n,g,"exact"]["median"]),fmt(cells[n,g,"auto"]["median"]) +
                         (r"$^{f}$" if cells[n,g,"auto"]["used"]=="float64" else "")))
        cost.append(line)
    tab("costs",cost)
    memory=[]
    for n in ns:
        line=[format(n,",")]
        for g in ("0.1","0.01","continuous"):
            for how in ("exact","auto"):
                line.append(fmt(cells[n,g,how]["mib"],2))
        memory.append(line)
    tab("memory",memory)
    old=records(e/"predecessor.csv")
    previous=[]
    for entry in old:
        current=cells[int(entry["n"]),"0.1","auto"]
        assert all(current[field]==entry[field] for field in ("m","k","d"))
        if entry["status"]=="probability_limit":
            assert entry["reason"]=="work_limit"
            previous.append(entry)
    assert len(previous)==2 and [int(q["n"])for q in previous]==[21521,50000]
    add("evidence/predecessor.csv + benchmarks/measured/cells.csv",FormerM=int(previous[0]["m"]),FormerD=int(previous[0]["d"]),
        LaterM=int(previous[1]["m"]),LaterD=int(previous[1]["d"]))
    add("benchmarks/measured/cells.csv",NewStatusCount=sum(1 for x in cells.values() if x["status"]=="ok"),
        CoarseExactMemory=fmt(cells[1000000,"0.1","exact"]["mib"],2),
        MediumAutoCeil=fmt(cells[200000,"0.1","auto"]["maximum"]))
    add("tables/ordinal_both.csv",TwentyDiff=fmt(od[20,"shared_rank"]["mean"]),ThirtyDiff=fmt(-D(od[30,"shared_rank"]["mean"])))
    fig["times"]=[{key:r[key] for key in ("n","grid","method","used","median","minimum","maximum")} for r in cells.values()]
    def hit(n,g="0.1",mode="auto"):
        return fmt(cells[n,g,mode]["median"])
    add("benchmarks/measured/cells.csv + trial_results.csv",TimedCells=len(cells),MeasuredCalls=len(tr),
        FirstN=21521,SecondN=50000,LowN=min(ns),MedN=200000,HighN=max(ns),
        FirstRun=hit(21521),SecondRun=hit(50000),MidRun=hit(200000),LargeRun=hit(max(ns)),
        LargeExact=hit(max(ns),mode="exact"),LargeHundredth=hit(max(ns),"0.01"),LargeFine=hit(max(ns),"continuous"),
        LargePeak=fmt(cells[max(ns),"0.1","auto"]["mib"],2),HighPeak=fmt(max(D(r["mib"]) for r in cells.values()),2),
        LargeTie=int(cells[max(ns),"0.1","auto"]["m"]),LargeDraw=int(cells[max(ns),"0.1","auto"]["d"]),
        MatrixErr=fmt(max(D(r["max_absolute"]) for r in cells.values())*10**16,3),
        MatrixRel=fmt(max(D(r["max_relative"]) for r in cells.values())*10**13,3))
    wf=records(b/"workflow.csv")
    assert len(wf)==12 and all(D(r["peak_error"])==0 for r in wf)
    def workflow(n,key):
        q=[D(x["call"]) for x in wf if x["n"]==str(n) and x["method"]==key]
        assert len(q)==3
        return fmt(statistics.median(q))
    add("benchmarks/measured/workflow.csv",FlowLarge=workflow(1000000,"audit"),FlowFrame=workflow(1000000,"pandas"),
        FlowSmall=workflow(100000,"audit"),FrameSmall=workflow(100000,"pandas"))
    installs=records(e/"installs.csv")
    assert all(r["status"]=="PASS" and r["version"]==version and r["fingerprint"]==sy["fingerprint"] and
        all(r[k]=="0" for k in ("skipped","failed","errors")) for r in installs)
    # Historical runs were measured on the original distributions. Check both
    # archive identifiers, the unmodified evidence table and both source identities.
    assert sha(e/"installs.csv")=="6a193a255e584a5a19bb8c9b40a8a305c616024359228ce3a2b1111e96468677"
    assert len(installs)==24
    assert {x["archive_sha256"] for x in installs if x["kind"]=="wheel"}=={"b4a4bb27becd04207783cb3444db0b10bde4993a6dd36938c541396f754a1c77"}
    assert {x["archive_sha256"] for x in installs if x["kind"]=="sdist"}=={"d32bea0981e214a96621f133656682c4416c35ceb0d90e8086e33fbfedd65211"}
    with zipfile.ZipFile(wheel) as local_archive:
        inputs=sorted((n,hashlib.sha256(local_archive.read(n)).hexdigest()) for n in local_archive.namelist()
                      if n.startswith("scorepolicyaudit/") and (n.endswith(".py") or
                      (n.startswith("scorepolicyaudit/schemas/") and n.endswith(".json"))))
        notice=b'# SPDX-FileCopyrightText: 2026 Dayoung Ryu\n# SPDX-License-Identifier: MIT\n'
        prior=[]
        for n, _ in inputs:
            data=local_archive.read(n)
            if n.endswith(".py"):
                assert data.startswith(notice)
                data=data[len(notice):]
            prior.append((n,hashlib.sha256(data).hexdigest()))
    # Header removal verifies the historical relation in memory only.
    # Saved runs still require their own unmodified, strict source fingerprint.
    def identity(items):
        return hashlib.sha256(json.dumps(items,separators=(",",":")).encode()).hexdigest()
    assert len(inputs)==30 and sum(n.endswith(".py") for n,_ in inputs)==20
    assert identity(inputs)==panel["build"]
    assert identity(prior)==sy["fingerprint"]=="176ff062335a319d5d36bca1d46e1dbe4020dad95c204e2730e736875553ab10"
    systems=[]
    for name in ("Windows","Ubuntu","macOS"):
        line=[name]
        for py in ("3.11","3.12","3.13","3.14"):
            rr=[x for x in installs if x["system"]==name and x["requested"]==py]
            assert len(rr)==2 and {x["kind"] for x in rr}=={"wheel","sdist"}
            line.append(only({r["python"] for r in rr}))
        systems.append(line)
    tab("platforms",systems)
    def common_int(field):
        return int(only({r[field] for r in installs}))
    add("evidence/installs.csv",Installs=len(installs),Envs=len(installs)//2,NumberTests=common_int("tests"),Functions=common_int("functional"),
        OldOne=common_int("history_100"),OldTwo=common_int("history_110"),OldThree=common_int("history_120"),
        OldRuns=common_int("expected_rejections"),CLI=common_int("cli"))
    tab("methods",([x["tool"]+" "+x["release"],x["scope"]] for x in records(e/"methods.csv")))
    rows=[]
    for i,x in enumerate(records(e/"features.csv")):
        if i in {3,7}: rows.append([r"\addlinespace[2pt]\cmidrule(lr){1-7}\addlinespace[2pt]"+"\n"+x["operation"],*list(x.values())[1:]])
        else: rows.append(list(x.values()))
    tab("features",rows)
    dest=out/"tables"
    out.mkdir(exist_ok=False,parents=True)
    dest.mkdir()
    for name,text in tables.items():
        defined=r"\newcommand{\spaRows"+name.title()+"}{%\n"+text+"}\n"
        (dest/(name+".tex")).write_text(defined,encoding="utf-8",newline="\n")
    (out/"numbers.tex").write_text("".join(r"\newcommand{\sr"+k+"}{"+v+"}\n" for k,v in sorted(macros.items())),encoding="utf-8",newline="\n")
    commands=dict(check="python -I -B reproduce.py check",fetch="python -I -B reproduce.py fetch --out ../raw",
        public="python -I -B reproduce.py public --data ../raw --out ../results",
        example="python -I -B ../analysis/example.py",recount="python -I -B ../analysis/independent.py",
        numbers="python -I -B ../analysis/derive.py",plots="python -I -B ../extensions/display.py")
    outputs={"models":"figure2.csv","pooled":"pooled.csv","ordinal":"ordinal_both.csv","costs":"benchmarks/measured/cells.csv",
             "memory":"benchmarks/measured/cells.csv","platforms":"evidence/installs.csv","features":"evidence/features.csv",
             "methods":"evidence/methods.csv","figure_data":"See extensions/display.py and the revised numbers.json for the final manifest."}
    record=dict(product=sy["product"],version=sy["version"],source_fingerprint=panel["build"],
        values=macros,source=source,sha256=checks,commands=commands,outputs=outputs,working_directory="ScorePolicyAudit_1.0.0_Study",
        limitations="Archived observations in the measurement, interface and installation tables are distinguished from new runs in docs/reproduce.md.")
    for name,obj in [("numbers",record),("plots",fig)]:
        (out/(name+".json")).write_text(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8",newline="\n")
    print(len(macros),"number keys,",len(tables),"tables,",len(checks),"sources checked.")

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for item,dflt in dict(study=".",results="../results/tables",raw="../raw",out="../derived").items():
        ap.add_argument("--"+item,default=Path(dflt),type=Path)
    make(**vars(ap.parse_args()))
