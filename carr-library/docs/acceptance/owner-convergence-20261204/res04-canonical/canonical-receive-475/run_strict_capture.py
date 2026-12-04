"""Run unchanged ci_check and passively retain its original JUnit reports."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

EVIDENCE = Path(__file__).resolve().parent
STATE = json.loads((EVIDENCE / 'setup-state.json').read_text())
WORKTREE = Path(STATE['worktree'])
PROJECT = WORKTREE / 'carr-library'
phase, interpreter, mode, *modules = sys.argv[1:]
assert mode in {'source', 'installed'} and modules
target = EVIDENCE / phase
target.mkdir()
temporary = Path(tempfile.mkdtemp(prefix='res04-junit-', dir='/tmp'))
libc = ctypes.CDLL(None, use_errno=True)
fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
if fd < 0:
    raise OSError(ctypes.get_errno(), 'inotify_init1')
MASK = 0x100 | 0x80 | 0x8  # create, moved-to, close-write
root_watch = libc.inotify_add_watch(fd, os.fsencode(temporary), MASK)
if root_watch < 0:
    raise OSError(ctypes.get_errno(), 'inotify_add_watch')
watches = {root_watch: temporary}
stop = threading.Event()
reports = []
observer_errors = []


def observe():
    while True:
        readable = select.select([fd], [], [], .01)[0]
        if not readable:
            if stop.is_set():
                return
            continue
        data = os.read(fd, 65536)
        offset = 0
        while offset < len(data):
            wd, mask, cookie, size = struct.unpack_from('iIII', data, offset)
            offset += 16
            name = os.fsdecode(data[offset:offset + size].split(b'\0', 1)[0])
            offset += size
            directory = watches.get(wd)
            if directory is None:
                continue
            path = directory / name
            if wd == root_watch and mask & 0x40000000 and name.startswith('carr-ci-'):
                child = libc.inotify_add_watch(fd, os.fsencode(path), MASK)
                if child >= 0:
                    watches[child] = path
                else:
                    observer_errors.append({'event': 'watch', 'path': str(path),
                                            'errno': ctypes.get_errno()})
            if name == 'junit.xml' and mask & (0x8 | 0x80):
                try:
                    raw = path.read_bytes()
                    cases = list(ET.fromstring(raw).iter('testcase'))
                    names = {case.attrib.get('classname', '').split('.')[-1]
                             for case in cases}
                    assert len(names) == 1, names
                    output = target / ('junit-' + names.pop() + '.xml')
                    assert not output.exists(), output
                    output.write_bytes(raw)
                    failed = sum(any(case.find(tag) is not None
                                     for tag in ('failure', 'error')) for case in cases)
                    skipped = sum(case.find('skipped') is not None for case in cases)
                    reports.append({'path': str(output), 'bytes': len(raw),
                                    'sha256': hashlib.sha256(raw).hexdigest(),
                                    'cases': len(cases), 'passed': len(cases) - failed - skipped,
                                    'failed': failed, 'skipped': skipped})
                except Exception as error:
                    observer_errors.append({'event': 'copy', 'path': str(path),
                                            'error': repr(error)})


command = [interpreter]
if mode == 'installed':
    command.append('-I')
command += ['-B', 'scripts/ci_check.py']
if mode == 'installed':
    command.append('--installed')
command += ['--jobs', '2', *modules]
environment = os.environ.copy()
environment['TMPDIR'] = str(temporary)
head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=WORKTREE, text=True).strip()
tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=WORKTREE, text=True).strip()
status_before = subprocess.check_output(['git', 'status', '--porcelain'], cwd=WORKTREE, text=True)
bindings = {}
for path in ['carr-library/src/carr_library/audio/clip_consolidation.py',
             'carr-library/scripts/ci_check.py', *['carr-library/' + item for item in modules]]:
    raw = (WORKTREE / path).read_bytes()
    bindings[path] = {'git_blob': subprocess.check_output(['git', 'hash-object', path], cwd=WORKTREE, text=True).strip(),
                      'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
(target / 'command.json').write_text(json.dumps({'command': command, 'cwd': str(PROJECT),
                                                'environment_overrides': {'TMPDIR': str(temporary)},
                                                'head': head, 'tree': tree,
                                                'status_before': status_before, 'bindings': bindings}, indent=2) + '\n')
thread = threading.Thread(target=observe, daemon=True)
thread.start()
started = time.time()
with (target / 'strict.log').open('wb') as log:
    result = subprocess.run(command, cwd=PROJECT, env=environment,
                            stdout=log, stderr=subprocess.STDOUT)
stop.set()
thread.join(timeout=5)
if thread.is_alive():
    raise RuntimeError('JUnit observer did not stop')
os.close(fd)
raw_log = (target / 'strict.log').read_bytes()
record = {'head': head, 'tree': tree, 'exit_code': result.returncode,
          'elapsed_seconds': round(time.time() - started, 3),
          'log': {'path': str(target / 'strict.log'), 'bytes': len(raw_log),
                  'sha256': hashlib.sha256(raw_log).hexdigest()},
          'reports': sorted(reports, key=lambda report: report['path']),
          'observer_errors': observer_errors,
          'status_after': subprocess.check_output(['git', 'status', '--porcelain'], cwd=WORKTREE, text=True)}
(target / 'process.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record, indent=2))
sys.exit(result.returncode)
