# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Run six additional analyses and check their evidence. Use -I -B.
Run from the extracted study directory. Output folders must be new.
"""
import hashlib,json,subprocess,sys
from pathlib import Path

here=Path(__file__).resolve().parent
root=here.parent
study=Path.cwd()
def load(path):return json.loads(path.read_bytes())
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def require(ok,reason):
    if not ok:raise ValueError(reason)
def check(folder,inventory):
    for name,h in inventory.items():
        if digest(folder/name)!=h:raise ValueError('aggregate differs in '+name)
def execute(filename,*args,capture=False,standard=False):
    result=subprocess.run([sys.executable,'-I','-B',*(['-S'] if standard else []),str(here/filename),*map(str,args)],
        stdout=subprocess.PIPE if capture else None,check=True)
    if capture:return json.loads(result.stdout)
def main():
    fixed=load(here/'expected.json')
    output=root/'expanded'
    paper=root/'summary'
    raw=root/'raw'
    legacy=root/'results/tables'
    times=here/'measurements/windows_times.csv'
    require(study.resolve()==(root/'ScorePolicyAudit_1.0.0_Study').resolve(),'work from the study directory')
    require(not output.exists() and not paper.exists(),'use a fresh workspace')
    check(legacy,fixed['original_legacy'])
    require(digest(times)==fixed['timing_source'],'recorded times')
    execute('worked_case.py',standard=True,capture=True)
    audit=execute('fixtures.py',capture=True)
    require(audit['total']==504,'challenge set')
    execute('study.py','--study',study,'--raw',raw,'--out',output)
    result=execute('verify.py','--analysis',root/'analysis','--raw',raw,'--legacy',legacy,
              '--new',output,capture=True,standard=True)
    require(result==fixed['crosscheck'],'independent checks')
    check(output,fixed['aggregate_tables'])
    execute('summarize.py','--src',output,'--times',times,'--out',paper)
    check(paper,fixed['summary'])
    print('Verified 6 experiments, 504 synthetic fixtures and 7 summary files.')
    print('Reconstruction of recorded timings is separate from the fresh timing sample.')
if __name__=='__main__':main()
