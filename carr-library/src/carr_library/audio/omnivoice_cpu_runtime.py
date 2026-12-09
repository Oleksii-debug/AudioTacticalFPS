"""Verify the separately named OmniVoice CPU runtime before executing its Python.

The original Vulkan runtime and voice-profile identities remain separate.
This variant admits only one qualified complete local package and requires
AVX, AVX2 and FMA with operating-system support.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re

from .jobs import checked_directory, file_identity, regular_file, verified_reader
from .model_manifest import ModelManifestError, local_path
from .models import digest

MANIFEST_NAME = 'omnivoice-cpu-runtime.json'
MANIFEST_SHA256 = '6a7f4fc0d635ed75fef4a6ee21eab19fa12fa1928636712c5ae42ac7c942510b'
RUNTIME_ID = digest({'profile': 'omnivoice-cpu-avx2-fma-v1', 'manifest_sha256': MANIFEST_SHA256})
NATIVE = 'Інструменти/OmniVoiceCPUAVX2'
PYTHON = 'runtime/python.exe'
CATALOG = 'Багатомовне ядро/omnivoice_languages.tsv'
LOADER = 'Багатомовне ядро/Runtime/unified_model.py'
MODELS = 'Моделі/GGUF'
MAX_MANIFEST_BYTES = 2 * 1024**2
MAX_FILES = 12000
MAX_BYTES = 2 * 1024**3
MINIMUM_CPU = ('AVX', 'AVX2', 'FMA3')
_SHA = re.compile(r'[a-f0-9]{64}\Z')
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {part + str(i) for part in ('COM', 'LPT') for i in range(1, 10)}


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('OmniVoice CPU verification cancelled.')


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ModelManifestError('The CPU runtime manifest contains a duplicate field.')
        result[name] = value
    return result


def relative_name(value):
    if type(value) is not str or not 1 <= len(value) <= 512:
        raise ModelManifestError('The CPU runtime contains an invalid path.')
    path = PurePosixPath(value)
    if (path.is_absolute() or value != path.as_posix() or '\\' in value
            or not 1 <= len(path.parts) <= 24
            or any(part in ('', '.', '..') or part.rstrip(' .') != part
                   or part.split('.', 1)[0].upper() in _RESERVED
                   or any(ord(c) < 32 or c in ':*?"<>|' for c in part) for part in path.parts)):
        raise ModelManifestError('The CPU runtime contains a noncanonical local path.')
    return path


def read_manifest(raw):
    if (type(raw) is not bytes or not 0 < len(raw) <= MAX_MANIFEST_BYTES
            or sha256(raw).hexdigest() != MANIFEST_SHA256):
        raise ModelManifestError('The qualified OmniVoice CPU runtime manifest changed.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite field.')))
    except (UnicodeError, ValueError) as exc:
        raise ModelManifestError('The CPU runtime manifest is invalid.') from exc
    if (type(value) is not dict or set(value) != {'schema', 'profile', 'minimum_cpu', 'files'}
            or type(value['schema']) is not int or value['schema'] != 1
            or value['profile'] != 'omnivoice-cpu-avx2-fma-v1'
            or value['minimum_cpu'] != list(MINIMUM_CPU)
            or type(value['files']) is not dict or not 1 <= len(value['files']) <= MAX_FILES):
        raise ModelManifestError('The CPU runtime manifest has unsupported fields.')
    seen, total = set(), 0
    for name, row in value['files'].items():
        relative_name(name)
        if name == MANIFEST_NAME or name.casefold() in seen:
            raise ModelManifestError('The CPU runtime contains an aliased manifest or file.')
        seen.add(name.casefold())
        if (type(row) is not dict or set(row) != {'bytes', 'sha256'}
                or type(row['bytes']) is not int or not 0 <= row['bytes'] <= 1024**3
                or type(row['sha256']) is not str or not _SHA.fullmatch(row['sha256'])):
            raise ModelManifestError('The CPU runtime contains an invalid file identity.')
        total += row['bytes']
    if total >= MAX_BYTES or not {PYTHON, CATALOG, LOADER, NATIVE + '/libomnivoice.dll',
                                  NATIVE + '/libc++.dll', NATIVE + '/libunwind.dll',
                                  MODELS + '/omnivoice-base-Q4_K_M.gguf',
                                  MODELS + '/omnivoice-tokenizer-Q4_K_M.gguf'} <= value['files'].keys():
        raise ModelManifestError('The CPU runtime is incomplete or exceeds its byte limit.')
    return value


def selected(root):
    """A present marker never falls back to a legacy runtime if it is invalid."""
    return os.path.lexists(Path(root) / MANIFEST_NAME)


def _independent_file_info(info):
    if info.st_nlink != 1:
        raise ModelManifestError('OmniVoice CPU runtime files must be independent, unlinked files.')
    return info


def _file_names(root, cancelled, expected):
    """Enumerate every ordinary entry without following aliases or reparses."""
    allowed_directories = {parent.as_posix() for name in expected
                           for parent in PurePosixPath(name).parents if parent.as_posix() != '.'}
    found, found_directories, visited, count = set(), set(), set(), 0

    def fail(error):
        raise error

    for parent, directories, filenames in os.walk(root, followlinks=False, onerror=fail):
        _cancel(cancelled)
        parent = checked_directory(Path(parent))
        for name in directories:
            _cancel(cancelled)
            path = checked_directory(parent / name)
            relative = path.relative_to(root).as_posix()
            relative_name(relative)
            key = relative.casefold()
            if key in visited:
                raise ModelManifestError('The CPU runtime contains a directory alias.')
            visited.add(key)
            found_directories.add(relative)
            count += 1
        for name in filenames:
            _cancel(cancelled)
            path = parent / name
            _independent_file_info(regular_file(path))
            relative = path.relative_to(root).as_posix()
            relative_name(relative)
            key = relative.casefold()
            if key in visited:
                raise ModelManifestError('The CPU runtime contains a file alias.')
            visited.add(key)
            found.add(relative)
            count += 1
        if count > 2 * MAX_FILES + 1:
            raise ModelManifestError('The CPU runtime exceeds its entry limit.')
    if found_directories != allowed_directories:
        raise ModelManifestError('The complete OmniVoice CPU runtime directory inventory changed.')
    return found


def _stream_digest(stream, expected, cancelled):
    total, result = 0, sha256()
    stream.seek(0)
    while True:
        _cancel(cancelled)
        block = stream.read(1024**2)
        if not block:
            break
        total += len(block)
        if total > expected['bytes']:
            raise ModelManifestError('An OmniVoice CPU runtime file changed length.')
        result.update(block)
    _cancel(cancelled)
    if total != expected['bytes'] or result.hexdigest() != expected['sha256']:
        raise ModelManifestError('A qualified OmniVoice CPU runtime file changed.')
    stream.seek(0)


@contextmanager
def verified_runtime(root, cancelled=lambda: False, *, interpreter_sha=None):
    """Retain all exact input files through the caller's owned child lifetime."""
    _cancel(cancelled)
    root = checked_directory(local_path(root))
    marker = root / MANIFEST_NAME
    with ExitStack() as held:
        marker_info = _independent_file_info(regular_file(marker))
        if marker_info.st_size > MAX_MANIFEST_BYTES:
            raise ModelManifestError('The CPU runtime manifest exceeds its byte limit.')
        marker_stream = held.enter_context(verified_reader(marker, expected_identity=file_identity(marker_info)))
        _independent_file_info(os.fstat(marker_stream.fileno()))
        raw = marker_stream.read(MAX_MANIFEST_BYTES + 1)
        manifest = read_manifest(raw)
        expected = set(manifest['files']) | {MANIFEST_NAME}
        if _file_names(root, cancelled, expected) != expected:
            raise ModelManifestError('The complete OmniVoice CPU runtime file inventory changed.')
        streams = {}
        for name, pin in sorted(manifest['files'].items()):
            _cancel(cancelled)
            path = local_path(root / name)
            info = _independent_file_info(regular_file(path))
            if info.st_size != pin['bytes']:
                raise ModelManifestError('An OmniVoice CPU runtime file changed length.')
            stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            _independent_file_info(os.fstat(stream.fileno()))
            _stream_digest(stream, pin, cancelled)
            streams[name] = stream
        python_sha = manifest['files'][PYTHON]['sha256']
        if interpreter_sha is not None and python_sha != interpreter_sha:
            raise ModelManifestError('The qualified CPU Python executable changed.')
        _cancel(cancelled)
        yield root, root / PYTHON, python_sha, streams[CATALOG]
        _cancel(cancelled)
        # Retain the same complete inventory on both sides of the owned child.
        if _file_names(root, cancelled, expected) != expected:
            raise ModelManifestError('The CPU runtime inventory changed while in use.')


_CPU_PROBE = r'''
import json
from pathlib import Path
import struct
import sys
if (sys.platform != 'win32' or struct.calcsize('P') != 8 or sys.version_info[:3] != (3, 11, 18)
        or not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode):
    raise RuntimeError('This CPU voice runtime requires its Windows x64 Python 3.11.18.')
root = Path(sys.argv[1]).resolve(strict=True)
if Path(sys.executable).resolve(strict=True) != root / 'python.exe' or Path(sys.prefix).resolve() != root or Path(sys.base_prefix).resolve() != root:
    raise RuntimeError('The selected CPU voice interpreter is not the qualified physical prefix.')
def offline(event, args):
    if event.startswith('socket.') or event in ('os.system', 'subprocess.Popen'):
        raise PermissionError('The CPU capability probe uses local inputs and no subprocesses.')
sys.addaudithook(offline)
import numpy
if numpy.__version__ != '1.26.4' or not Path(numpy.__file__).resolve().is_relative_to(root):
    raise RuntimeError('The selected CPU voice NumPy runtime changed.')
features = {name: bool(numpy.core._multiarray_umath.__cpu_features__.get(name, False))
            for name in ('AVX', 'AVX2', 'FMA3')}
if not all(features.values()):
    raise RuntimeError('This CPU voice package requires AVX2 and FMA with operating-system support.')
print(json.dumps({'python': [3, 11, 18], 'numpy': '1.26.4', 'features': features},
                 sort_keys=True, separators=(',', ':')))
'''


def check_cpu(python, *, run, env, cancelled=lambda: False):
    """Use the already held fixed interpreter, before loading OmniVoice DLLs."""
    _cancel(cancelled)
    env = dict(env, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    raw = run([python, '-I', '-B', '-X', 'utf8', '-c', _CPU_PROBE, python.parent],
              cwd=python.parent, env=env, timeout=30, cancelled=cancelled)
    if type(raw) is not bytes or len(raw) > 4096:
        raise ModelManifestError('The CPU capability observation is invalid.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite field.')))
    except (UnicodeError, ValueError) as exc:
        raise ModelManifestError('The CPU capability observation is invalid.') from exc
    if (type(value) is not dict or set(value) != {'python', 'numpy', 'features'}
            or type(value['python']) is not list or any(type(part) is not int for part in value['python'])
            or value['python'] != [3, 11, 18] or value['numpy'] != '1.26.4'
            or type(value['features']) is not dict or set(value['features']) != set(MINIMUM_CPU)
            or any(value['features'][name] is not True for name in MINIMUM_CPU)):
        raise ModelManifestError('This CPU voice package requires AVX2 and FMA with operating-system support.')
    _cancel(cancelled)
