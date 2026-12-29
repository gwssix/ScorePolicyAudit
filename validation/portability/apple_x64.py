"""Check macOS Intel install inputs while keeping every runtime version fixed."""
import ast, hashlib, platform, sys
from pathlib import Path
from importlib import metadata

EXTRA = {11: {'numpy': ('2.4.6',
                ['0280e0356c0829a18d9de1cb7eee50ec22ca639878d7240307ca0943d73cd2c4',
                 '8155154c7c691289fe18f510b5d4657c68c67989f293f0535a91360392ff6538']),
      'pandas': ('3.0.3', ['455f6f8139d4282188f526868dbc3c828470e88a3d9d59a891bd46a455f21b98']),
      'pillow': ('13.0.0', ['6f38f3f885a09cafc93fd667b1173a92f379e43785d635e7983c893f0da319fb'])},
 12: {'MarkupSafe': ('3.0.4', ['61631e08084be9e21a8967ec3139c7616ed7c5e9368e05c86d1b39562c8a57b6']),
      'PyYAML': ('6.0.5', ['0fffddba0026fe4ef2b98b7a6f0066e70b83dff1cf0fb51749d779c139cf6872']),
      'cffi': ('2.1.1', ['c8c69575568085ba0b1b10c0249d779a214aea6f6522e949a0fc9fb0fcb449d0']),
      'hf-xet': ('1.8.2', ['76fc28c461ccefc2cdb6903d708699fd04ab77476820acf4100f7f9665a73501']),
      'httptools': ('0.9.0', ['45b3002392948dcf578029c89f6318e1289a993a1a5ec38a4161560fab60f811']),
      'numpy': ('2.6.0',
                ['27f082a2f2524adff026016314f85dce6385f72a26de42eae2d1f8b2424ed440',
                 '53e5d337d8d88f57714157cfc263dfac530ac2edece28f3e10842e1aee5efd10']),
      'pandas': ('3.0.3', ['fed2ff7fd9779120e388e285fc029bd5cf9490cdd2e4166a9ee22c0e49a9ab09']),
      'psutil': ('7.2.2', ['ed0cace939114f62738d808fdcecd4c869222507e266e574799e9c0faa17d486']),
      'pyarrow': ('27.0.0', ['639e03e3a065224000b341579b620acf0db331164d4db6ba0c600dcd1603dbea']),
      'pydantic_core': ('2.50.5', ['24d23de96195ff9637e5940a7fbde3bea6a355b26fb5f491737dd803aa5d5a93']),
      'pygit2': ('1.21.1', ['701f7d90076a87efd6b4c4b7fc1850f4e92c47a598e610e22351e19b0e07266b']),
      'scipy': ('1.18.1',
                ['457fd7a2a8edeb044ab6ffbc0aa03ff6cd18491356e5e0c834d76ce621b916d1',
                 '78c0665edead396b1abb4897c41a5c1d9bf090c8a637a4c20a61678e0a264e66']),
      'watchfiles': ('1.3.0', ['000b9688fc8133037a8b075c8ebf98f32844ff8964dda61e85c1db547dafc441']),
      'xxhash': ('4.1.0', ['05bf1466e7eab5980d21bd4b40613d551ab0076543fb82d7568222e11641712d'])}}
BUILD = {'cffi': ('2.1.1', ['c8c69575568085ba0b1b10c0249d779a214aea6f6522e949a0fc9fb0fcb449d0']),
 'maturin': ('1.14.1',
             ['f3306078070c1508fd715b9116070cbcaff5959024272a9f1e6f5cb29768b86c',
              'ffe5ad71f21d1e6603c4dd75f7fee34adf5ed5ebcebb692886549888ebb329ed']),
 'pycparser': ('3.12', ['a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e']),
 'setuptools': ('84.2.1', ['ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2'])}
SOURCE_SHA = '1f763c5bcb70bd3edcf94ba085ea576de3e1f8ca77703b7c06838a67762d7483'
RELEASE_SHA = '35975d4a02b106b0ab674605aa306db868b56ebb0a0b0598c384cf7f7c117a14'
TOOLS_SHA = '7ad89363f5b9307fd5cad50efa009c4d396de24097688914f90952a9c165c158'

BASE = Path(__file__).resolve().parent
CORE = BASE.parents[1]/'reproduction'/'requirements.txt'

def load_pins():
    tools=BASE/'wheels.py'
    assert hashlib.sha256(CORE.read_bytes()).hexdigest()==RELEASE_SHA
    assert hashlib.sha256(tools.read_bytes()).hexdigest()==TOOLS_SHA
    core={}
    for line in CORE.read_text(encoding='ascii').splitlines():
        if not line or line.startswith('#'):continue
        spec,*options=line.split()
        name,ver=spec.split('==')
        core[name]=(ver,[x.split('sha256:')[1]for x in options])
    modern=ast.literal_eval(next(n.value for n in ast.parse(tools.read_text(encoding='utf-8')).body if isinstance(n,ast.Assign)))
    assert len(core)==11 and len(modern)==126 and modern['cryptography'][0]=='51.0.1'
    for group,minor in ((core,11),(modern,12)):
        for pkg,(expected,pins)in EXTRA[minor].items():
            assert group[pkg][0]==expected and pins
            group[pkg]=(expected,sorted(set(group[pkg][1])|set(pins)))
    return core,modern

def lines(stage):
    core,modern=load_pins()
    if stage=='core':entries=core
    elif stage=='base':entries={k:modern[k]for k in ('pandas','numpy','python-dateutil','scipy','tzdata')}
    elif stage=='build':entries=BUILD
    elif stage=='source':entries={'cryptography':(modern['cryptography'][0],[SOURCE_SHA])}
    elif stage=='packages':entries={k:v for k,v in modern.items() if k!='cryptography'}
    else:raise ValueError('Wrong stage')
    for pkg,(version,pins)in sorted(entries.items()):
        assert pins and all(len(bytes.fromhex(p))==32 for p in pins)
        yield pkg+'=='+version+''.join(' --hash=sha256:'+v for v in pins)

def run(stage):
    assert __debug__ and sys.flags.isolated
    assert platform.system()=='Darwin' and platform.machine()=='x86_64'
    assert sys.version_info[:3]==((3,11,9)if stage in ('core','core-check')else (3,12,10))
    if stage in ('core-check','tools-check'):
        entries=load_pins()[int(stage=='tools-check')]
        for name,(version,_)in entries.items():
            assert metadata.version(name)==version,name
        if stage=='tools-check':
            from cryptography.hazmat.backends.openssl.backend import backend
            assert backend.openssl_version_text().startswith('OpenSSL ')
        print('INTEL930',stage,len(entries),'versions confirmed')
    else:
        for line in lines(stage):print(line)

if __name__=='__main__':
    run(sys.argv[1])
