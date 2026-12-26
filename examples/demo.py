# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Run after installation with python -m examples.demo."""
import json
from pathlib import Path
from scorepolicyaudit import apply, compare, evaluate, freeze, load_labels, load_scores, replay
from scorepolicyaudit.storage import stage, write_table
from .fixtures import write, S2


def check(out):
    expected=json.loads(Path(__file__).with_name("expected.json").read_bytes())["B"]
    with stage(out,"policy-check") as (temp, final):
        d=write(temp/"inputs")
        policy=freeze(cutoff="0.50",reason="synthetic example B")
        result=[]
        for rule, ref in expected["policies"].items():
            rows=apply(load_scores(d),policy,withholding=(rule,"0.25"))
            run=evaluate(rows,load_labels(d),out=temp)
            for name,target in [("remaining_fn",ref["fn"][1]),("remaining_fp",ref["fp"][1]),
                                ("mpr",ref["mpr"]),("fp_per_1000",ref["fp_per_1000"]),
                                ("wpf",ref["wpf"]),("coverage",expected["coverage"])]:
                v=run.metrics[name]
                error=abs(v.value-target)
                result.append((run.path.name,rule,name,target,v.numerator,v.denominator,v.value,error,
                               "PASS" if error<=1e-12 else "FAIL"))
        write_table(temp/"check.csv","run rule metric expected numerator denominator actual abs_error status".split(),result)
    if any(x[-1]!="PASS" for x in result):
        raise AssertionError("example B mismatch")
    return final


def run(out):
    with stage(out,"demo") as (d,final):
        source=write(d/"source", split="validation",
                     ids=("V1", "V2", "V3", "V4"),
                     values=("0.45", "0.55", "0.80", "0.20"))
        target=write(d/"target")
        alternative=write(d/"replacement",values=S2)
        policy=freeze(source,target_sensitivity=".90")
        if str(policy.cutoff) != "0.45":
            raise AssertionError("validation cutoff mismatch")
        transfer=apply(load_scores(target),policy)
        registered=evaluate(transfer,load_labels(target),out=d)
        validation=replay(registered.path,inputs=target,source=source,out=d)
        if validation["status"]!="PASS":
            raise AssertionError("source transfer replay")
        fixed=freeze(cutoff="0.5",reason="example A")
        a=evaluate(apply(load_scores(target),fixed),load_labels(target),out=d)
        b=evaluate(apply(load_scores(alternative),fixed),load_labels(alternative),
                   out=d,reference=a.path.name)
        result=compare(a,b,allow_changes=["scores"],out=d)
        if result["changed_ids"]!=["A","C"]:
            raise AssertionError("wrong observations")
        check(d)
    return final


if __name__=="__main__":
    print("Synthetic A and B passed:",run(Path("runs")))
