# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Read only the fixed public inputs, print counts and keep row-level data temporary.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

def run():
    sys.path.insert(0,str(Path.cwd()/"kit"))
    from inputs import panels
    from session import Session
    public,_=panels(Path("../raw"))
    with TemporaryDirectory(dir=Path.cwd().parent) as temp:
        def get(model):
            z=Session(Path(temp),(model,0),public[model,0])
            outcome=z.evaluate(z.apply("None","0"),persist=True)
            return outcome.path,z.inputs
        svm,source_a=get("svm")
        gnn,source_b=get("gnn")
        import scorepolicyaudit as spa
        check = spa.check_eligibility(svm, gnn)
        print(check["issues"][0]["code"])
        audit = spa.audit_report(svm, gnn,
            allow_changes=("model", "scores"),
            replay_inputs=(source_a, source_b))
        fn = audit["movement"]["threshold_errors"]["fn"]
        print(audit["replay"]["status"])
        print(fn["resolved"], fn["introduced"])
        if (fn["resolved"],fn["introduced"])!=(90,21):
            raise ValueError("Unexpected transitions")
        if check["eligible"] or check["issues"][0]["code"]!="undeclared_or_protected":
            raise ValueError("Expected an undeclared substitution")
        if audit["status"]!="ok" or audit["replay"]["status"]!="passed":
            raise ValueError("Both input folders should replay")
        if len(spa.compare(svm,gnn,allow_changes=("model","scores"))["introduced_fn"])!=fn["introduced"]:
            raise ValueError("Row comparison")

if __name__=="__main__":
    run()
