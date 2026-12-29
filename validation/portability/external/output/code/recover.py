"""Independent, score-blind reconstruction of the locked public test panels.
No train/validation prediction is used. Raw cache and panels are local only.
Python 3.11, standard library, offline unless --download is explicitly passed.
"""
import hashlib, io, json, csv, math, re, zipfile, struct, os, sys, argparse, time, email.utils
import urllib.request, urllib.error, urllib.parse, http.client, shutil
from pathlib import Path
from fractions import Fraction
def require(ok,detail):
    if not ok:raise ValueError(detail)
def sha(data):return hashlib.sha256(data).hexdigest()
def seq(xs):return sha(json.dumps(list(xs),separators=(',',':'),ensure_ascii=False).encode())
def fields(data):
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
def csv_bytes(records):
    buf=io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=list(records[0]),lineterminator='\n')
    writer.writeheader();writer.writerows(records)
    return buf.getvalue().encode()
def integer(s):
    x=Fraction(s)
    require(x.denominator==1 and x>=0,'non-integral key')
    return x.numerator
def table(buf):
    try:decoded=buf.decode('utf-8-sig')
    except UnicodeDecodeError:decoded=buf.decode('latin1')
    text=re.split(r'(?im)^\s*@data\s*$',decoded,maxsplit=1)
    require(len(text)==2,'ARFF data section')
    data=text[1]
    cols=[]
    for row in text[0].splitlines():
        if not row.lower().strip().startswith('@attribute'):continue
        rest=row.strip().split(maxsplit=1)[1].strip()
        if rest[0] in ('"',"'"):name=rest[1:].split(rest[0],1)[0]
        else:name=rest.split(maxsplit=1)[0]
        cols.append(name)
    require(len(set(cols))==len(cols) and cols,'ARFF header')
    def parse():
        for row in data.splitlines():
            if not row.strip() or row.strip().startswith('%'):continue
            cells=next(csv.reader([row],quotechar="'" if "'" in row else '"',skipinitialspace=True))
            require(len(cells)==len(cols),'independent width')
            yield tuple(item.strip().strip("'").strip('"')for item in cells)
    return cols,parse()
def source_labels(desc,data,split):
    col,reader=table(data)
    k=col.index(desc['target'])
    base=dict(enumerate(r[k]for r in reader))
    require(len(base)==int(desc['source_n']),'source size')
    col,reader=table(split)
    selected={};training=set()
    for r in reader:
        record=dict(zip((z.lower() for z in col),r,strict=True))
        if integer(record['fold']) or integer(record['repeat']):continue
        key=integer(record['rowid'])
        require(key in base and key not in training and key not in selected,'split duplicate')
        if record['type']=='TEST':selected[key]=base[key]
        else:
            require(record['type']=='TRAIN','split type')
            training.add(key)
    ids=sorted(selected)
    require(set(selected)|training==base.keys() and set(selected.values())==set(json.loads(desc['class_names'])),'partition or classes')
    require(seq(selected)==desc['original_order_sha256'] and seq(ids)==desc['test_keys_sha256'],'official indices')
    require(seq((i,selected[i])for i in ids)==desc['test_labels_sha256'],'source target')
    require(len(selected)==int(desc['test_n']) and desc['event'] in selected.values(),'declared event')
    return selected
def openml_vector(buf,rec,labels):
    names,reader=table(buf)
    pairs=[(a,n)for a,n in enumerate(names)if n.startswith('confidence.')]
    e=int(rec['index0']);require(names[e]==rec['column'] and len(pairs)==2,'named score')
    require({v[11:]for _,v in pairs}==set(labels.values()),'score classes')
    names=[v.lower() for v in names]
    index=names.index('row_id');rep=names.index('repeat');fold=names.index('fold')
    scores={}
    for row in reader:
        if integer(row[rep])!=0 or integer(row[fold])!=0:continue
        i=integer(row[index])
        require(i in labels and i not in scores,'score keys')
        for label in ['correct','truth','actual','true','y_true','class']:
            if label in names:require(labels[i]==row[names.index(label)],'stored target mismatch')
        values=[Fraction(row[z])for z,_ in pairs]
        require(min(values)>=0 and max(values)<=1 and abs(sum(values)-1)<=Fraction(1,1000000),'score specification')
        scores[i]=float(Fraction(row[e]))
    return scores
def tab_index(archive,meta,desc,labels):
    q=json.loads(meta)
    require(q['dtype']=='float32' and q['fold']==0 and q['dataset']==desc['archive_source'].split('/')[-3],'wrong TabRepo dataset/fold/dtype')
    require(q['pred_test_shape']==[len(q['models']),len(labels)]and len(set(q['models']))==len(q['models']),'wrong prediction dimensions')
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        require(len(z.infolist())==1 and z.infolist()[0].file_size<8*2**20,'label archive')
        tab=list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode('utf-8-sig'))))
    require(len(tab[0])==2 and tab[0][1]==desc['target'],'label csv')
    order=[integer(r[0])for r in tab[1:]]
    require(set(order)==labels.keys() and len(order)==len(labels) and seq(order)==desc['archive_test_order_sha256'],'test alignment')
    coding=json.loads(desc['mapping'])
    require(set(coding)==set(labels.values()) and set(coding.values())=={0,1},'not a bijection')
    require(all(coding[labels[integer(r[0])]]==integer(r[1]) for r in tab[1:]),'encoded target differs')
    return q['models'],order,coding[desc['event']]
def tab_vector(buf,rec,tab):
    models,ids,event=tab
    k=models.index(rec['public_id'])
    length=len(ids)*4
    require(str(k)==rec['index0'] and rec['bytes_range']==f'{k*length}-{(k+1)*length-1}','column or byte offset')
    require(len(buf)==length and int(rec['original_file_bytes'])==len(models)*length,'byte length')
    require(rec['transform']==('none' if event else 'binary64 1-p'),'positive event orientation')
    return {i:q[0] if event else 1.-q[0] for i,q in zip(ids,struct.iter_unpack('<f',buf),strict=True)}
def recover_one(desc,records,reader):
    d=desc['did'];t=desc['task'];s=desc['source']
    base=reader(f'files/openml/data{d}.arff',desc['official_data'],desc['data_sha256'])
    split=reader(f'files/openml/split{t}.arff',desc['official_split'],desc['split_sha256'])
    target=source_labels(desc,base,split)
    if s=='TabRepo':
        src=desc['archive_source']
        md=reader(f'metadata/tab/{d}/metadata.json',src,desc['archive_metadata_sha256'])
        label=reader(f'files/tab/{d}/label-test.csv.zip',src.rsplit('/',1)[0]+'/label-test.csv.zip',desc['test_label_file_sha256'])
        tab=tab_index(label,md,desc,target)
    else:require(s=='OpenML-CC18','unknown source')
    vectors={}
    for r in records:
        require(r['task']==t and r['did']==d and r['source']==s,'mixed source')
        if s=='TabRepo':
            path=f"files/tab/{d}/block_{int(r['index0'])}.dat"
            buf=reader(path,r['url'],r['payload_sha256'],r['bytes_range'],int(r['original_file_bytes']))
            values=tab_vector(buf,r,tab)
        else:
            path=f"files/runs/{int(r['public_id'])}.arff"
            buf=reader(path,r['url'],r['payload_sha256'])
            require(r['column']=='confidence.'+desc['event'],'event column')
            values=openml_vector(buf,r,target)
        require(len(buf)==int(r['payload_bytes']) and set(values)==set(target) and seq(values)==r['score_order_sha256'],'score row order')
        require(r['model_key_sha256']==desc['test_keys_sha256'] and all(0<=x<=1 for x in values.values()),'bounds or keys')
        require(seq(values[i].hex() for i in sorted(values))==r['vector_sha256'],'score representation')
        require(r['family']not in vectors,'repeated family')
        vectors[r['family']]=values
    require(len(vectors)==int(desc['models']) and 4<=len(vectors)<=6,'families')
    panel=csv_bytes([dict(row_id=i,y=int(target[i]==desc['event']),**{f:v[i].hex()for f,v in vectors.items()})for i in sorted(target)])
    require(sha(panel)==desc['panel_sha256'],'panel hash')
    return panel

HOSTS={'openml.org','www.openml.org','api.openml.org','data.openml.org','tabrepo.s3.us-west-2.amazonaws.com'}
def safe(url):
    uri=urllib.parse.urlsplit(url)
    require(uri.scheme=='https' and uri.hostname in HOSTS and not uri.username and not uri.password and uri.port in (None,443),'unknown host or scheme')
class RestrictedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,h,link):
        safe(link)
        return super().redirect_request(req,fp,code,msg,h,link)
def download(url,interval,length,cap):
    safe(url);opener=urllib.request.build_opener(RestrictedRedirect)
    for n in range(3):
        wait=1.5*(n+1)
        try:
            headers={'User-Agent':'ScorePolicyAudit public reproducibility research 1.0','Accept-Encoding':'identity'}
            with opener.open(urllib.request.Request(url,headers=headers,method='HEAD'),timeout=45)as response:
                size=int(response.headers.get('Content-Length')or 0)
            if interval:
                require(re.fullmatch('[0-9]+-[0-9]+',interval)and length==size,'byte-range size')
                headers['Range']='bytes='+interval
                lo,hi=map(int,interval.split('-'))
                require(0<=lo<=hi<size,'byte range')
                size=hi-lo+1
            require(0<size<=cap,'review size before transfer')
            with opener.open(urllib.request.Request(url,headers=headers),timeout=90)as response:
                if interval:
                    require(response.status==206 and response.headers.get('Content-Range')==f'bytes {interval}/{length}','byte-range response')
                b=response.read(size+1)
                require(len(b)==size,'wrong size')
                return b
        except urllib.error.HTTPError as e:
            if e.code not in (408,425,429,500,502,503,504) or n==2:raise
            delay=e.headers.get('Retry-After')
            if delay:wait=float(delay) if delay.isdigit() else max(0,email.utils.parsedate_to_datetime(delay).timestamp()-time.time())
        except (OSError,http.client.HTTPException):
            if n==2:raise
        time.sleep(wait)
def make_reader(root,online=False):
    root=root.resolve();used=0
    def readpath(name,url,expected,interval='',length=0):
        nonlocal used
        p=(root/name).resolve()
        require(root in p.parents,'cache escape')
        if p.is_file():buf=p.read_bytes()
        else:
            require(online,'missing inputs, explicit download required')
            cap=min(80*2**20,(8*2**30-used)//3)
            p.parent.mkdir(parents=True,exist_ok=True)
            require(shutil.disk_usage(p.parent).free >=10*2**30+cap,'disk reserve')
            buf=download(url,interval,length,cap)
            used+=len(buf)*3
            require(sha(buf)==expected,'upstream bytes changed, stop')
            with p.open('xb')as f:f.write(buf)
        require(sha(buf)==expected,'input integrity')
        return buf
    return readpath
def make_panels(tables,cache,destination,online=False):
    require(not destination.exists(),'choose a fresh output folder')
    data=fields((tables/'sources.csv').read_bytes());models=fields((tables/'models.csv').read_bytes())
    require(len(set(r['unit']for r in data))==len(data),'source duplicate')
    destination.mkdir(parents=True)
    readpath=make_reader(cache,online);summary=[]
    for desc in data:
        ident=desc['did']
        require(ident.isdigit(),'source id')
        f=destination/(ident+'.csv')
        chosen=[v for v in models if v['did']==ident]
        panel=recover_one(desc,chosen,readpath)
        with f.open('xb')as stream:stream.write(panel)
        summary.append(dict(did=int(ident),test_rows=int(desc['test_n']),models=len(chosen),panel_sha256=sha(panel)))
    require(sum(r['models'] for r in summary)==len(models),'orphan model')
    return summary
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--tables',type=Path,default=Path(__file__).resolve().parents[1]/'tables')
    ap.add_argument('--cache',type=Path,required=True);ap.add_argument('--panels',type=Path,required=True)
    ap.add_argument('--download',action='store_true')
    q=ap.parse_args()
    summary=make_panels(q.tables,q.cache,q.panels,q.download)
    print('Verified original test sources',len(summary),'models',sum(v['models']for v in summary))
