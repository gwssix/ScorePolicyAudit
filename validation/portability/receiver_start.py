"""Initialize interpreter metadata before the unchanged per-request file audit."""
import os
import sys

def initialize():
    if not __debug__ or not sys.flags.isolated:
        raise RuntimeError("An isolated interpreter with assertions is required")
    paths = {os.path.normcase(os.path.realpath(p)) for p in (sys.prefix,sys.base_prefix)}
    count = 0
    active = True
    def before_monitor(event,args):
        nonlocal count
        if not active or event != 'open' or not args or not isinstance(args[0],(str,bytes,os.PathLike)):
            return
        name = os.path.normcase(os.path.realpath(os.fsdecode(args[0])))
        if any(name.startswith(p+os.sep) for p in paths):
            return
        if (sys.platform == 'darwin' and name == '/System/Library/CoreServices/SystemVersion.plist'
                and args[1] == 'r' and sys._getframe(1).f_globals.get('__name__') == '_osx_support'):
            count += 1
            return
        raise RuntimeError('unexpected open during interpreter initialization')
    sys.addaudithook(before_monitor)
    import sysconfig
    sysconfig.get_config_var('HOST_GNU_TYPE')
    active = False
    return count

if __name__ == '__main__':
    initialize()
    from pathlib import Path
    import runpy
    sys.argv.pop(0)
    assert Path(sys.argv[0]).name == 'r3_receiver.py'
    sys.stderr.buffer.write(b'UTC930 ready\n')
    sys.stderr.flush()
    runpy.run_path(sys.argv[0],run_name='__main__')
