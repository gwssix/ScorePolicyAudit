"""Check process isolation with synthetic inputs. No task data or path names are printed."""
from pathlib import Path
import os, sys, json, subprocess, tempfile, importlib.metadata
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))

# Only fixed categories can appear in an Actions trace.
def label(p):
    known = {
        '/etc/localtime':'localtime', '/etc/timezone':'timezone', '/etc/os-release':'os-release',
        '/usr/lib/os-release':'os-release','/etc/mime.types':'mime-types','/etc/ld.so.cache':'loader-cache',
        '/proc/meminfo':'meminfo','/proc/cpuinfo':'cpuinfo','/proc/stat':'proc-stat',
        '/proc/self/stat':'self-stat','/proc/self/statm':'self-statm',
        '/proc/self/cgroup':'cgroup','/proc/filesystems':'filesystems',
        '/proc/net/dev':'net-dev','/proc/diskstats':'diskstats',
        '/proc/sys/kernel/random/boot_id':'boot-id','/dev/urandom':'random-device',
        '/usr/share/zoneinfo/UTC':'zone-utc','/usr/share/zoneinfo/Etc/UTC':'zone-etc-utc',
        '/sys/devices/system/cpu/online':'cpu-online',
        '/System/Library/CoreServices/SystemVersion.plist':'system-version'}
    if p in known:return known[p]
    for key in ('/proc/','/etc/','/opt/','/usr/','/sys/','/tmp/','/dev/','/var/','/private/','/System/','/Library/','/home/','/Users/'):
        if p.startswith(key):return key.strip('/')+'-other'
    return 'unclassified'

def child(location,arm):
    from receiver_start import initialize
    count=initialize()
    print('PROBE930 '+json.dumps(dict(arm=arm,os_reads=count)),flush=True)
    sys.path.insert(0,str(location/'compare/code'))
    import r3_receiver as rx
    if arm=='boundary':
        hits,external=rx.monitor(location/'bridge')
        try:
            with (location/'synthetic-forbidden-marker').open('rb'):
                raise AssertionError('unexpected study open')
        except RuntimeError as exc:
            assert str(exc)=='unexpected study access' and len(external)==1
            print('PROBE930 '+json.dumps(dict(blocked_marker=True)),flush=True)
            return
        raise AssertionError('missing rejection')
    seen=set()
    def summary(event,args):
        if event!='open' or not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
        p=os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
        if any(p.startswith(os.path.normcase(str(x))+os.sep)for x in [sys.prefix,sys.base_prefix,Path.cwd(),location])or os.path.basename(p) in ('nul','null'):return
        if p in seen:return
        seen.add(p)
        frame=sys._getframe(1)
        frames=[]
        for _ in range(8):
            if frame is None:break
            name=frame.f_globals.get('__name__','')
            allowed=('pandas','numpy','dateutil','zoneinfo','packaging','platform','os','sysconfig','proc','multiprocessing','pathlib',
                     'locale','tzlocal','psutil','scipy','uuid','subprocess','tempfile','linecache','inspect','importlib','warnings','socket',
                     'logging','mimetypes','time','ssl','distro','rich','yaml','typing','tomllib','email','json','gettext','threading','re','re._compiler')
            module=name if name.split('.')[0] in allowed and name.replace('.','').replace('_','').isalnum() else 'another'
            frames.append((module,frame.f_lineno))
            frame=frame.f_back
        print('PROBE930 '+json.dumps(dict(arm=arm,category=label(p),readonly=args[1]in ('r','rb'),calls=frames),sort_keys=True),flush=True)
    sys.addaudithook(summary)
    rx.main(arm,'history',location/'bridge')

def check(location):
    from suite import sha,EXPECTED,CONFIG
    assert sys.version_info[:3]==(3,12,10) and __debug__
    group=location/'compare/code'
    sys.path.insert(0,str(group))
    import r3_run as rr
    import r1_check
    for key,val in CONFIG['requests/checks/source_pins.json'].items():assert sha(group/key)==val
    for key,val in EXPECTED['origin'].items():assert sha(location/'bridge'/key)==val
    index=rr.db.data(rr.db.ROOT/'checks/r3_plan.json')['indices'][0]
    seq,slots,_=r1_check.key(r1_check.seedmap(rr.db.data(rr.db.ROOT/'checks/r1_plan.json'))[32,index],32)
    assert os.environ['TZ']=='UTC'
    assert Path(tempfile.gettempdir()).resolve()==Path(tempfile.gettempdir())
    # Only a synthetic test marker. Attempting to read it must still fail.
    marker=location/'synthetic-forbidden-marker'
    with marker.open('xb')as f:f.write(b'SYNTHETIC CONTROL')
    with tempfile.TemporaryDirectory()as t:
        trial=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(Path(__file__).resolve()),location,'boundary'],
                             cwd=t,check=True,timeout=90,capture_output=True)
        assert json.loads(trial.stdout.decode('utf8').splitlines()[-1][9:])=={'blocked_marker':True}
        print('PROBE930 '+json.dumps(dict(blocked_marker=True,canonical_temp=True)),flush=True)
    failed=0
    for arm in ('B2','B6'):
        with tempfile.TemporaryDirectory(prefix='tx') as dst:
            rr.ports.activate(arm,location/'bridge')
            record=rr.producer.synthetic(Path(dst),arm,32,index)
            payload={key:dict(payload=bundle)for key,bundle,proof in rr.delivery.balanced(record,arm,[f'{z:05d}'for z in slots])}
            with tempfile.TemporaryDirectory(dir=dst,prefix='rx')as t:
                rr.pack(Path(t)/'request.bin',payload)
                env=os.environ.copy()
                env.update(TMP=t,TEMP=t,TMPDIR=t,USERPROFILE=t,HOME=t,APPDATA=t,LOCALAPPDATA=t)
                result=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(Path(__file__).resolve()),location,arm],
                             cwd=t,env=env,timeout=420,capture_output=True)
                lines=result.stdout.decode('utf8','replace').splitlines()
                for s in lines:
                    if s.startswith('PROBE930 '):print(s,flush=True)
                if result.returncode:
                    failed+=1
                    result_type='unexpected_open' if b'unexpected opens' in result.stderr else 'subprocess_failure'
                else:
                    stamp=json.loads(lines[-1])
                    assert not stamp['other_paths'] and stamp['pid']!=os.getpid()
                    result_type='passed'
                print('PROBE930 '+json.dumps(dict(arm=arm,code=result.returncode,synthetic_rows=32,result=result_type)),flush=True)
    if failed:raise SystemExit(1)
if __name__=='__main__':
    source=Path(sys.argv[1]).resolve()
    if len(sys.argv)==2:check(source)
    else:child(source,sys.argv[2])
