"""One explicitly reviewed native child for a separately installed voice worker.

The parent still owns the worker and all descendants through its Windows Job or
POSIX process group. These Python hooks constrain the reviewed calling protocol;
they do not sandbox native libraries, executables, files or network syscalls.
Only standard-library imports are used when this file runs in the private Python.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys

PROTOCOL = 'pockettts-serve-pipe/1'
SETTING = 'native_russian_process'
_KEYS = {'protocol', 'executable', 'config', 'profiles'}
_DENIED = {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
           'socket.sendto', 'urllib.Request', 'os.system', 'os.posix_spawn',
           'os.fork', 'os.forkpty', 'os.exec', 'pty.spawn'}
_ERROR = 'The reviewed voice worker denied an undeclared native child operation.'


def admission(manifest, models, references):
    """Resolve only explicit manifest-relative slots; no installed source import."""
    if SETTING not in manifest.settings:
        return None
    from .model_manifest import ModelManifestError
    selected = manifest.settings[SETTING]
    if (type(selected) is not dict or set(selected) != _KEYS
            or selected['protocol'] != PROTOCOL):
        raise ModelManifestError('Declare the exact reviewed native child protocol and asset slots.')
    executable = manifest.asset(selected['executable'])
    config = manifest.asset(selected['config'])
    profiles = manifest.directory(selected['profiles'])
    if (not executable.is_relative_to(models) or not config.is_relative_to(models)
            or executable.parent != config.parent or not profiles.is_relative_to(references)):
        raise ModelManifestError('The native child assets do not belong to this worker model directory.')
    files = dict(manifest.files)
    return {'protocol': PROTOCOL,
            'executable': {'path': str(executable), 'sha256': files[selected['executable']],
                           'bytes': executable.stat().st_size},
            'config': {'path': str(config), 'sha256': files[selected['config']],
                       'bytes': config.stat().st_size},
            'profiles': str(profiles), 'cwd': str(config.parent)}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate native child admission field.')
        result[key] = value
    return result


def _path(value, *, directory=False):
    if type(value) is not str or not value or len(value) > 32768 or '\x00' in value:
        raise ValueError('Invalid native child path.')
    path = Path(value)
    if (not path.is_absolute() or value.startswith(('\\\\', '//'))
            or '..' in path.parts or any(':' in part for part in path.parts[1:])):
        raise ValueError('Native child paths must be absolute and local.')
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Linked native child paths are unavailable.')
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError('Invalid native child asset type.')
    return path


def _verified(record):
    if (type(record) is not dict or set(record) != {'path', 'sha256', 'bytes'}
            or type(record['sha256']) is not str
            or re.fullmatch('[0-9a-f]{64}', record['sha256']) is None
            or type(record['bytes']) is not int or not 0 < record['bytes'] <= 64 * 1024**3):
        raise ValueError('Invalid native child asset snapshot.')
    path = _path(record['path'])
    before = path.stat()
    # Windows stat() and fstat() can expose different ctime meanings.
    # Compare shared identity across APIs; keep each API's full stamp stable.
    identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    stamp = lambda info: (*identity(info), info.st_ctime_ns)
    if before.st_size != record['bytes']:
        raise ValueError('The native child asset size changed.')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if identity(opened) != identity(before):
            raise ValueError('The native child asset changed before reading.')
        count = 0
        while block := stream.read(1024 * 1024):
            count += len(block)
            if count > record['bytes']:
                raise ValueError('The native child asset exceeded its snapshot.')
            digest.update(block)
        if stamp(os.fstat(stream.fileno())) != stamp(opened):
            raise ValueError('The native child asset changed during reading.')
    if (count != record['bytes'] or digest.hexdigest() != record['sha256']
            or stamp(_path(str(path)).stat()) != stamp(before)):
        raise ValueError('The native child asset differs from its reviewed snapshot.')
    return path


def _decode(raw, worker):
    if type(raw) is not str or not 0 < len(raw.encode('utf-8')) <= 128 * 1024:
        raise ValueError('The native child admission exceeds its byte budget.')
    document = json.loads(raw, object_pairs_hook=_unique,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite admission.')))
    if (type(document) is not dict
            or set(document) != {'protocol', 'executable', 'config', 'profiles', 'cwd'}
            or document['protocol'] != PROTOCOL):
        raise ValueError('Unsupported native child admission.')
    models = worker.parent / 'models'
    references = models / 'voices'
    executable, config = _verified(document['executable']), _verified(document['config'])
    profiles, cwd = _path(document['profiles'], directory=True), _path(document['cwd'], directory=True)
    if (not executable.is_relative_to(models) or not config.is_relative_to(models)
            or executable.parent != cwd or config.parent != cwd
            or not profiles.is_relative_to(references)):
        raise ValueError('The native child paths do not belong to this reviewed worker.')
    return document


def _spellings(path):
    value = str(path)
    # The reviewed Windows worker uses extended local DOS paths. Admit only
    # this exact alternate spelling of a path already checked by _decode().
    # Never normalize arbitrary device, UNC, relative or parent-traversal paths.
    if os.name == 'nt' and re.fullmatch(r'[A-Za-z]:\\.*', value):
        return (value, '\\\\?\\' + value)
    return (value,)


def run(worker, document, arguments):
    """Install the narrow gate before importing separately installed worker code."""
    environment = dict(os.environ)
    expected = [document['executable']['path'], 'serve-pipe', '--config',
                document['config']['path'], '--profiles', document['profiles']]
    expected_cwd = document['cwd']
    commands = [[binary, 'serve-pipe', '--config', config, '--profiles', profiles]
                for binary in _spellings(expected[0])
                for config in _spellings(expected[3])
                for profiles in _spellings(expected[5])]
    working_directories = _spellings(expected_cwd)
    original_popen = subprocess.Popen
    expected_flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name == 'nt' else 0
    launch_started = False
    admitted = False

    def same_call(executable, argv, cwd, env):
        return (type(executable) is str and executable == expected[0]
                and ((type(argv) is str and any(argv == subprocess.list2cmdline(command)
                                               for command in commands))
                     if os.name == 'nt' else
                     (type(argv) in (list, tuple) and list(argv) == expected
                      and all(type(item) is str for item in argv)))
                and cwd is not None and os.fspath(cwd) in working_directories
                and type(env) is dict and env == environment)

    def offline_audit(event, args):
        if event in _DENIED:
            raise PermissionError(_ERROR)
        if event == 'subprocess.Popen':
            if not admitted or len(args) != 4 or not same_call(*args):
                raise PermissionError(_ERROR)

    def reviewed_popen(argv, *positional, **options):
        nonlocal launch_started, admitted
        allowed = {'cwd', 'stdin', 'stdout', 'stderr', 'creationflags', 'env'}
        if (launch_started or positional or set(options) - allowed
                or not {'cwd', 'stdin', 'stdout', 'stderr', 'creationflags'} <= set(options)
                or type(argv) is not list or argv not in commands
                or any(type(item) is not str for item in argv)
                or options['cwd'] is None or os.fspath(options['cwd']) not in working_directories
                or type(options['creationflags']) is not int or options['creationflags'] != expected_flags
                or type(options['stdin']) is not int or options['stdin'] != subprocess.PIPE
                or type(options['stdout']) is not int or options['stdout'] != subprocess.PIPE
                or type(options['stderr']) is not int or options['stderr'] != subprocess.DEVNULL
                or (options.get('env') is not None
                    and (type(options['env']) is not dict or options['env'] != environment))):
            raise PermissionError(_ERROR)
        # Always supply the original sanitized snapshot. An installed import
        # changing os.environ cannot enlarge the child's inherited environment.
        options['env'] = environment.copy()
        # Force the exact executable; Windows audits its quoted command line,
        # while POSIX audits the original argument vector.
        options['executable'] = expected[0]
        _verified(document['executable'])
        _verified(document['config'])
        _path(document['profiles'], directory=True)
        _path(expected_cwd, directory=True)
        launch_started = True
        admitted = True
        try:
            return original_popen(argv, **options)
        finally:
            admitted = False

    sys.addaudithook(offline_audit)
    subprocess.Popen = reviewed_popen
    sys.path.insert(0, str(worker.parent))
    sys.argv = [str(worker), *arguments]
    runpy.run_path(str(worker), run_name='__main__')


def main():
    if len(sys.argv) < 4:
        raise ValueError('Supply the reviewed worker, child admission and worker arguments.')
    worker = _path(sys.argv[1])
    document = _decode(sys.argv[2], worker)
    run(worker, document, sys.argv[3:])


if __name__ == '__main__':
    main()
