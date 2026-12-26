# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Check the geometry behind an aggregate example without sharing individual scores.
"""
import csv,io,hashlib,json,zipfile
from fractions import Fraction as F
from pathlib import Path
def verify(source):
    plan=json.loads((Path(__file__).with_name('plan.json')).read_bytes())
    with zipfile.ZipFile(source/'Zenodo_Deposit.zip') as z:
        data=z.read('predictions/oof_strict.csv')
    if hashlib.sha256(data).hexdigest()!=plan['strict_sha256']:
        raise ValueError('strict export differs')
    items=list(csv.DictReader(io.StringIO(data.decode('utf8'))))
    raw=[F(t['gnn']) for t in items]
    rounded=[F(round(x*10000),10000) for x in raw]
    k=(len(items)*20+50)//100
    if any((x>=F(1,2))!=(y>=F(1,2)) for x,y in zip(raw,rounded)):
        raise ValueError('an underlying decision changed')
    fp={i for i,p in enumerate(raw) if p>=F(1,2) and items[i]['label']=='0'}
    report={}
    for name,rep in [('raw',raw),('four',rounded)]:
        distance=[abs(x-F(1,2)) for x in rep]
        edge=sorted(distance)[k-1]
        ahead={i for i,v in enumerate(distance) if v<edge}
        tie={i for i,v in enumerate(distance) if v==edge}
        rem=F(len(fp-ahead))-F((k-len(ahead))*len(tie&fp),len(tie))
        report[name]=[len(ahead),len(tie),len(set(rep[i] for i in tie)),len(tie&fp),str(rem)]
    if report!={'raw':[173,1,1,1,'218'],'four':[173,2,2,1,'437/2']}:
        raise ValueError('worked case differs')
    return report
if __name__=='__main__':
    print(json.dumps(verify(Path('../raw')),sort_keys=True))
