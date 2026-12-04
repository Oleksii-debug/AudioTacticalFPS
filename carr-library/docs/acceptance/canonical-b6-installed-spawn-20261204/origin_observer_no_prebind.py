"""Read-only per-process origin observer; does not import application packages."""
import atexit
import hashlib
import json
import os
from pathlib import Path
import sys

OUT = Path('/workspace/scratch/fc3f3d8214b3/canonical-b6-installed-spawn-20261204/evidence')
LOG = os.environ.get('RESONANCE_WHEEL_ORIGIN_RECEIPTS')
_seen = None
_active = False


def record(reason):
    global _seen, _active
    if not LOG or _active:
        return
    names = tuple(sorted(name for name, module in tuple(sys.modules.items())
                         if module is not None and any(
                             name == root or name.startswith(root + '.')
                             for root in ('carr_library', 'bootstrap'))))
    if not names or (reason != 'exit' and names == _seen):
        return
    _active = True
    try:
        inventory = json.loads((OUT / 'installed-origins.json').read_text())
        expected = inventory['module_origins']
        loaded = {}
        errors = []
        for name in names:
            module = sys.modules[name]
            if name in expected:
                path = Path(module.__file__).resolve(strict=True)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                loaded[name] = dict(origin=str(path), sha256=digest)
                if str(path) != expected[name]['origin']:
                    errors.append('Production source fallback: ' + name)
                if digest != expected[name]['sha256']:
                    errors.append('Loaded production bytes differ: ' + name)
            else:
                root, *parts = name.split('.')
                directory = Path(inventory['package_roots'][root]).joinpath(*parts)
                locations = [str(Path(p).resolve(strict=True)) for p in module.__path__]
                loaded[name] = dict(kind='namespace', namespace_locations=locations)
                if (getattr(module, '__file__', None) is not None
                        or module.__spec__.origin is not None
                        or locations != [str(directory)]
                        or not any(member.startswith(name + '.') for member in expected)):
                    errors.append('Unexpected production namespace: ' + name)
        original_argv = list(getattr(sys, 'orig_argv', []))
        result = dict(status='FAIL' if errors else 'PASS', reason=reason,
                      pid=os.getpid(), parent_pid=os.getppid(), argv=list(sys.argv),
                      original_argv=original_argv,
                      spawn_child='--multiprocessing-fork' in original_argv,
                      loaded_modules=loaded, loaded_count=len(loaded), errors=errors)
        target = Path(LOG) / ('loaded-production-' + str(os.getpid()) + '.json')
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        temporary.replace(target)
        _seen = names
    finally:
        _active = False


def audit(event, arguments):
    # Each real SQLite-death child reaches sqlite3.connect after its test
    # module and production imports, before os._exit bypasses atexit.
    if event == 'sqlite3.connect':
        record(event)


if LOG:
    sys.addaudithook(audit)
    atexit.register(record, 'exit')
