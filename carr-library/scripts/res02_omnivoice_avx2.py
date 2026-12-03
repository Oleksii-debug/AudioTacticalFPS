#!/usr/bin/env python3
"""Separate AVX2/FMA source derivation and mandatory pre-load qualification."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import prepare_res02_omnivoice_cpu as base
import res02_omnivoice_cpu_affinity as affinity
import res02_omnivoice_cpu_abi as abi
import res02_omnivoice_cpu_pe as pe
for module in (base, affinity, abi, pe):
    if Path(module.__file__).resolve().parent != HERE:
        raise ValueError('The optimized qualification imported another helper origin.')

DATA = HERE.parent / 'packaging/omnivoice-avx2'
CONTRACT = {"schema": 1, "kind": "omnivoice-explicit-avx2-fma-qualification", "variant": "res02-omnivoice-avx2-fma-affinity-v1", "baseline_producer": "681cb9cbe8cd6f577a69ed70f2888e07efa15835", "upstream": {"commit": "a5bd24f6b675335d1c9c0e945793d0de9fabe9a4", "tree": "70180d528ffb2b8d2e6cdadf16faaa97dcd8eeaf"}, "ggml": {"commit": "0d403add5cb6329935290f02462e1072045aacd2", "tree": "f6b4427d4d3051704e2354efcdacbbb5a2633535", "path": "src/ggml-cpu/arch/x86/repack.cpp", "original": {"bytes": 665038, "sha256": "c69735f83caf854172cac78eed2cbc022ef81c077e5f6aca55a49d3404a02331", "git_blob": "af1cebad131d17118c26634faccb9a6e0c08a6f9"}, "derived": {"bytes": 665050, "sha256": "971c5e716189fd945d7a2a74b3a2fa22453461606ecd97801617f633ae5b580b", "git_blob": "e839b8b6144a67627e16fb7eeee027f32ed3d95c"}, "patch": {"bytes": 698, "sha256": "d00f043398a013dfc0511248821c267ea0ebfa0bebd18f3655aa2d20d513a928", "git_blob": "18ffef82dd4955e445619d5a7c54a3a0237f85de"}}, "capability_source": {"bytes": 5034, "sha256": "5ca3fab3fd42492df5ff3a23bf37f73050674cead074928a839b8576e258ca84", "git_blob": "4ed4d935077841640697b7f33c14675915e932d0"}, "enabled_options": ["GGML_AVX", "GGML_AVX2", "GGML_FMA"], "openmp": "OFF", "blas": "OFF", "native_tuning": "OFF", "capability": "All permitted processors: CPUID AVX2/FMA/XSAVE/OSXSAVE/AVX and XCR0 XMM+YMM; before any optimized DLL load.", "application_build_install": "NOT_RUN", "model_inference": "NOT_RUN", "product_profile_admission": "NOT_GRANTED"}
REPLACEMENTS = (
    (b'static inline __m256 __avx_repeat_f32cx8_load(ggml_fp16_t *x) {',
     b'static inline __m256 __avx_repeat_f32cx8_load(const ggml_fp16_t *x) {'),
    (b'static inline __m256 __avx_rearranged_f32cx8_load(ggml_fp16_t *x, __m128i arrangeMask) {',
     b'static inline __m256 __avx_rearranged_f32cx8_load(const ggml_fp16_t *x, __m128i arrangeMask) {'),
)
BASELINE_FLAGS = ('-march=x86_64', '-mtune=x86_64', '-mno-avx', '-mno-avx2',
                  '-mno-fma', '-fno-vectorize', '-fno-slp-vectorize')
LINK_FLAGS = '-Wl,-Brepro,--dynamicbase,--high-entropy-va,--nxcompat,--subsystem,console,--strip-debug'
# SSE3/SSSE3/SSE4.1/SSE4.2 are required too: AVX2 code-generation inherits them.
REQUIRED_LEAF1 = sum(1 << bit for bit in (0, 9, 12, 19, 20, 26, 27, 28))
REQUIRED_LEAF7 = 1 << 5
MAX_CAPABILITY_BYTES = 32 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def observed_bytes(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                git_blob=affinity.git_blob(data))


def checked(path, expected):
    path = affinity.ordinary(path)
    require(path.stat().st_size == expected['bytes'] <= base.MAX_SOURCE_FILE,
            'Fixed derivative input length changed.')
    raw = path.read_bytes()
    require(observed_bytes(raw) == expected, 'Fixed derivative input identity changed.')
    return raw


def definition():
    require(base.read_json(DATA / 'variant.json') == CONTRACT,
            'The explicit AVX2/FMA variant definition changed.')
    checked(DATA / 'capability.c', CONTRACT['capability_source'])
    checked(DATA / 'ggml-const.patch', CONTRACT['ggml']['patch'])
    derive_const(checked(DATA / 'repack-original.cpp', CONTRACT['ggml']['original']))
    original = affinity.definition()
    require(original['upstream_commit'] == CONTRACT['upstream']['commit']
            and original['upstream_tree'] == CONTRACT['upstream']['tree'],
            'The affinity derivative belongs to another upstream.')
    return dict(**CONTRACT, affinity=original)


def derive_const(raw):
    require(observed_bytes(raw) == CONTRACT['ggml']['original'],
            'Only the exact pristine pinned GGML source can be derived.')
    derived = raw
    for before, after in REPLACEMENTS:
        require(derived.count(before) == 1 and derived.count(after) == 0,
                'The two const-parameter sites are not exact and unique.')
        derived = derived.replace(before, after)
    require(observed_bytes(derived) == CONTRACT['ggml']['derived'],
            'The two fixed const edits did not produce the exact derived blob.')
    return derived


def verify_tree(root, original, changes, *, git, ignore_submodules=False):
    root = base.plain(root, directory=True)
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == original['commit']
            and git(root, 'rev-parse', 'HEAD^{tree}').decode().strip() == original['tree'],
            'The independently cloned original Git identity changed.')
    args = ['status', '--porcelain=v1', '--untracked-files=all', '--ignored', '-z']
    if ignore_submodules:
        args.append('--ignore-submodules=all')
    expected_status = b''.join(b' M ' + name.encode('utf-8') + b'\0' for name in sorted(changes))
    require(git(root, *args) == expected_status,
            'Unexpected tracked, ignored or untracked derivative modifications.')
    files, total = {}, 0
    for entry in filter(None, git(root, 'ls-files', '--stage', '-z').split(b'\0')):
        metadata, raw_name = entry.split(b'\t', 1)
        mode, expected, stage = metadata.decode('ascii').split()
        name = raw_name.decode('utf-8')
        require(stage == '0', 'Unmerged derivative entry.')
        if mode == '160000':
            require(ignore_submodules and name == 'ggml'
                    and expected == CONTRACT['ggml']['commit'], 'Changed or extra gitlink.')
            continue
        require(mode in ('100644', '100755') and original['files'].get(name) == expected,
                'Derivative index differs from its admitted pristine inventory.')
        path = affinity.ordinary(root / name)
        size = path.stat().st_size
        total += size
        require(size <= affinity.MAX_SOURCE_FILE and total <= affinity.MAX_TOTAL_SOURCE,
                'The source inventory exceeds its retained bound.')
        hashed = hashlib.sha1(b'blob ' + str(size).encode('ascii') + b'\0')
        with path.open('rb') as reader:
            while part := reader.read(1024**2):
                hashed.update(part)
        actual = hashed.hexdigest()
        require(actual == changes.get(name, expected), 'Changed derivative source bytes: ' + name)
        files[name] = actual
    require(set(files) == set(original['files']), 'Derivative source inventory changed.')
    return dict(commit=original['commit'], tree=original['tree'], files=files, bytes=total)


def verify_source(root, original, ggml_original, *, git):
    definition()
    header = affinity.definition()
    require((original['commit'], original['tree']) ==
            (CONTRACT['upstream']['commit'], CONTRACT['upstream']['tree'])
            and (ggml_original['commit'], ggml_original['tree']) ==
            (CONTRACT['ggml']['commit'], CONTRACT['ggml']['tree']),
            'Use exactly the two pinned upstream repositories.')
    return dict(kind=CONTRACT['kind'], variant=CONTRACT['variant'], definition=definition(),
                upstream=verify_tree(root, original,
                    {header['changed_path']: header['derived_git_blob']},
                    git=git, ignore_submodules=True),
                ggml=verify_tree(Path(root) / 'ggml', ggml_original,
                    {CONTRACT['ggml']['path']: CONTRACT['ggml']['derived']['git_blob']},
                    git=git))


def prepare_source(root, original, ggml_original, *, git):
    definition()
    # This existing check runs before the submodule is modified; its strict
    # original one-file affinity contract remains unchanged.
    affinity.prepare_source(root, original, git=git)
    target = affinity.ordinary(Path(root) / 'ggml' / CONTRACT['ggml']['path'])
    raw = checked(target, CONTRACT['ggml']['original'])
    derived = derive_const(raw)
    temporary = target.with_name('.repack-const-new')
    affinity.write_new(temporary, derived)
    checked(target, CONTRACT['ggml']['original'])
    os.replace(temporary, target)
    return verify_source(root, original, ggml_original, git=git)


def cmake_options():
    options = base.cmake_options()
    for name in CONTRACT['enabled_options']:
        before, after = '-D' + name + '=OFF', '-D' + name + '=ON'
        require(options.count(before) == 1 and after not in options,
                'The fixed baseline configuration no longer admits the explicit delta.')
        options[options.index(before)] = after
    return options


def validate_capabilities(value, *, expected_process_mask=None):
    keys = {'schema', 'kind', 'pid', 'processor_group', 'process_mask', 'system_mask',
            'process_mask_after', 'system_mask_after', 'thread_mask_before',
            'thread_mask_after', 'processors'}
    require(type(value) is dict and set(value) == keys
            and value['schema'] == 1 and type(value['schema']) is int
            and value['kind'] == 'windows-avx2-os-state', 'Wrong native capability receipt.')
    for key in ('pid', 'process_mask', 'system_mask', 'process_mask_after',
                'system_mask_after', 'thread_mask_before', 'thread_mask_after'):
        require(type(value[key]) is int and 0 < value[key] < 2**64,
                'Malformed native CPU observation: ' + key)
    require(type(value['processor_group']) is int and 0 <= value['processor_group'] < 64,
            'Unsupported processor group observation.')
    mask, system = value['process_mask'], value['system_mask']
    require(not mask & ~system and value['process_mask_after'] == mask
            and value['system_mask_after'] == system
            and value['thread_mask_before'] == value['thread_mask_after']
            and not value['thread_mask_before'] & ~mask,
            'Capability observation changed actual affinity.')
    if expected_process_mask is not None:
        require(type(expected_process_mask) is int and expected_process_mask == mask,
                'The capability child did not inspect its actual loading process affinity.')
    rows = value['processors']
    bits = [i for i in range(64) if mask & (1 << i)]
    require(type(rows) is list and len(rows) == len(bits), 'Missing permitted processor observations.')
    for bit, row in zip(bits, rows):
        require(type(row) is dict and set(row) ==
                {'bit', 'maximum_leaf', 'leaf1_ecx', 'leaf7_ebx', 'xgetbv_called', 'xcr0'},
                'Malformed per-processor capability evidence.')
        require(type(row['bit']) is int and row['bit'] == bit
                and type(row['maximum_leaf']) is int and 7 <= row['maximum_leaf'] < 2**32,
                'The CPUID observation is missing or belongs to another processor.')
        for key in ('leaf1_ecx', 'leaf7_ebx'):
            require(type(row[key]) is int and 0 <= row[key] < 2**32, 'Malformed CPUID register.')
        require(row['leaf1_ecx'] & REQUIRED_LEAF1 == REQUIRED_LEAF1
                and row['leaf7_ebx'] & REQUIRED_LEAF7 == REQUIRED_LEAF7,
                'A permitted processor lacks the explicit AVX2/FMA instruction capability.')
        require(row['xgetbv_called'] is True and type(row['xcr0']) is int
                and 0 <= row['xcr0'] < 2**64 and row['xcr0'] & 6 == 6,
                'Windows has not enabled both XMM and YMM state for this processor.')
    return value


def process_affinity():
    require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8, 'Use Windows x64.')
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.argtypes, kernel.GetCurrentProcess.restype = [], W.HANDLE
    kernel.GetProcessAffinityMask.argtypes = [W.HANDLE, C.POINTER(C.c_size_t), C.POINTER(C.c_size_t)]
    kernel.GetProcessAffinityMask.restype = W.BOOL
    process, system = C.c_size_t(), C.c_size_t()
    require(kernel.GetProcessAffinityMask(kernel.GetCurrentProcess(), C.byref(process), C.byref(system)),
            'Cannot observe the actual loading process CPU mask.')
    require(process.value and not process.value & ~system.value, 'Invalid actual CPU affinity.')
    return process.value, system.value


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)


def open_reader(path):
    if sys.platform != 'win32':
        return Path(path).open('rb')
    import msvcrt
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    kernel.CreateFileW.restype = W.HANDLE
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [W.HANDLE], W.BOOL
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0, None)
    if handle == W.HANDLE(-1).value:
        raise C.WinError(C.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    try:
        return os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def held_input(path, expected):
    path = affinity.ordinary(path)
    before = identity(path.stat())
    reader, first = open_reader(path), None
    try:
        require(identity(os.fstat(reader.fileno())) == before
                and before[2] == expected['bytes']
                and hashlib.file_digest(reader, 'sha256').hexdigest() == expected['sha256'],
                'The held native input differs from its admitted bytes.')
        reader.seek(0)
        yield path
    except BaseException as error:
        first = error
    finally:
        try:
            reader.seek(0)
            require(identity(os.fstat(reader.fileno())) == before
                    and identity(affinity.ordinary(path).stat()) == before
                    and hashlib.file_digest(reader, 'sha256').hexdigest() == expected['sha256'],
                    'A held native input changed before complete owner settlement.')
        except BaseException as error:
            first = affinity.retain(first, error, 'Native input readback also failed')
        try:
            reader.close()
        except BaseException as error:
            first = affinity.retain(first, error, 'Native input reader close also failed')
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def file_receipt(path):
    path = affinity.ordinary(path)
    require(0 < path.stat().st_size <= base.MAX_SOURCE_FILE, 'Native input exceeds its byte bound.')
    return dict(bytes=path.stat().st_size, sha256=base.digest(path))


def guarded_native(*, capability_exe, capability_expected, dll, layout_path,
                   mode, commands, environment):
    require(mode in ('abi', 'affinity'), 'Choose the actual ABI or count observation.')
    dll, layout_path = affinity.ordinary(dll), affinity.ordinary(layout_path)
    dll_expected, layout_expected = file_receipt(dll), file_receipt(layout_path)
    require(layout_expected['bytes'] <= 65536, 'ABI layout exceeds the existing bound.')
    before = process_affinity()
    first, result, capability = None, None, None
    with held_input(capability_exe, capability_expected) as guard, \
         held_input(dll, dll_expected), held_input(layout_path, layout_expected):
        try:
            image = pe.inspect_file(guard)
            require(not image['dll'] and image['subsystem'] == 3,
                    'The baseline capability observer is not a console executable.')
            original = commands.run('actual-capability-' + mode, [str(guard)],
                                    cwd=guard.parent, env=environment, timeout=15)
            capability = validate_capabilities(base.read_json(original, MAX_CAPABILITY_BYTES),
                                               expected_process_mask=before[0])
            require(process_affinity() == before, 'Loading affinity changed after the fresh observer.')
            layout = abi.verify_layout(base.read_json(layout_path, 65536))
            # Both functions below can load the optimized DLL. No call is made
            # until this worker's fresh native CPU/OS evidence is admitted.
            if mode == 'abi':
                result = abi.native_check(dll, layout, affinity.CONTRACT['upstream_component_version'])
            else:
                result = affinity.observe_native(dll, layout, expect_affinity=True)
        except BaseException as error:
            first = error
        try:
            require(process_affinity() == before, 'Actual affinity changed during the native observation.')
        except BaseException as error:
            first = affinity.retain(first, error, 'Post-native affinity verification also failed')
        if first is not None:
            raise first.with_traceback(first.__traceback__)
    return dict(schema=1, kind='omnivoice-avx2-guarded-native-observation',
                variant=CONTRACT['variant'], mode=mode, status='GUARDED_NATIVE_PASS',
                capability=capability, capability_binary=capability_expected,
                capability_source=CONTRACT['capability_source'], runtime=dll_expected,
                runtime_after=file_receipt(dll), native=result,
                model_inference='NOT_RUN', product_profile_admission='NOT_GRANTED')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--capability-exe', type=Path, required=True)
    parser.add_argument('--capability-sha256', required=True)
    parser.add_argument('--capability-bytes', type=int, required=True)
    parser.add_argument('--dll', type=Path, required=True)
    parser.add_argument('--layout', type=Path, required=True)
    parser.add_argument('--mode', choices=('abi', 'affinity'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18),
            'Use the fixed Windows controller.')
    require(re.fullmatch('[a-f0-9]{64}', args.capability_sha256)
            and 0 < args.capability_bytes <= 16 * 1024**2, 'Invalid observed capability binary pin.')
    control, product, identities = base.source_admission(args.product, args.control_commit)
    definition()
    output = base.new_directory(args.output, (control, product))
    commands = base.Commands(output, base.load_process_helpers(product), time.monotonic() + 120)
    result = guarded_native(capability_exe=args.capability_exe,
        capability_expected=dict(bytes=args.capability_bytes, sha256=args.capability_sha256),
        dll=args.dll, layout_path=args.layout, mode=args.mode, commands=commands,
        environment=dict(os.environ))
    require(base.verify_repository(control, args.control_commit, paths=base.SOURCE_PATHS) == identities['control']
            and base.verify_repository(product, base.PRODUCT_COMMIT, base.PRODUCT_TREE,
                                       paths=base.SOURCE_PATHS) == identities['product'],
            'Executable sources changed during the guarded native observation.')
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
