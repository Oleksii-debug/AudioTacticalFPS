"""Exact-source Windows affinity derivative and a model-free native witness.

The original upstream checkout is never modified. Only each independently
owned build clone receives the one fixed header. The native witness observes
configured GGML threads; it performs no model inference or product admission.
"""
from __future__ import annotations

import argparse
import ctypes as C
from hashlib import sha1, sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import res02_omnivoice_cpu_abi as _abi
for _sibling in ('res02_omnivoice_cpu_abi', 'res02_omnivoice_cpu_pe'):
    if Path(sys.modules[_sibling].__file__).resolve() != HERE / (_sibling + '.py'):
        raise ValueError('The native witness must use its exact admitted sibling helpers.')
DATA = HERE.parent / 'packaging/omnivoice-cpu/affinity'
CONTRACT = {
    "schema": 1,
    "kind": "omnivoice-cpu-affinity-derivative",
    "variant": "windows-process-affinity-v1",
    "upstream_commit": "a5bd24f6b675335d1c9c0e945793d0de9fabe9a4",
    "upstream_tree": "70180d528ffb2b8d2e6cdadf16faaa97dcd8eeaf",
    "upstream_component_version": "a5bd24f6b675 (2026-11-13)",
    "changed_path": "src/backend.h",
    "original_git_blob": "2b7dcc0148fed4902ae7cd9c30d6d2c96ba4246c",
    "original": {
        "bytes": 6892,
        "sha256": "dab81824fe530bd6c1408af1c09a38e98daf9ed2e0224cb72ce2fbc587ac20f0"
    },
    "derived": {
        "bytes": 7973,
        "sha256": "8225af7d865729ea1e3f8a3ab2a53a4e6b674c415d057fd02bf9840845136787"
    },
    "patch": {
        "bytes": 8374,
        "sha256": "1627acc45f5eedc10176bf974baf14b9d3ebb5be8f5c23d1b5e6a551abc1d938"
    },
    "scope": "Cap existing CPU heuristic to observed Windows process-affinity bits; fail if unavailable; no ABI or non-Windows scheduling change"
}
MAX_SOURCE_FILE = 128 * 1024**2
MAX_TOTAL_SOURCE = 512 * 1024**2
MAX_MESSAGES = 64
MAX_MESSAGE_BYTES = 4096
# Failed native disarm leaves ownership uncertain. Keep both live until this
# dedicated owned child exits; no later count or runtime admission is possible.
_RETAINED_LOG_CALLBACKS = []


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, later, label):
    if first is None:
        return later
    first.add_note(label + ': ' + repr(later))
    return first


def ordinary(path):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path,
            'Use exact absolute source paths without aliases.')
    for entry in (path, *path.parents):
        info = entry.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'Source aliases/reparse points are not admitted.')
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            'Use an independently owned ordinary source file.')
    return path


def git_blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def checked(path, row):
    path = ordinary(path)
    require(path.stat().st_size == row['bytes'] and 0 < row['bytes'] <= 128 * 1024,
            'The fixed derivative source length changed.')
    raw = path.read_bytes()
    require(len(raw) == row['bytes'] and sha256(raw).hexdigest() == row['sha256'],
            'The fixed derivative source bytes changed.')
    return raw


def definition():
    original = checked(DATA / 'backend-original.h', CONTRACT['original'])
    derived = checked(DATA / 'backend-affinity.h', CONTRACT['derived'])
    checked(DATA / 'backend-affinity.patch', CONTRACT['patch'])
    require(git_blob(original) == CONTRACT['original_git_blob'],
            'The derivative original is not the pinned upstream header.')
    return {**CONTRACT, 'derived_git_blob': git_blob(derived)}


def write_new(path, raw):
    primary, stream = None, Path(path).open('xb')
    try:
        require(stream.write(raw) == len(raw), 'Incomplete derivative source write.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.close()
        except BaseException as error:
            primary = retain(primary, error, 'Derivative source close also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def verify_source(root, original, *, git):
    """Admit exactly one fixed modified blob; every other tracked byte is checked."""
    root = Path(root)
    contract = definition()
    require(original['commit'] == contract['upstream_commit']
            and original['tree'] == contract['upstream_tree']
            and original['files'].get(contract['changed_path']) == contract['original_git_blob'],
            'The derivative does not start from the exact admitted upstream source.')
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == original['commit']
            and git(root, 'rev-parse', 'HEAD^{tree}').decode().strip() == original['tree'],
            'The derivative upstream Git identity changed.')
    require(git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored', '-z')
            == b' M src/backend.h\0',
            'The derivative must have only its one fixed unstaged source modification.')
    files, total = {}, 0
    for item in filter(None, git(root, 'ls-files', '--stage', '-z').split(b'\0')):
        metadata, raw_name = item.split(b'\t', 1)
        mode, expected, stage = metadata.decode('ascii').split()
        name = raw_name.decode('utf-8')
        require(stage == '0', 'Unmerged derivative source entry.')
        if mode == '160000':
            require(name == 'ggml' and expected == '0d403add5cb6329935290f02462e1072045aacd2',
                    'The derivative GGML gitlink changed.')
            continue
        require(mode in ('100644', '100755')
                and original['files'].get(name) == expected,
                'The derivative index differs from its admitted original inventory.')
        path = ordinary(root / name)
        count = path.stat().st_size
        total += count
        require(count <= MAX_SOURCE_FILE and total <= MAX_TOTAL_SOURCE,
                'The derivative source exceeds its original bounded scope.')
        hashed = sha1(b'blob ' + str(count).encode('ascii') + b'\0')
        with path.open('rb') as stream:
            while part := stream.read(1024**2):
                hashed.update(part)
        actual = hashed.hexdigest()
        wanted = contract['derived_git_blob'] if name == contract['changed_path'] else expected
        require(actual == wanted, 'Unexpected derivative source bytes: ' + name)
        files[name] = actual
    require(set(files) == set(original['files']), 'The derivative source inventory changed.')
    return dict(kind=contract['kind'], variant=contract['variant'],
                upstream_commit=original['commit'], upstream_tree=original['tree'],
                definition=contract, files=files, bytes=total)


def prepare_source(root, original, *, git):
    contract = definition()
    require(original['commit'] == contract['upstream_commit']
            and original['tree'] == contract['upstream_tree'],
            'Use only the fixed upstream source for this derivative.')
    target = ordinary(Path(root) / contract['changed_path'])
    require(git_blob(checked(target, contract['original'])) == contract['original_git_blob'],
            'The owned build-clone header differs from pristine upstream.')
    temporary = target.with_name('.backend-affinity-new')
    write_new(temporary, checked(DATA / 'backend-affinity.h', contract['derived']))
    require(git_blob(checked(target, contract['original'])) == contract['original_git_blob'],
            'The original build-clone header changed before replacement.')
    os.replace(temporary, target)
    return verify_source(root, original, git=git)


def expected_count(logical_processors, process_mask):
    require(type(logical_processors) is int and 1 <= logical_processors <= 64
            and type(process_mask) is int and 0 < process_mask < 2**64,
            'Require actual bounded native processor observations.')
    return min(max(1, logical_processors // 2), process_mask.bit_count())


def configured_count(messages):
    require(type(messages) is list and 1 <= len(messages) <= MAX_MESSAGES,
            'Require bounded actual native log observations.')
    matches = []
    for row in messages:
        require(type(row) is dict and set(row) == {'level', 'text'}
                and type(row['level']) is int and row['level'] in (0, 1, 2, 3)
                and type(row['text']) is str
                and len(row['text'].encode('utf-8')) <= MAX_MESSAGE_BYTES,
                'Malformed native log observation.')
        match = re.fullmatch(r'\[Load\] LM backend: CPU \(CPU threads: ([1-9][0-9]*)\)', row['text'])
        if match:
            matches.append(int(match.group(1)))
    require(len(matches) == 1 and matches[0] <= 64,
            'Require exactly one actual CPU backend thread-count log.')
    return matches[0]


def observe_native(dll, layout, *, expect_affinity):
    require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8
            and sys.version_info[:3] == (3, 11, 18), 'Use the fixed Windows x64 controller.')
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            'Use -I -B -X utf8 for native observation.')
    require(type(expect_affinity) is bool, 'Select the observation contract explicitly.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'The application must remain uninstalled.')
    from ctypes import wintypes as W
    Init, native_check = _abi.Init, _abi.native_check
    dll = ordinary(dll)
    require(0 < dll.stat().st_size <= 128 * 1024**2, 'Native runtime exceeds its existing byte bound.')
    before = dict(bytes=dll.stat().st_size, sha256=sha256(dll.read_bytes()).hexdigest())
    abi = native_check(dll, layout, CONTRACT['upstream_component_version'])
    library = C.CDLL(str(dll), winmode=0x900)
    library.ov_init_default_params.argtypes, library.ov_init_default_params.restype = [C.POINTER(Init)], None
    library.ov_init.argtypes, library.ov_init.restype = [C.POINTER(Init)], C.c_void_p
    library.ov_free.argtypes, library.ov_free.restype = [C.c_void_p], None
    library.ov_log_set.argtypes, library.ov_log_set.restype = [C.c_void_p, C.c_void_p], None
    library.ov_last_error.argtypes, library.ov_last_error.restype = [], C.c_char_p
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.argtypes, kernel.GetCurrentProcess.restype = [], W.HANDLE
    kernel.GetProcessAffinityMask.argtypes = [W.HANDLE, C.POINTER(C.c_size_t), C.POINTER(C.c_size_t)]
    kernel.GetProcessAffinityMask.restype = W.BOOL
    kernel.SetProcessAffinityMask.argtypes, kernel.SetProcessAffinityMask.restype = [W.HANDLE, C.c_size_t], W.BOOL
    class SystemInfo(C.Structure):
        _fields_ = [('architecture', W.WORD), ('reserved', W.WORD), ('page_size', W.DWORD),
                    ('minimum', C.c_void_p), ('maximum', C.c_void_p),
                    ('active_mask', C.c_size_t), ('logical_processors', W.DWORD),
                    ('processor_type', W.DWORD), ('allocation_granularity', W.DWORD),
                    ('processor_level', W.WORD), ('processor_revision', W.WORD)]
    kernel.GetSystemInfo.argtypes, kernel.GetSystemInfo.restype = [C.POINTER(SystemInfo)], None
    info, permitted, system = SystemInfo(), C.c_size_t(), C.c_size_t()
    kernel.GetSystemInfo(C.byref(info))
    process = kernel.GetCurrentProcess()
    require(kernel.GetProcessAffinityMask(process, C.byref(permitted), C.byref(system))
            and permitted.value > 0 and permitted.value & ~system.value == 0
            and 1 <= info.logical_processors <= 64,
            'Cannot observe the native process CPU allowance.')
    original_mask = permitted.value
    missing = dll.parent / 'absent-affinity-observer-model.gguf'
    require(not os.path.lexists(missing), 'The model-free observer path must not exist.')
    messages, callback_errors, callback_lock = [], [], threading.Lock()
    LOG = C.CFUNCTYPE(None, C.c_int, C.c_char_p, C.c_void_p)
    def receive(level, message, unused):
        with callback_lock:
            try:
                require(type(message) is bytes and len(message) <= MAX_MESSAGE_BYTES
                        and len(messages) < MAX_MESSAGES, 'Native log observation exceeds its bound.')
                messages.append(dict(level=level, text=message.decode('utf-8', 'strict')))
            except BaseException as error:
                if not callback_errors:
                    callback_errors.append(error)
    callback = LOG(receive)
    primary, handoff_attempted, observations = None, False, []
    try:
        handoff_attempted = True
        library.ov_log_set(C.cast(callback, C.c_void_p), None)
        for selected in dict.fromkeys((original_mask & -original_mask, original_mask)):
            require(kernel.SetProcessAffinityMask(process, selected),
                    'Cannot select an admitted native CPU mask.')
            current, current_system = C.c_size_t(), C.c_size_t()
            require(kernel.GetProcessAffinityMask(process, C.byref(current), C.byref(current_system))
                    and current.value == selected and selected & ~original_mask == 0,
                    'The actual native CPU mask differs from the selected subset.')
            with callback_lock:
                messages.clear()
                callback_errors.clear()
            params = Init()
            library.ov_init_default_params(C.byref(params))
            params.model_path = str(missing).encode('utf-8')
            params.device = b'CPU'
            native, call_error = None, None
            try:
                native = library.ov_init(C.byref(params))
                if callback_errors:
                    raise callback_errors[0]
                error = library.ov_last_error()
                require(native is None and error and len(error) <= MAX_MESSAGE_BYTES,
                        'The model-free initialization must refuse its absent model.')
                detail = error.decode('utf-8', 'strict')
                require(missing.name in detail and 'pipeline_tts_load failed' in detail
                        and not os.path.lexists(missing),
                        'Initialization did not reach the expected missing-model refusal.')
                count = configured_count(messages)
                expected = expected_count(int(info.logical_processors), selected)
                if expect_affinity:
                    require(count == expected, 'Native GGML threads exceed the admitted affinity contract.')
                observations.append(dict(process_mask=selected, permitted_cpu_count=selected.bit_count(),
                    logical_processors=int(info.logical_processors), configured_ggml_threads=count,
                    expected_affinity_threads=expected, initialization_return='NULL',
                    expected_missing_model_error=detail, messages=list(messages)))
            except BaseException as error:
                call_error = error
            finally:
                if native is not None:
                    try:
                        library.ov_free(native)
                    except BaseException as error:
                        call_error = retain(call_error, error, 'Unexpected native context cleanup also failed')
            if call_error is not None:
                raise call_error.with_traceback(call_error.__traceback__)
    except BaseException as error:
        primary = error
    finally:
        if handoff_attempted:
            try:
                library.ov_log_set(None, None)
            except BaseException as error:
                _RETAINED_LOG_CALLBACKS.append((library, callback))
                primary = retain(primary, error, 'Native log callback release also failed; ownership retained until process exit')
        try:
            require(kernel.SetProcessAffinityMask(process, original_mask),
                    'Cannot restore the original native CPU mask.')
            restored, restored_system = C.c_size_t(), C.c_size_t()
            require(kernel.GetProcessAffinityMask(process, C.byref(restored), C.byref(restored_system))
                    and restored.value == original_mask, 'Native CPU mask restoration differs.')
        except BaseException as error:
            primary = retain(primary, error, 'Native CPU mask restoration also failed')
    try:
        after = dict(bytes=dll.stat().st_size, sha256=sha256(dll.read_bytes()).hexdigest())
        require(after == before and not os.path.lexists(missing),
                'The native input or absent model boundary changed.')
    except BaseException as error:
        primary = retain(primary, error, 'Native count input verification also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return dict(schema=1, kind='omnivoice-native-configured-cpu-count',
                status='AFFINITY_CONTRACT_PASS' if expect_affinity else 'ORIGINAL_COUNT_OBSERVED',
                runtime=before, runtime_after=after, native_abi=abi,
                original_process_mask=original_mask, restored_process_mask=original_mask,
                observations=observations, model_input='ABSENT', model_inference='NOT_RUN',
                active_worker_thread_count='NOT_OBSERVED',
                application_build_install='NOT_RUN', product_runtime_admission='NOT_GRANTED')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll', type=Path, required=True)
    parser.add_argument('--layout', type=Path, required=True)
    parser.add_argument('--expect-affinity', action='store_true')
    args = parser.parse_args(argv)
    layout_path = ordinary(args.layout)
    require(0 < layout_path.stat().st_size <= 65536, 'The ABI layout exceeds its fixed byte bound.')
    layout = json.loads(layout_path.read_text(encoding='utf-8'))
    result = observe_native(args.dll, layout, expect_affinity=args.expect_affinity)
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
