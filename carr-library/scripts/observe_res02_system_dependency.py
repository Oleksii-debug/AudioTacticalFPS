"""Observe the fixed failed System32 dependency edge without loading the candidate.

This records a fresh runner's OS metadata. It does not qualify the producer,
execute its DLL, change import acceptance or build anything.
"""
from __future__ import annotations

import argparse
import ctypes as C
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from res02_omnivoice_cpu_pe import inspect_file

TARGET = 'ext-ms-win-security-chambers-l1-1-0.dll'
ORIGINAL = ROOT / 'carr-library/docs/evidence/res02-omnivoice-cpu-source-20261203/fourth-pe-refusal/pe-observation.json'
ORIGINAL_BYTES = 1363
ORIGINAL_SHA256 = '25dac7cb78fd94bea266f55313116682708937e7978ac208b270015e92b34b79'
ORIGINAL_RUN = 47125857571
FAILED_RUN = 47133288457
FAILED_JOB = 144348782146
PARSER_BLOB = 'a39cddb573a60a4a635d11c543240203e66944dd'
MAX_FILES = 256
MAX_EDGES = 4096
MAX_REPORT = 4 * 1024**2
SOURCE_PATHS = (
    'carr-library/scripts/observe_res02_system_dependency.py',
    'carr-library/scripts/res02_omnivoice_cpu_pe.py',
    'carr-library/tests/packaging/test_res02_system_dependency.py',
    ORIGINAL.relative_to(ROOT).as_posix(),
)


def require(value, message):
    if not value:
        raise ValueError(message)


def error_record(error):
    return {'type': type(error).__name__, 'message': str(error),
            'winerror': getattr(error, 'winerror', None),
            'errno': getattr(error, 'errno', None)}


def plain(path):
    path = Path(path)
    value = path.lstat()
    require(stat.S_ISREG(value.st_mode) and not path.is_symlink()
            and not getattr(value, 'st_file_attributes', 0) & 0x400,
            'The observed OS file must be an ordinary non-reparse file.')
    return path.resolve(strict=True)


def admit_seed(raw):
    require(type(raw) is bytes and len(raw) == ORIGINAL_BYTES
            and sha256(raw).hexdigest() == ORIGINAL_SHA256,
            'The retained original PE observation differs from its primary bytes.')
    value = json.loads(raw)
    require(value['name'] == 'libomnivoice.dll' and value['delayed_imports'] == []
            and type(value['imports']) is list and 0 < len(value['imports']) <= 64,
            'The original direct-import inventory is invalid.')
    return value


def import_name(value):
    require(type(value) is str and re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,126}\.dll', value)
            and value != 'libomnivoice.dll',
            'Only ordinary System32 dependency basenames may be observed.')
    return value


def observe_graph(imports, *, resolve_system, inspector=inspect_file, check=lambda: None):
    """Read declarations; never resolve TARGET, and record other unavailable edges."""
    pending, files, edges, matches, attempts = [], {}, [], [], []
    resolved = {}

    def resolve(name, source, kind):
        check()
        name = import_name(name)
        if name == TARGET:
            require(len(edges) < MAX_EDGES, 'The bounded System32 edge inventory is full.')
            # No explicit LoadLibrary call for this name. Normal System32
            # loads may perform internal transitive resolution; it is unobserved.
            edges.append({'source': source, 'name': name, 'kind': kind,
                          'status': 'TARGET_DECLARED_NOT_LOADED'})
            return None
        if name in resolved:
            return resolved[name]
        try:
            path = plain(resolve_system(name))
        except OSError as error:
            attempts.append({'source': source, 'name': name, 'kind': kind,
                             'status': 'RESOLUTION_UNAVAILABLE', 'error': error_record(error)})
            return None
        resolved[name] = path
        attempts.append({'source': source, 'name': name, 'kind': kind,
                         'status': 'SYSTEM32_HOST_RESOLVED', 'path': str(path)})
        return path

    for name in imports:
        path = resolve(name, 'ORIGINAL_DIRECT_IMPORT', 'eager')
        if path is not None:
            pending.append(path)
    while pending:
        check()
        path = plain(pending.pop())
        key = os.path.normcase(str(path))
        if key in files:
            continue
        require(len(files) < MAX_FILES, 'The bounded System32 file inventory is full.')
        image = inspector(path)
        require(type(image) is dict and type(image.get('imports')) is list
                and type(image.get('delayed_imports')) is list,
                'The static OS parser did not return both import tables.')
        files[key] = {'path': str(path), 'image': image}
        kinds = [kind for kind, names in (('eager', image['imports']), ('delay', image['delayed_imports']))
                 if TARGET in names]
        if kinds:
            for kind in kinds:
                matches.append({'parent': str(path), 'kind': kind, 'name': TARGET,
                                'parent_bytes': image['bytes'], 'parent_sha256': image['sha256'],
                                'parent_image': image, 'explicit_target_load_attempted': False})
                resolve(TARGET, str(path), kind)
            # This is an edge observation, not a complete dependency audit.
            # Stop once the exact parent tables answer the bounded question.
            break
        for kind, names in (('eager', image['imports']), ('delay', image['delayed_imports'])):
            for name in names:
                check()
                require(len(edges) < MAX_EDGES, 'The bounded System32 edge inventory is full.')
                target = resolve(name, str(path), kind)
                edges.append({'source': str(path), 'name': name, 'kind': kind,
                              'target': None if target is None else str(target),
                              'status': 'RESOLUTION_UNAVAILABLE' if target is None else 'SYSTEM32_HOST_RESOLVED'})
                if target is not None:
                    pending.append(target)
    for row in files.values():
        check()
        require(inspector(plain(row['path'])) == row['image'],
                'An observed System32 parent changed before the report.')
    check()
    return {'files': list(files.values()), 'edges': edges, 'matches': matches,
            'resolution_attempts': attempts, 'explicit_target_load_attempted': False,
            'candidate_load_attempted': False,
            'complete_product_dependency_admission': False,
            'traversal_stopped_at_first_matching_parent': bool(matches)}


def git(*args):
    return subprocess.run(['git', '-C', str(ROOT), *args], check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15).stdout


def source_identity(expected):
    require(type(expected) is str and re.fullmatch('[0-9a-f]{40}', expected),
            'Supply the exact observation source commit.')
    require(git('rev-parse', 'HEAD').decode('ascii').strip() == expected,
            'The observation checkout is not the fixed control commit.')
    require(not git('status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', 'carr-library/scripts', 'carr-library/tests/packaging',
                    ORIGINAL.relative_to(ROOT).as_posix()),
            'The observed executable source is not clean.')
    rows = {}
    for name in SOURCE_PATHS:
        path = plain(ROOT / name)
        actual = path.read_bytes()
        committed = git('show', expected + ':' + name)
        require(actual == committed, 'An actual source file differs from its committed bytes.')
        blob = __import__('hashlib').sha1(b'blob ' + str(len(actual)).encode() + b'\0' + actual).hexdigest()
        if name.endswith('/res02_omnivoice_cpu_pe.py'):
            require(blob == PARSER_BLOB, 'The reviewed PE parser changed.')
        rows[name] = {'bytes': len(actual), 'sha256': sha256(actual).hexdigest(), 'git_blob': blob}
    return {'commit': expected, 'tree': git('rev-parse', 'HEAD^{tree}').decode('ascii').strip(), 'files': rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            'Use an actual isolated no-bytecode UTF-8 Windows x64 interpreter.')
    before = source_identity(args.control_commit)
    seed = admit_seed(plain(ORIGINAL).read_bytes())
    require(not args.output.exists() and args.output.parent.is_dir(),
            'Use a fresh observation JSON path in an existing owned output directory.')
    deadline = time.monotonic() + 90
    def check():
        if time.monotonic() >= deadline:
            raise TimeoutError('The static System32 observation exceeded 90 seconds.')

    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32.dll', winmode=0x800, use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes, kernel.GetSystemDirectoryW.restype = [W.LPWSTR, W.UINT], W.UINT
    kernel.GetModuleFileNameW.argtypes, kernel.GetModuleFileNameW.restype = [W.HMODULE, W.LPWSTR, W.DWORD], W.DWORD
    buffer = C.create_unicode_buffer(32768)
    count = kernel.GetSystemDirectoryW(buffer, len(buffer))
    require(0 < count < len(buffer), 'Cannot observe the native System32 directory.')
    system = Path(buffer.value).resolve(strict=True)
    held = [kernel]
    def resolve_system(name):
        check()
        import_name(name)
        require(name != TARGET, 'The failed optionality question must remain static.')
        module = C.WinDLL(name, winmode=0x800)
        held.append(module)
        value = C.create_unicode_buffer(32768)
        count = kernel.GetModuleFileNameW(module._handle, value, len(value))
        require(0 < count < len(value), 'Cannot observe the resolved System32 host path.')
        path = plain(value.value)
        require(os.path.normcase(str(path.parent)) == os.path.normcase(str(system)),
                'A system name resolved outside native System32.')
        return path

    first, graph = None, None
    try:
        graph = observe_graph(seed['imports'], resolve_system=resolve_system, check=check)
    except BaseException as error:
        first = error
    after = None
    try:
        after = source_identity(args.control_commit)
        require(after == before, 'Source changed during the static OS observation.')
        admit_seed(plain(ORIGINAL).read_bytes())
    except BaseException as error:
        if first is None:
            first = error
        else:
            first.add_note('Final source observation also failed: ' + repr(error))
    value = {'schema': 'res02-system32-static-edge-observation/1',
        'status': 'FAIL' if first else ('TARGET_OBSERVED' if graph['matches'] else 'TARGET_NOT_OBSERVED'),
        'source_before': before, 'source_after': after,
        'original_seed': {'run': ORIGINAL_RUN, 'bytes': ORIGINAL_BYTES, 'sha256': ORIGINAL_SHA256,
                          'dll_sha256': seed['sha256'], 'imports': seed['imports']},
        'failed_run': FAILED_RUN, 'failed_job': FAILED_JOB, 'target': TARGET,
        'runner': {'python': sys.version, 'executable': sys.executable,
                   'windows': list(sys.getwindowsversion()), 'platform': platform.platform(),
                   'system_directory': str(system), 'observed_utc': datetime.now(timezone.utc).isoformat()},
        'graph': graph, 'system_dll_resolution_invoked': True,
        'candidate_dll_loaded': False, 'candidate_built': False,
        'original_failed_edge_reconstructed': False, 'native_loader_transitive_attempts': 'NOT_OBSERVED',
        'product_abi_qualification': 'NOT_GRANTED',
        'error': None if first is None else error_record(first)}
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True) + '\n').encode('utf-8')
    require(len(raw) <= MAX_REPORT, 'The static OS observation exceeds its retained report bound.')
    stream, publishing = None, None
    try:
        stream = args.output.open('xb')
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        publishing = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                if publishing is None:
                    publishing = error
                else:
                    publishing.add_note('Closing the observation also failed: ' + repr(error))
    try:
        if publishing is not None:
            raise publishing
        print('OMNIVOICE_SYSTEM_EDGE_OBSERVATION ' + raw.decode('utf-8').rstrip('\n'), flush=True)
    except BaseException as error:
        if first is None:
            first = error
        else:
            first.add_note('Retaining the original OS observation also failed: ' + repr(error))
    if first is not None:
        raise first
    return 0 if graph['matches'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
