"""Byte-preserving synthetic handover transport. No labels about test conditions."""
from pathlib import Path,PurePosixPath
import base64,hashlib,json,zlib,tempfile
from files14 import dump,sha,write,get
def encode(b):return base64.b64encode(b).decode('ascii')
def decode(s):return base64.b64decode(s,validate=True)
def packet(path,keep=lambda q:True):
    files={}
    for f in sorted(path.rglob('*')):
        if not f.is_file():continue
        rel=f.relative_to(path).as_posix()
        if keep(rel):files[rel]=encode(f.read_bytes())
    return files
def restore(p,files):
    for k,v in files.items():
        name=PurePosixPath(k)
        assert k==name.as_posix()and '\\'not in k and ':'not in k and not name.is_absolute()and '..'not in name.parts
        write(p/k,decode(v))
def pack(p,data):
    write(p,zlib.compress(dump(data),3))
def unpack(p):return json.loads(zlib.decompress(p.read_bytes()))
def direct(p):
    spec=get(p/'spec.json')
    return [(p/str(i),h,c)for i,(h,c)in enumerate(zip(spec['meta'],spec['cutoffs'],strict=True))],tuple(spec['allow'])
def size(files):return sum(len(decode(x))for x in files.values())
def new_inputs(v,m,c,allow):
    from files14 import table,scorefile
    files={'spec.json':encode(dump(dict(meta=m,cutoffs=[f'{x/100:.2f}'for x in c],allow=allow)))}
    for i,items in enumerate(v):
        files[str(i)+'/scores.csv']=encode(scorefile(items))
        files[str(i)+'/labels.csv']=encode(table(['observation_id','y_true'],((k,t)for k,x,t in items)))
    return files
def identical(b1,b2):return sha(dump(b1))==sha(dump(b2))