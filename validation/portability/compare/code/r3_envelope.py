"""Shared record comparison with an optional independently retained file inventory."""
from transport import decode
from files14 import sha
def inventory(files):
    return {k:sha(decode(v)) for k,v in files.items() if k=='pair.json' or k.startswith(('saved0/','saved1/'))}

def evidence_mismatch(files,expected):
    observed=inventory(files)
    changed=[k for k in expected.keys()|observed.keys() if expected.get(k)!=observed.get(k)]
    if not changed:return None
    sides={'left' if k.startswith('saved0/') else 'right' if k.startswith('saved1/') else 'pair' for k in changed}
    return next(iter(sides)) if len(sides)==1 else 'both'
