"""Read-only evidence for exact NumPy/OpenBLAS Windows wheels. No extraction/import."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import stat
import struct
import zipfile

NUMPY = '1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147'
BLAS = '4958b7fb8dcc5b8312652764acc762f42e7f1cc7269fe5a561b0635ffd1a8601'
RECEIPT = '181222a9ef9a9ca97b574bc804ce7cf5644a54372f02ab45ffa4683469d1c734'
MAX_WHEEL = 32 * 1024 * 1024
MAX_ENTRY = 64 * 1024 * 1024
MAX_NOTICE = 256 * 1024


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, expected, limit):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or digest(raw) != expected:
        raise ValueError('input identity differs: ' + Path(path).name)
    return raw


def inventory(archive):
    entries = archive.infolist()
    if len(entries) > 10000:
        raise ValueError('too many wheel entries')
    found = {}
    for member in entries:
        name = member.filename
        parts = name.rstrip('/').split('/')
        if (member.orig_filename != name or '\\' in name or ':' in name or
                any(not p or p in ('.', '..') or p != p.rstrip(' .') for p in parts)):
            raise ValueError('invalid member path')
        key = '/'.join(parts).casefold()
        if key in found:
            raise ValueError('duplicate or ambiguous wheel member')
        found[key] = member
    return found


def member_bytes(archive, member, limit):
    kind = stat.S_IFMT(member.external_attr >> 16)
    if (member.is_dir() or member.external_attr & 0x10 or member.flag_bits & 1
            or kind not in (0, stat.S_IFREG) or not 0 < member.file_size <= limit):
        raise ValueError('invalid wheel member: ' + member.filename)
    with archive.open(member) as stream:
        raw = stream.read(limit + 1)
    if len(raw) != member.file_size:
        raise ValueError('incomplete wheel member')
    return raw


def pe_sections(raw):
    if len(raw) < 64 or raw[:2] != b'MZ':
        raise ValueError('not PE')
    off, = struct.unpack_from('<I', raw, 60)
    if off < 64 or off + 24 > len(raw) or raw[off:off+4] != b'PE\0\0':
        raise ValueError('invalid PE header')
    machine, count = struct.unpack_from('<HH', raw, off+4)
    opt, = struct.unpack_from('<H', raw, off+20)
    start = off + 24 + opt
    if (machine != 0x8664 or not 1 <= count <= 96 or opt < 2 or
            start + count*40 > len(raw) or raw[off+24:off+26] != b'\x0b\x02'):
        raise ValueError('invalid x64 PE section table')
    sections = {}
    for i in range(count):
        pos = start + i*40
        name = raw[pos:pos+8].rstrip(b'\0').decode('ascii')
        size, pointer = struct.unpack_from('<II', raw, pos+16)
        if (not name or name in sections or (size and (pointer < start+count*40 or pointer+size > len(raw)))):
            raise ValueError('invalid PE section extent')
        sections[name] = {'bytes': size, 'sha256': digest(raw[pointer:pointer+size])}
    if '.text' not in sections or not sections['.text']['bytes']:
        raise ValueError('missing PE code section')
    return sections


def report_wheel(raw, expected_notices=None):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = inventory(archive)
        notices, dlls = {}, {}
        for member in entries.values():
            name = member.filename
            if member.is_dir():
                continue
            leaf = name.rsplit('/', 1)[-1].lower()
            if leaf.startswith(('license', 'copying', 'notice')) or '.dist-info/licenses/' in name.lower():
                data = member_bytes(archive, member, MAX_NOTICE)
                notices[name] = {'bytes': len(data), 'sha256': digest(data)}
            elif name.lower().endswith('.dll'):
                data = member_bytes(archive, member, MAX_ENTRY)
                dlls[name] = {'bytes': len(data), 'sha256': digest(data), 'sections': pe_sections(data)}
        if expected_notices is not None:
            if set(expected_notices) - set(notices):
                raise ValueError('missing prior notice')
            for name, expected in expected_notices.items():
                if notices[name] != expected:
                    raise ValueError('prior notice differs: ' + name)
    if not dlls or not notices:
        raise ValueError('missing native or notice inventory')
    return {'wheel_sha256': digest(raw), 'dlls': dlls, 'notices': notices,
            'prior_notices_verified': len(expected_notices or {})}


def expected_notices(receipt):
    data = json.loads(receipt)
    rows = [r for r in data['components'] if r['name'] == 'numpy']
    if len(rows) != 1 or rows[0]['version'] != '2.4.6' or rows[0]['sha256'] != NUMPY:
        raise ValueError('receipt identity differs')
    records = rows[0]['license_members']
    if len(records) != 20 or len({r['path'] for r in records}) != 20:
        raise ValueError('receipt notice inventory differs')
    return {r['path']: {'bytes': r['bytes'], 'sha256': r['sha256']} for r in records}


def compare(a, b):
    matches = []
    for np, n in a['dlls'].items():
        for bp, o in b['dlls'].items():
            matches.append({'numpy': np, 'openblas': bp, 'exact': n['sha256'] == o['sha256'],
                            'text_section_equal': n['sections']['.text'] == o['sections']['.text']})
    return matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('numpy', type=Path)
    parser.add_argument('openblas', type=Path)
    parser.add_argument('receipt', type=Path)
    args = parser.parse_args()
    expected = expected_notices(pinned(args.receipt, RECEIPT, 4*1024*1024))
    n = report_wheel(pinned(args.numpy, NUMPY, MAX_WHEEL), expected)
    b = report_wheel(pinned(args.openblas, BLAS, MAX_WHEEL))
    print(json.dumps({'numpy': n, 'openblas': b, 'binary_comparisons': compare(n, b),
                      'redistribution_clearance': 'NOT_ESTABLISHED'}, indent=2))


if __name__ == '__main__':
    main()
