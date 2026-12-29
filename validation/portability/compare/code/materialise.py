"""Prepare only pinned prior implementations from two local source archives, without executing them."""
from pathlib import Path
import io,csv,sys,zipfile,json,hashlib,ast
root=Path(__file__).resolve().parents[1]
def fingerprint(b):
    if isinstance(b,bytes):return hashlib.sha256(b).hexdigest()
    with b.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main(commit,supplement,out):
    if not __debug__:raise RuntimeError('Do not use Python -O')
    baseline=json.loads((root/'checks/baseline.json').read_bytes())
    assert fingerprint(commit)=='9f59f0e5c907486c92a60b1973349554e71a265450fbfe7bb1bed67c0381abbc'
    assert fingerprint(supplement)==baseline['supplementary_2']
    pins=list(csv.DictReader(io.StringIO((root/'tables/origins.csv').read_text('utf8'))))
    files={}
    for row in pins:
        arc=commit if row['origin']=='9-24/commit.zip'else supplement
        with zipfile.ZipFile(arc)as z:
            src=z.read(row['member'])
            assert fingerprint(src)==row['sha256']
            files[row['filename']]=src
    text=files['exchange.py'].decode('utf-8-sig')
    part,=[f for f in ast.parse(text).body if isinstance(f,ast.FunctionDef)and f.name=='evidence']
    assert (part.lineno,part.end_lineno)==(93,98)
    files['event_source.py']=(ast.get_source_segment(text,part)+'\n').encode()
    expected=json.loads((root/'checks/qualification.json').read_bytes())['frozen_sources']
    assert {k:fingerprint(v)for k,v in files.items()if k!='event_source.py'}==expected
    assert set(files)=={'exchange.py','event_source.py','faults.py','saved_pandas.py','handover.py','exp07.csv','exp09.csv'}
    out.mkdir(parents=True,exist_ok=False)
    for name,body in files.items():
        with (out/name).open('xb')as f:f.write(body)
    print('Verified',len(files),'pinned local source and evidence files')
if __name__=='__main__':main(*(Path(x) for x in sys.argv[1:]))