"""Read-only PDFium wheel/release identity check; no extraction or execution."""
import argparse
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import stat
import tarfile
from zipfile import ZipFile

WHEEL = 'pypdfium2-5.13.0-py3-none-win_amd64.whl'
WHEEL_HASH = '47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb'
ASSET_HASH = '55329d5cb5de8a379a2fc563106492d7f385a1f795d18970922c71f708f9fbb4'
DLL_HASH = 'fb898a1f5ace57805834f390407500bdb6ef93eff326a252ad334a8aae809d8e'
DLL_SIZE = 7260672
PREFIX = 'pypdfium2-5.13.0.dist-info/licenses/'
SOURCE_REV = 'a4659102e4c258ee18c661232c0f9763f6c85ad0'
MAX_ARCHIVE = 64 * 1024 * 1024
MAX_UNPACKED = 128 * 1024 * 1024
MAX_MEMBER = 16 * 1024 * 1024


def digest(raw):
    return sha256(raw).hexdigest()


def pinned(path, expected):
    with Path(path).open('rb') as stream:
        data = stream.read(MAX_ARCHIVE + 1)
    if len(data) > MAX_ARCHIVE or digest(data) != expected:
        raise ValueError('archive identity differs')
    return data


def check_names(names):
    seen = set()
    for name in names:
        parts = name.rstrip('/').split('/')
        if any(not p or p in ('.', '..') or p.endswith((' ', '.')) or '\\' in p or ':' in p
               or any(ord(c) < 32 or ord(c) == 127 for c in p) for p in parts):
            raise ValueError('unsafe archive name')
        key = '/'.join(parts).casefold()
        if key in seen:
            raise ValueError('ambiguous archive name')
        seen.add(key)


def zip_read(raw):
    with ZipFile(BytesIO(raw)) as archive:
        infos = archive.infolist()
        if len(infos) > 4096 or sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise ValueError('wheel budget exceeded')
        check_names([i.orig_filename for i in infos])
        result = {}
        for i in infos:
            if i.is_dir():
                continue
            if (i.orig_filename != i.filename or i.flag_bits & 1 or i.external_attr & 0x10
                    or (i.create_system == 3 and stat.S_IFMT(i.external_attr >> 16) not in (0, stat.S_IFREG))
                    or i.file_size > MAX_MEMBER):
                raise ValueError('invalid wheel member')
            result[i.filename] = archive.read(i)
        return result


def tar_read(raw):
    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
        plain = stream.read(MAX_UNPACKED + 1)
    if len(plain) > MAX_UNPACKED:
        raise ValueError('tar budget exceeded')
    with tarfile.open(fileobj=BytesIO(plain), mode='r:') as archive:
        infos = archive.getmembers()
        if len(infos) > 4096:
            raise ValueError('tar member budget exceeded')
        names = [i.name.removeprefix('./') for i in infos if i.name not in ('.', './')]
        check_names(names)
        result = {}
        for i in infos:
            if i.isdir():
                continue
            if not i.isfile() or not 0 <= i.size <= MAX_MEMBER:
                raise ValueError('invalid tar member')
            with archive.extractfile(i) as stream:
                data = stream.read(i.size + 1)
            if len(data) != i.size:
                raise ValueError('tar member length differs')
            result[i.name.removeprefix('./')] = data
        return result


def one_dll(files):
    candidates = [(name, raw) for name, raw in files.items() if PurePosixPath(name).name.casefold() == 'pdfium.dll']
    if len(candidates) != 1 or PurePosixPath(candidates[0][0]).name != 'pdfium.dll':
        raise ValueError('missing or ambiguous PDFium DLL')
    return candidates[0]


def variants(raw):
    yield 'exact', raw
    lf = raw.replace(b'\r\n', b'\n')
    yield 'LF', lf
    yield 'CRLF', lf.replace(b'\n', b'\r\n')
    try:
        latin = lf.decode('utf-8').encode('iso-8859-1')
    except UnicodeError:
        return
    yield 'UTF8-to-Latin1/LF', latin
    yield 'UTF8-to-Latin1/CRLF', latin.replace(b'\n', b'\r\n')


def compare(wheel_files, asset_files, source, expected_dll=DLL_HASH, expected_size=DLL_SIZE):
    wname, w = one_dll(wheel_files)
    aname, a = one_dll(asset_files)
    if w != a or len(w) != expected_size or digest(w) != expected_dll:
        raise ValueError('PDFium DLL differs')
    notices = {n: b for n, b in wheel_files.items() if n.startswith(PREFIX)}
    if len(notices) != 19:
        raise ValueError('PDFium notice inventory differs')
    rows = []
    for name, raw in sorted(notices.items()):
        rel = name.removeprefix(PREFIX).removeprefix('data/windows_x64/')
        # Never construct a path outside the separately checked-out source.
        p = source.joinpath(*PurePosixPath(rel).parts)
        candidates = [('asset:' + n, b) for n, b in asset_files.items()
                      if PurePosixPath(n).name.casefold() == PurePosixPath(rel).name.casefold()]
        if p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_MEMBER:
            candidates.append(('source:' + rel, p.read_bytes()))
        matches = []
        for label, candidate in candidates:
            for method, converted in variants(candidate):
                if raw == converted:
                    matches.append({'origin': label, 'method': method, 'source_sha256': digest(candidate)})
                    break
        rows.append({'member': name, 'sha256': digest(raw), 'bytes': len(raw), 'matches': matches})
    return {'wheel_dll': wname, 'asset_dll': aname, 'dll_sha256': digest(w), 'dll_bytes': len(w),
            'notice_rows': rows, 'matched_notices': sum(bool(row['matches']) for row in rows),
            'redistribution_clearance': 'NOT_ESTABLISHED'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('wheel', type=Path)
    p.add_argument('asset', type=Path)
    p.add_argument('source', type=Path)
    args = p.parse_args()
    result = compare(zip_read(pinned(args.wheel, WHEEL_HASH)), tar_read(pinned(args.asset, ASSET_HASH)), args.source)
    result.update(wheel_sha256=WHEEL_HASH, asset_sha256=ASSET_HASH, source_revision=SOURCE_REV)
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
