"""Bounded PE import/export observation for a separate third-party CPU runtime.

This does not change the application's launcher inspector or runtime admission.
It never executes the inspected file and does not claim Authenticode acceptance.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re
import struct

MAX_PE = 128 * 1024**2
EXPECTED_EXPORTS = frozenset((
    'ov_version', 'ov_last_error', 'ov_audio_free', 'ov_init_default_params',
    'ov_init', 'ov_free', 'ov_log_set', 'ov_tts_default_params', 'ov_synthesize',
    'ov_duration_sec_to_tokens', 'ov_num_codebooks', 'ov_n_languages',
    'ov_language_id', 'ov_language_name', 'ov_extract_voice_ref', 'ov_voice_ref_free',
))
_DLL_NAME = re.compile(r'[a-zA-Z0-9_.+-]+\.dll\Z', re.IGNORECASE)


def inspect_file(path, *, exports=False):
    path = Path(path)
    with path.open('rb') as stream:
        raw = stream.read(MAX_PE + 1)
    return inspect_bytes(raw, path.name, exports=exports)


def inspect_bytes(raw, name='image.dll', *, exports=False):
    if type(raw) is not bytes or not 64 <= len(raw) <= MAX_PE or raw[:2] != b'MZ':
        raise ValueError('Expected a bounded native PE image.')

    def unpack(fmt, offset):
        size = struct.calcsize(fmt)
        if type(offset) is not int or offset < 0 or offset + size > len(raw):
            raise ValueError('Truncated PE structure.')
        return struct.unpack_from(fmt, raw, offset)

    pe = unpack('<I', 0x3c)[0]
    if pe < 64 or raw[pe:pe + 4] != b'PE\0\0':
        raise ValueError('Invalid PE signature.')
    machine, sections, timestamp, _, _, optional_size, characteristics = unpack('<HHIIIHH', pe + 4)
    optional = pe + 24
    if machine != 0x8664 or not 1 <= sections <= 96 or optional_size < 112:
        raise ValueError('Expected a bounded x64 PE32+ image.')
    if unpack('<H', optional)[0] != 0x20b:
        raise ValueError('Expected PE32+ optional headers.')
    headers = unpack('<I', optional + 60)[0]
    subsystem, dll_flags = unpack('<HH', optional + 68)
    directories = unpack('<I', optional + 108)[0]
    table_end = optional + optional_size + 40 * sections
    if (not table_end <= headers <= len(raw) or not 14 <= directories <= 16
            or optional_size < 112 + 8 * directories):
        raise ValueError('Invalid PE header dimensions.')
    rows = []
    for index in range(sections):
        offset = optional + optional_size + 40 * index
        virtual_size, rva, size, file_offset = unpack('<IIII', offset + 8)
        flags = unpack('<I', offset + 36)[0]
        extent = max(virtual_size, size)
        if (not extent or rva < headers or rva + extent > 2**32
                or (size and (file_offset < headers or file_offset + size > len(raw)))):
            raise ValueError('PE section is outside the image.')
        for previous in rows:
            prva, pextent, pfile, psize, _ = previous
            if ((rva < prva + pextent and prva < rva + extent)
                    or (size and psize and file_offset < pfile + psize and pfile < file_offset + size)):
                raise ValueError('Overlapping PE sections.')
        rows.append((rva, extent, file_offset, size, flags))

    def physical(rva, count):
        if not rva or count <= 0 or rva + count > 2**32:
            raise ValueError('Invalid PE virtual range.')
        if rva < headers and rva + count <= headers:
            return rva
        for address, _, offset, size, _ in rows:
            if address <= rva and rva - address + count <= size:
                return offset + rva - address
        raise ValueError('PE virtual range has no complete file bytes.')

    def text_at(rva, maximum=256):
        value = bytearray()
        for index in range(maximum):
            value.append(raw[physical(rva + index, 1)])
            if value[-1] == 0:
                try:
                    return value[:-1].decode('ascii')
                except UnicodeError as error:
                    raise ValueError('Non-ASCII PE name.') from error
        raise ValueError('Unterminated PE name.')

    def directory(index):
        rva, count = unpack('<II', optional + 112 + index * 8)
        if bool(rva) != bool(count):
            raise ValueError('Incomplete PE data directory.')
        return rva, count

    imports = []
    delayed = []
    for index, width, destination in ((1, 20, imports), (13, 32, delayed)):
        rva, count = directory(index)
        if not rva:
            continue
        start = physical(rva, count)
        for item in range(min(1025, count // width)):
            values = unpack('<' + 'I' * (width // 4), start + item * width)
            if not any(values):
                break
            if index == 13:
                if values[0] != 1:
                    raise ValueError('Only RVA-based delay imports are accepted.')
                name_rva = values[1]
            else:
                name_rva = values[3]
            imported = text_at(name_rva)
            if not _DLL_NAME.fullmatch(imported):
                raise ValueError('The PE import is not a plain DLL basename.')
            destination.append(imported.lower())
        else:
            raise ValueError('Missing PE import terminator or excessive imports.')
        if len(destination) != len(set(destination)):
            raise ValueError('Duplicate PE import names.')

    named_exports = {}
    ordinal_only = 0
    if exports:
        rva, count = directory(0)
        if not rva or count < 40:
            raise ValueError('The shared runtime has no complete export table.')
        start = physical(rva, 40)
        _, _, _, _, _, base, function_count, name_count, functions_rva, names_rva, ordinals_rva = unpack(
            '<IIHHIIIIIII', start)
        if not 1 <= name_count <= function_count <= 4096:
            raise ValueError('Invalid export table dimensions.')
        functions = physical(functions_rva, 4 * function_count)
        names = physical(names_rva, 4 * name_count)
        ordinals = physical(ordinals_rva, 2 * name_count)
        used = set()
        for index in range(name_count):
            exported = text_at(unpack('<I', names + index * 4)[0])
            ordinal = unpack('<H', ordinals + index * 2)[0]
            if (not exported or exported in named_exports or ordinal >= function_count
                    or ordinal in used):
                raise ValueError('Ambiguous PE export.')
            target = unpack('<I', functions + ordinal * 4)[0]
            if not target or rva <= target < rva + count:
                raise ValueError('Forwarded or absent runtime exports are not accepted.')
            physical(target, 1)
            if not any(address <= target < address + extent and flags & 0x20000000
                       for address, extent, _, _, flags in rows):
                raise ValueError('Runtime export does not point to executable code.')
            named_exports[exported] = base + ordinal
            used.add(ordinal)
        ordinal_only = sum(bool(unpack('<I', functions + index * 4)[0]) and index not in used
                           for index in range(function_count))
    return dict(schema=1, name=name, bytes=len(raw), sha256=sha256(raw).hexdigest(),
                machine='x86_64', pe32_plus=True, dll=bool(characteristics & 0x2000),
                timestamp=timestamp, subsystem=subsystem, dll_characteristics=dll_flags,
                imports=imports, delayed_imports=delayed,
                exports=named_exports, ordinal_only_exports=ordinal_only)


def require_runtime(image):
    if (image['dll'] is not True or image['subsystem'] != 3
            or image['dll_characteristics'] & 0x160 != 0x160
            or image['delayed_imports'] or image['ordinal_only_exports']
            or set(image['exports']) != EXPECTED_EXPORTS):
        raise ValueError('The built runtime does not have the reviewed x64 DLL/ABI export contract.')
    return image
