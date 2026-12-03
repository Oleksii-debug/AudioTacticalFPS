"""Read-only container screening using CPython zipfile; not an XML parser.

No filesystem extraction. The caller must pass the bounded original snapshot
and later parse those same bytes in the extraction worker.
"""
from io import BytesIO
from pathlib import PureWindowsPath
import ntpath
import stat
import struct
import unicodedata
import zipfile
import zlib

MAX_MEMBERS = 10_000
MAX_EXPANDED = 128 * 1024 * 1024
MAX_MEMBER = 32 * 1024 * 1024
FORMATS = {
    '.docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document',
              {'[Content_Types].xml', '_rels/.rels', 'word/document.xml'}),
    '.xlsx': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
              {'[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml'}),
    '.pptx': ('application/vnd.openxmlformats-officedocument.presentationml.presentation',
              {'[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml'}),
    '.odt': ('application/vnd.oasis.opendocument.text',
             {'mimetype', 'content.xml', 'META-INF/manifest.xml'}),
    '.ods': ('application/vnd.oasis.opendocument.spreadsheet',
             {'mimetype', 'content.xml', 'META-INF/manifest.xml'}),
    '.odp': ('application/vnd.oasis.opendocument.presentation',
             {'mimetype', 'content.xml', 'META-INF/manifest.xml'}),
    '.fb3': ('application/x-fictionbook3',
             {'[Content_Types].xml', '_rels/.rels', 'fb3/body.xml'}),
    '.epub': ('application/epub+zip', {'mimetype', 'META-INF/container.xml'}),
}


def _reserved(part):
    # Keep the same Windows filename policy on Python 3.11/3.12, whose
    # pathlib fallback checks device names but not all forbidden characters.
    if any(char in '<>"|?*' for char in part):
        return True
    checker = getattr(ntpath, "isreserved", None)
    return checker(part) if checker else PureWindowsPath(part).is_reserved()


def _name(info):
    name = info.orig_filename
    parts = name.removesuffix('/').split('/')
    if (not name or name != info.filename or '\\' in name or ':' in name
            or any(ord(c) < 32 for c in name)
            or any(p in ('', '.', '..') or p.rstrip(' .') != p
                   or _reserved(p) for p in parts)):
        raise ValueError('unsafe archive member')
    mode = stat.S_IFMT(info.external_attr >> 16)
    expected = stat.S_IFDIR if info.is_dir() else stat.S_IFREG
    if mode not in (0, expected) or info.external_attr & 0x400:
        raise ValueError('archive link or special file')
    return unicodedata.normalize('NFC', '/'.join(parts)).casefold()


def _local_sizes(extra, compressed, expanded):
    """Resolve the local ZIP64 size fields when their 32-bit slots overflow."""
    if 0xffffffff not in (compressed, expanded):
        return compressed, expanded
    extended = None
    cursor = 0
    while cursor < len(extra):
        if cursor + 4 > len(extra):
            raise ValueError('truncated archive local extra field')
        tag, length = struct.unpack_from('<HH', extra, cursor)
        cursor += 4
        if cursor + length > len(extra):
            raise ValueError('truncated archive local extra field')
        if tag == 1:
            if extended is not None:
                raise ValueError('duplicate archive ZIP64 local extra field')
            extended = extra[cursor:cursor + length]
        cursor += length
    needed = 8 * sum(size == 0xffffffff for size in (compressed, expanded))
    if extended is None or len(extended) < needed:
        raise ValueError('missing archive ZIP64 local sizes')
    cursor = 0
    if expanded == 0xffffffff:
        expanded, = struct.unpack_from('<Q', extended, cursor)
        cursor += 8
    if compressed == 0xffffffff:
        compressed, = struct.unpack_from('<Q', extended, cursor)
    return compressed, expanded


def _check_member(raw, archive, info, end_offset):
    """Qualify the complete compressed extent, not only ZipExtFile's view.

    ZipExtFile can stop at the advertised expanded length and accept a CRC
    for a prefix even when the underlying stream expands further.
    """
    # Retain zipfile's local name, unsupported flags and overlap checks.
    with archive.open(info):
        pass
    raw.seek(info.header_offset)
    header = raw.read(30)
    if len(header) != 30 or header[:4] != b'PK\x03\x04':
        raise ValueError('invalid archive local header')
    flags, method = struct.unpack_from('<HH', header, 6)
    if (flags, method) != (info.flag_bits, info.compress_type):
        raise ValueError('archive local flags or compression mismatch')
    crc, compressed, expanded = struct.unpack_from('<III', header, 14)
    extended = 0xffffffff in (compressed, expanded)
    name_size, extra_size = struct.unpack_from('<HH', header, 26)
    raw.seek(name_size, 1)
    extra = raw.read(extra_size)
    if len(extra) != extra_size or raw.tell() + info.compress_size > end_offset:
        raise ValueError('archive member exceeds local record boundary')
    compressed, expanded = _local_sizes(extra, compressed, expanded)
    receipt = (info.CRC, info.compress_size, info.file_size)
    local = (crc, compressed, expanded)
    descriptor = bool(flags & 8)
    if ((not descriptor and local != receipt) or
            (descriptor and any(value not in (0, expected)
                                for value, expected in zip(local, receipt)))):
        raise ValueError('archive local receipt mismatch')
    if method == zipfile.ZIP_STORED and info.compress_size != info.file_size:
        raise ValueError('archive stored size mismatch')

    remaining, count, actual_crc = info.compress_size, 0, 0
    decoder = zlib.decompressobj(-15) if method == zipfile.ZIP_DEFLATED else None
    block = 64 * 1024

    def accept(chunk):
        nonlocal count, actual_crc
        count += len(chunk)
        if count > info.file_size:
            raise ValueError('archive expansion exceeds declared size')
        actual_crc = zlib.crc32(chunk, actual_crc)

    while remaining:
        chunk = raw.read(min(block, remaining))
        if not chunk:
            raise ValueError('truncated archive compressed member')
        remaining -= len(chunk)
        if decoder is None:
            accept(chunk)
            continue
        while True:
            output = decoder.decompress(chunk, min(block, info.file_size - count + 1))
            accept(output)
            if decoder.eof:
                if decoder.unused_data or decoder.unconsumed_tail or remaining:
                    raise ValueError('trailing archive deflate bytes')
                break
            chunk = decoder.unconsumed_tail
            if not chunk and not output:
                break
    if decoder is not None and not decoder.eof:
        raise ValueError('incomplete archive deflate stream')
    if (count, actual_crc) != (info.file_size, info.CRC):
        raise ValueError('archive size or CRC mismatch')
    if descriptor:
        fmt = '<IQQ' if extended or max(info.compress_size, info.file_size) >= 0xffffffff else '<III'
        expected = struct.pack(fmt, *receipt)
        actual = raw.read(min(len(expected) + 4, end_offset - raw.tell()))
        if not (actual.startswith(expected) or actual.startswith(b'PK\x07\x08' + expected)):
            raise ValueError('archive data descriptor mismatch')


def validate_office(data: bytes, suffix: str, *, max_expanded=MAX_EXPANDED,
                    max_members=MAX_MEMBERS, max_member=MAX_MEMBER) -> str:
    """Check container structure, resource budget and member CRCs, not contents.

    Required filenames are format hints; actual XML/content validity remains
    the extractor's responsibility. Only ZIP_STORED and ZIP_DEFLATED accepted.
    """
    limits = ((max_expanded, MAX_EXPANDED), (max_member, MAX_MEMBER),
              (max_members, MAX_MEMBERS))
    if suffix not in FORMATS or any(type(value) is not int or not 0 < value <= maximum
                                    for value, maximum in limits):
        raise ValueError('unsupported archive or invalid limit')
    mime, required = FORMATS[suffix]
    try:
        with BytesIO(data) as raw, zipfile.ZipFile(raw) as archive:
            members = archive.infolist()
            if not members or len(members) > max_members:
                raise ValueError('archive member limit')
            names = {}
            files = set()
            total = 0
            for info in members:
                key = _name(info)
                if key in names:
                    raise ValueError('duplicate or aliased archive member')
                names[key] = info.is_dir()
                if info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValueError('encrypted or unsupported compression')
                total += info.file_size
                if info.file_size > max_member or total > max_expanded:
                    raise ValueError('archive expansion limit')
                if not info.is_dir():
                    files.add(info.filename)
                elif info.file_size:
                    raise ValueError('directory contains data')
            for key in names:
                parts = key.split('/')
                if any(names.get('/'.join(parts[:i])) is False for i in range(1, len(parts))):
                    raise ValueError('archive path conflicts with file')
            if not required <= files:
                raise ValueError('missing document container markers')
            office_roots = {'word/document.xml', 'xl/workbook.xml', 'ppt/presentation.xml', 'fb3/body.xml'}
            if suffix in ('.docx', '.xlsx', '.pptx', '.fb3') and len(office_roots & files) != 1:
                raise ValueError('ambiguous document container')
            offsets = sorted(info.header_offset for info in members)
            if (len(set(offsets)) != len(offsets) or offsets[0] < 0
                    or offsets[-1] >= archive.start_dir):
                raise ValueError('invalid archive local member offsets')
            end_offsets = dict(zip(offsets, offsets[1:] + [archive.start_dir]))
            # The central sizes were admitted above. Each complete stream must
            # now independently match its own size and CRC, including directories.
            for info in members:
                _check_member(raw, archive, info, end_offsets[info.header_offset])
            if suffix == '.epub':
                marker = archive.getinfo('mimetype')
                if marker.file_size != len(b'application/epub+zip') or marker.compress_type != zipfile.ZIP_STORED or archive.read(marker) != b'application/epub+zip':
                    raise ValueError('invalid EPUB mimetype')
            if suffix in ('.odt', '.ods', '.odp'):
                marker = archive.getinfo('mimetype')
                expected = mime.encode('ascii')
                if (marker.file_size != len(expected) or marker.compress_type != zipfile.ZIP_STORED
                        or archive.read(marker) != expected):
                    raise ValueError('invalid OpenDocument mimetype')
            return mime
    except (InterruptedError, TimeoutError):
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError, zlib.error) as exc:
        raise ValueError('invalid or corrupt document archive') from exc
