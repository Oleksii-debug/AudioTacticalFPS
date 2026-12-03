"""Independent native ABI/defaults and resolved PE-dependency observation.

Executed only by the producer's owned Windows child. No model is loaded.
"""
from __future__ import annotations

import argparse
import ctypes as C
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from res02_omnivoice_cpu_pe import inspect_file, require_runtime

PTR = C.c_void_p


class Init(C.Structure):
    _fields_ = [('abi_version', C.c_int), ('model_path', C.c_char_p),
                ('codec_path', C.c_char_p), ('use_fa', C.c_bool),
                ('clamp_fp16', C.c_bool), ('device', C.c_char_p)]


class Audio(C.Structure):
    _fields_ = [('samples', C.POINTER(C.c_float)), ('n_samples', C.c_int),
                ('sample_rate', C.c_int), ('channels', C.c_int)]


class Reference(C.Structure):
    _fields_ = [('ref_codes', C.POINTER(C.c_int32)), ('ref_T', C.c_int),
                ('num_codebooks', C.c_int)]


class Request(C.Structure):
    _fields_ = [
        ('abi_version', C.c_int), ('text', C.c_char_p), ('lang', C.c_char_p),
        ('instruct', C.c_char_p), ('T_override', C.c_int),
        ('chunk_duration_sec', C.c_float), ('chunk_threshold_sec', C.c_float),
        ('denoise', C.c_bool), ('preprocess_prompt', C.c_bool),
        ('mg_num_step', C.c_int), ('mg_guidance_scale', C.c_float),
        ('mg_t_shift', C.c_float), ('mg_layer_penalty_factor', C.c_float),
        ('mg_position_temperature', C.c_float), ('mg_class_temperature', C.c_float),
        ('mg_seed', C.c_uint64), ('ref_audio_tokens', C.POINTER(C.c_int32)),
        ('ref_T', C.c_int), ('ref_audio_24k', C.POINTER(C.c_float)),
        ('ref_n_samples', C.c_int), ('ref_text', C.c_char_p), ('dump_dir', C.c_char_p),
        ('cancel', PTR), ('cancel_user_data', PTR), ('on_chunk', PTR),
        ('on_chunk_user_data', PTR), ('postproc', C.c_bool),
    ]


STRUCTURES = {'ov_init_params': Init, 'ov_audio': Audio,
              'ov_voice_ref': Reference, 'ov_tts_params': Request}


def expected_layout():
    return dict(abi=4, pointer_bytes=C.sizeof(PTR), structures={
        name: dict(size=C.sizeof(kind), alignment=C.alignment(kind),
                   offsets={field: getattr(kind, field).offset for field, _ in kind._fields_})
        for name, kind in STRUCTURES.items()})


def layout_source():
    lines = ['#include "omnivoice.h"', '#include <stdio.h>', '#include <stddef.h>',
             'int main(void) {',
             'printf("{\\"abi\\":%d,\\"pointer_bytes\\":%zu,\\"structures\\":{", OV_ABI_VERSION, sizeof(void *));']
    for index, (name, kind) in enumerate(STRUCTURES.items()):
        prefix = ',' if index else ''
        value = prefix + '"' + name + '":{"size":%zu,"alignment":%zu,"offsets":{'
        lines.append('printf(' + json.dumps(value) +
                     ', sizeof(struct ' + name + '), _Alignof(struct ' + name + '));')
        for field_index, (field, _) in enumerate(kind._fields_):
            value = (',' if field_index else '') + '"' + field + '":%zu'
            lines.append('printf(' + json.dumps(value) + ', offsetof(struct ' + name + ', ' + field + '));')
        lines.append('printf("}}");')
    lines.extend(['printf("}}\\n");', 'return 0;', '}', ''])
    return '\n'.join(lines)


def verify_layout(actual):
    if C.sizeof(PTR) != 8 or actual != expected_layout():
        raise ValueError('Compiled C ABI layout differs from the independent ctypes declaration.')
    return actual


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate native receipt key.')
        result[key] = value
    return result


def _plain(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Native dependency aliases are not accepted.')
    value = path.stat()
    if not path.is_file() or getattr(value, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Native dependency is not an ordinary file.')
    return path.resolve(strict=True)


def _dependency_failure(path, row, source_kind, kind, imported, error):
    """Retain the original failing edge without replacing its exception."""
    try:
        value = dict(schema='res02-native-dependency-failure/1',
            source=str(path), source_kind=source_kind,
            parent_bytes=row.get('bytes'), parent_sha256=row.get('sha256'),
            import_kind=kind, imported=imported,
            error=dict(type=type(error).__name__, message=str(error)[:4096],
                       winerror=getattr(error, 'winerror', None),
                       errno=getattr(error, 'errno', None)))
        print('OMNIVOICE_DEPENDENCY_EDGE_FAILURE ' +
              json.dumps(value, ensure_ascii=True, sort_keys=True), flush=True)
    except BaseException as diagnostic:
        error.add_note('Retaining the original dependency edge also failed: ' + repr(diagnostic))


def dependency_closure(dll, *, resolve_system, inspector=inspect_file):
    """Resolve eager and package-delay edges; observe unused OS delays as declarations.

    Only the caller's resolver can introduce a System32 node. The actual native
    resolver admits the loaded host's ordinary path inside native System32.
    No missing required edge is reclassified; normal loading of the candidate
    and its ABI calls must still succeed after this observation.
    """
    dll = _plain(dll)
    package = {dll.name.lower(): dll}
    package_key = os.path.normcase(str(dll))
    pending, rows, edges, deferred = [dll], {}, [], []
    while pending:
        path = _plain(pending.pop())
        key = os.path.normcase(str(path))
        if key in rows:
            continue
        if len(rows) >= 256:
            raise ValueError('The native dependency graph exceeds its file bound.')
        row = inspector(path)
        source_kind = 'package' if key == package_key else 'system32'
        rows[key] = dict(path=str(path), source_kind=source_kind, **row)
        for kind, names in (('eager', row['imports']), ('delay', row['delayed_imports'])):
            for imported in names:
                if len(edges) + len(deferred) >= 4096:
                    raise ValueError('The native dependency graph exceeds its edge bound.')
                if kind == 'delay' and source_kind == 'system32':
                    # A system module can declare optional OS features that this
                    # runtime never calls. Do not force their initialization.
                    deferred.append(dict(source=str(path), name=imported,
                        parent_bytes=row.get('bytes'), parent_sha256=row.get('sha256'),
                        kind=kind, status='SYSTEM32_DELAY_DECLARED_NOT_EXPLICITLY_LOADED'))
                    continue
                try:
                    target = package.get(imported) or _plain(resolve_system(imported))
                except BaseException as error:
                    _dependency_failure(path, row, source_kind, kind, imported, error)
                    raise
                edges.append(dict(source=str(path), name=imported, target=str(target), kind=kind))
                pending.append(target)
    return dict(files=list(rows.values()), edges=edges,
                system_delay_declarations=deferred,
                native_loader_transitive_attempts='NOT_OBSERVED')


def native_check(dll, layout, expected_version):
    if sys.platform != 'win32' or C.sizeof(PTR) != 8:
        raise RuntimeError('Actual native ABI observation requires Windows x64.')
    from ctypes import wintypes as W
    dll = _plain(dll)
    verify_layout(layout)
    before = require_runtime(inspect_file(dll, exports=True))
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [W.LPWSTR, W.UINT]
    kernel.GetSystemDirectoryW.restype = W.UINT
    kernel.GetModuleFileNameW.argtypes = [W.HMODULE, W.LPWSTR, W.DWORD]
    kernel.GetModuleFileNameW.restype = W.DWORD
    buffer = C.create_unicode_buffer(32768)
    count = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < count < len(buffer):
        raise OSError(C.get_last_error(), 'Cannot identify the native system directory.')
    system = Path(buffer.value).resolve(strict=True)
    held = []

    def resolve_system(name):
        module = C.WinDLL(name, winmode=0x800)
        held.append(module)
        value = C.create_unicode_buffer(32768)
        length = kernel.GetModuleFileNameW(module._handle, value, len(value))
        if not 0 < length < len(value):
            raise OSError(C.get_last_error(), 'Cannot identify the resolved system DLL.')
        path = _plain(value.value)
        if os.path.normcase(str(path.parent)) != os.path.normcase(str(system)):
            raise ValueError('A dependency resolved outside the native System32 directory.')
        return path

    closure = dependency_closure(dll, resolve_system=resolve_system)
    library = C.CDLL(str(dll), winmode=0x900)
    held.append(library)
    library.ov_version.argtypes, library.ov_version.restype = [], C.c_char_p
    version = library.ov_version()
    if not version or version.decode('ascii') != expected_version:
        raise ValueError('The compiled runtime reports another exact source revision.')
    library.ov_init_default_params.argtypes = [C.POINTER(Init)]
    library.ov_init_default_params.restype = None
    library.ov_tts_default_params.argtypes = [C.POINTER(Request)]
    library.ov_tts_default_params.restype = None

    def guarded(kind, call):
        class Guarded(C.Structure):
            _fields_ = [('value', kind), ('guard', C.c_ubyte * 32)]
        box = Guarded()
        for index in range(32):
            box.guard[index] = 0xa5
        call(C.byref(box.value))
        if bytes(box.guard) != b'\xa5' * 32:
            raise ValueError('The native defaults wrote beyond the compiled structure.')
        return box

    init = guarded(Init, library.ov_init_default_params)
    request = guarded(Request, library.ov_tts_default_params)
    if (init.value.abi_version != 4 or init.value.model_path or init.value.codec_path
            or not init.value.use_fa or init.value.clamp_fp16 or init.value.device
            or request.value.abi_version != 4 or request.value.mg_seed != 42
            or request.value.mg_num_step != 32 or request.value.mg_guidance_scale != 2.0
            or not request.value.postproc):
        raise ValueError('Actual native defaults do not match the pinned ABI4 source.')
    for field in ('text', 'lang', 'instruct', 'ref_audio_tokens', 'ref_audio_24k',
                  'ref_text', 'dump_dir', 'cancel', 'cancel_user_data', 'on_chunk',
                  'on_chunk_user_data'):
        if getattr(request.value, field):
            raise ValueError('Actual native defaults contain an unexpected pointer.')
    library.ov_audio_free.argtypes, library.ov_audio_free.restype = [C.POINTER(Audio)], None
    library.ov_voice_ref_free.argtypes, library.ov_voice_ref_free.restype = [C.POINTER(Reference)], None
    audio, reference = Audio(), Reference()
    library.ov_audio_free(C.byref(audio))
    library.ov_voice_ref_free(C.byref(reference))
    for row in closure['files']:
        after = inspect_file(row['path'])
        if after['sha256'] != row['sha256']:
            raise ValueError('A resolved native dependency changed during ABI observation.')
    after = require_runtime(inspect_file(dll, exports=True))
    if before != after:
        raise ValueError('The runtime changed during native ABI observation.')
    return dict(schema=1, result='NATIVE_ABI_PASS', pid=os.getpid(), python=sys.executable,
                version=version.decode('ascii'), layout=layout, runtime=after,
                dependency_closure=closure, model_inference='NOT_RUN',
                product_profile_admission='NOT_RUN', listening='NOT_RUN')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll', type=Path, required=True)
    parser.add_argument('--layout', type=Path, required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args(argv)
    if not sys.flags.isolated or not sys.dont_write_bytecode or sys.flags.utf8_mode != 1:
        parser.error('Use the isolated, no-bytecode, explicit UTF-8 controller.')
    raw = args.layout.read_bytes()
    if len(raw) > 65536:
        raise ValueError('Compiled layout receipt exceeds its byte bound.')
    layout = json.loads(raw, object_pairs_hook=_unique)
    print(json.dumps(native_check(args.dll, layout, args.version), ensure_ascii=True, sort_keys=True))


if __name__ == '__main__':
    main()
