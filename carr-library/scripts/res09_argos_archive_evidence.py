#!/usr/bin/env python3
"""Read-only qualification evidence for the two RES-09 Argos candidates.

No explicit network client, installation, extraction, inference, or distribution approval.
Use a locally staged file; mapped/network-mounted volumes require OS-level review.
This does not attest which weights a running LibreTranslate server has loaded.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import stat
import struct
import zipfile
import zlib

CANDIDATES = {
    'en-uk': ('en', 'uk', '1.4', '1.4'),
    'uk-en': ('uk', 'en', '1.9', '1.9.0'),
}
INDEX = 'ff90de60728f7c1338ff6b75974e4c89b2442d22'
MAX_ARCHIVE = 2 * 1024**3
MAX_UNPACKED = 4 * 1024**3
MAX_FILES = 20000
MAX_METADATA = 1024**2
BLOCK = 1024**2
WINDOWS_DEVICES = frozenset({'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'} |
                            {prefix + digit for prefix in ('COM', 'LPT')
                             for digit in '123456789¹²³'})

# Reuse the standalone native metadata utility used by installed evidence.
_metadata_spec = importlib.util.spec_from_file_location(
    '_res09_native_file_metadata',
    Path(__file__).resolve().parents[1] / 'src/carr_library/native_file_metadata.py')
_native_metadata = importlib.util.module_from_spec(_metadata_spec)
_metadata_spec.loader.exec_module(_native_metadata)


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate metadata field.')
        result[key] = value
    return result


def file_digest(stream, maximum):
    digest = hashlib.sha256()
    count = 0
    while block := stream.read(BLOCK):
        count += len(block)
        if count > maximum:
            raise ValueError('File exceeds the evidence size limit.')
        digest.update(block)
    return digest.hexdigest(), count



def local_zip_sizes(extra, compressed, expanded):
    """Resolve only the ZIP64 sizes that the local header marks as extended."""
    if 0xffffffff not in (compressed, expanded):
        return compressed, expanded
    extended = None
    cursor = 0
    while cursor < len(extra):
        if cursor + 4 > len(extra):
            raise ValueError('Truncated ZIP local extra field.')
        tag, length = struct.unpack_from('<HH', extra, cursor)
        cursor += 4
        if cursor + length > len(extra):
            raise ValueError('Truncated ZIP local extra field.')
        if tag == 1:
            if extended is not None:
                raise ValueError('Duplicate ZIP64 local extra field.')
            extended = extra[cursor:cursor + length]
        cursor += length
    needed = 8 * sum(size == 0xffffffff for size in (compressed, expanded))
    if extended is None or len(extended) < needed:
        raise ValueError('Missing ZIP64 local member lengths.')
    cursor = 0
    if expanded == 0xffffffff:
        expanded, = struct.unpack_from('<Q', extended, cursor)
        cursor += 8
    if compressed == 0xffffffff:
        compressed, = struct.unpack_from('<Q', extended, cursor)
    return compressed, expanded


def exact_member_digest(raw, archive, info, end_offset):
    """Check the complete stored/deflate extent, not ZipExtFile's truncated view.

    ZipExtFile trusts the central expanded length and can stop before the end
    of the compressed stream. A valid CRC of a prefix does not qualify the
    hidden suffix. Unsupported compression is deliberately not qualified.
    """
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError('Unsupported compression for exact archive evidence.')
    # The standard reader checks local name, encryption and member overlap.
    with archive.open(info):
        pass
    raw.seek(info.header_offset)
    header = raw.read(30)
    if len(header) != 30 or header[:4] != b'PK\x03\x04':
        raise ValueError('Invalid ZIP local member header.')
    flags, method = struct.unpack_from('<HH', header, 6)
    if (flags, method) != (info.flag_bits, info.compress_type):
        raise ValueError('ZIP local flags or compression disagree with the directory.')
    local_crc, local_compressed, local_expanded = struct.unpack_from('<III', header, 14)
    extended = 0xffffffff in (local_compressed, local_expanded)
    name_size, extra_size = struct.unpack_from('<HH', header, 26)
    raw.seek(name_size, os.SEEK_CUR)
    extra = raw.read(extra_size)
    if len(extra) != extra_size or raw.tell() + info.compress_size > end_offset:
        raise ValueError('ZIP member extends beyond its local record boundary.')
    local_compressed, local_expanded = local_zip_sizes(extra, local_compressed, local_expanded)
    receipt = (info.CRC, info.compress_size, info.file_size)
    local_receipt = (local_crc, local_compressed, local_expanded)
    descriptor = bool(flags & 8)
    if (not descriptor and local_receipt != receipt or
            descriptor and any(actual not in (0, expected)
                               for actual, expected in zip(local_receipt, receipt))):
        raise ValueError('ZIP local member receipt disagrees with its directory.')
    if method == zipfile.ZIP_STORED and info.compress_size != info.file_size:
        raise ValueError('Stored archive member length disagrees with its directory.')
    remaining, count, crc = info.compress_size, 0, 0
    digest = hashlib.sha256()
    decoder = zlib.decompressobj(-15) if method == zipfile.ZIP_DEFLATED else None

    def accept(data):
        nonlocal count, crc
        count += len(data)
        if count > info.file_size or count > MAX_UNPACKED:
            raise ValueError('Archive member expands beyond its declared length.')
        digest.update(data)
        crc = zlib.crc32(data, crc)

    try:
        while remaining:
            data = raw.read(min(BLOCK, remaining))
            if not data:
                raise ValueError('Truncated compressed archive member.')
            remaining -= len(data)
            if decoder is None:
                accept(data)
                continue
            while True:
                output = decoder.decompress(data, min(BLOCK, info.file_size - count + 1))
                accept(output)
                if decoder.eof:
                    if decoder.unused_data or decoder.unconsumed_tail or remaining:
                        raise ValueError('Trailing bytes after the archive deflate stream.')
                    break
                data = decoder.unconsumed_tail
                if not data and not output:
                    break
                # Drain any output buffered at the bounded output boundary.
        if decoder is not None and not decoder.eof:
            raise ValueError('Incomplete archive deflate stream.')
    except zlib.error as exc:
        raise ValueError('Invalid archive deflate stream.') from exc
    if count != info.file_size or crc != info.CRC:
        raise ValueError('Archive member length or CRC disagrees with its directory.')
    if descriptor:
        # Data descriptors may have an optional signature and use 64-bit sizes
        # even for small members written through a forced ZIP64 local header.
        fmt = '<IQQ' if extended or max(info.compress_size, info.file_size) >= 0xffffffff else '<III'
        expected = struct.pack(fmt, *receipt)
        data = raw.read(min(len(expected) + 4, end_offset - raw.tell()))
        if not (data.startswith(expected) or data.startswith(b'PK\x07\x08' + expected)):
            raise ValueError('ZIP data descriptor disagrees with its directory.')
    return digest.hexdigest(), count


def archive_name(info):
    name = info.orig_filename
    parts = (name[:-1] if name.endswith('/') else name).split('/')
    if (not name or name.startswith('/') or '\\' in name or ':' in name
            or any(ord(char) < 32 or ord(char) == 127 for char in name)
            or any(part in ('', '.', '..') for part in parts)):
        raise ValueError('Unsafe archive member name.')
    if any(part.endswith((' ', '.')) or any(char in '<>\"|?*' for char in part)
           or part.split('.', 1)[0].rstrip(' ').upper() in WINDOWS_DEVICES
           for part in parts):
        raise ValueError('Unsafe Windows archive member name.')
    if info.is_dir() and (info.file_size or info.CRC or
                          (info.compress_type == zipfile.ZIP_STORED and info.compress_size)):
        raise ValueError('Archive directory contains unaccounted payload or invalid CRC.')
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError('Non-regular archive member.')
    if mode == stat.S_IFDIR and not info.is_dir() or mode == stat.S_IFREG and info.is_dir():
        raise ValueError('Inconsistent archive member type.')
    if info.flag_bits & 1:
        raise ValueError('Encrypted archive member.')
    return PurePosixPath(*parts)


def selected_stat(path):
    """Reject visible link/reparse aliases; bind the selected regular file."""
    for component in (*reversed(path.parents), path):
        current = component.lstat()
        if (stat.S_ISLNK(current.st_mode) or
                getattr(current, 'st_file_attributes', 0) & 0x400):
            raise ValueError('Linked or reparse archive paths are not accepted.')
        if component == path:
            selected = current
    if not stat.S_ISREG(selected.st_mode):
        raise ValueError('Supply a local regular archive file.')
    return selected


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, _native_metadata.identity_timestamp_ns(info))


def inspect_archive(path, direction, expected_sha256=None):
    """Measure supplied bytes; compare exact metadata to the reviewed index."""
    if direction not in CANDIDATES:
        raise ValueError('Unknown reviewed direction.')
    if expected_sha256 is not None and (len(expected_sha256) != 64 or
            any(char not in '0123456789abcdef' for char in expected_sha256)):
        raise ValueError('Expected SHA-256 must be lowercase hexadecimal.')
    # Reject explicit network/UNC paths before touching the filesystem.
    # The operating system still determines whether a mapped volume is local.
    if os.fspath(path).startswith(('\\\\', '//')):
        raise ValueError('Stage the archive on a local disk; UNC/network paths are not accepted.')
    path = Path(path).absolute()
    selected = selected_stat(path)
    # Where supported, avoid following a replaced leaf or blocking on a FIFO.
    flags = getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with open(path, 'rb', opener=lambda name, mode: os.open(name, mode | flags)) as raw:
        start = os.fstat(raw.fileno())
        if identity(start) != identity(selected):
            raise ValueError('Archive identity changed before inspection.')
        if not stat.S_ISREG(start.st_mode) or start.st_size > MAX_ARCHIVE:
            raise ValueError('Archive is not a bounded regular file.')
        archive_sha, size = file_digest(raw, MAX_ARCHIVE)
        if expected_sha256 is not None and archive_sha != expected_sha256:
            raise ValueError('Archive SHA-256 does not match the reviewed pin.')
        raw.seek(0)
        with zipfile.ZipFile(raw) as z:
            infos = z.infolist()
            if not 1 <= len(infos) <= MAX_FILES:
                raise ValueError('Archive member count exceeds the evidence limit.')
            if sum(info.file_size for info in infos) > MAX_UNPACKED:
                raise ValueError('Archive expanded size exceeds the evidence limit.')
            files, directories, explicit, prefixes = {}, set(), set(), {}
            for info in infos:
                name = archive_name(info)
                key = str(name).casefold()
                if key in explicit:
                    raise ValueError('Duplicate or case-colliding archive member.')
                explicit.add(key)
                # Refuse aliases anywhere in the directory hierarchy, even
                # implicit folders with no explicit ZIP directory record.
                for prefix in (name, *name.parents):
                    if str(prefix) == '.':
                        continue
                    normalized = str(prefix).casefold()
                    previous = prefixes.setdefault(normalized, str(prefix))
                    if previous != str(prefix):
                        raise ValueError('Case-colliding archive hierarchy.')
                if info.is_dir():
                    directories.add(name)
                else:
                    files[name] = info
            if any(parent in files for name in (*files, *directories) for parent in name.parents):
                raise ValueError('Archive file also used as a directory.')
            metadata = [p for p in files if p.name == 'metadata.json' and len(p.parts) in (1, 2)]
            if len(metadata) != 1:
                raise ValueError('Expected one package-root metadata.json.')
            root = metadata[0].parent
            if any(not p.is_relative_to(root) for p in (*files, *directories)):
                raise ValueError('Archive contains members outside its package root.')
            offsets = sorted(info.header_offset for info in infos)
            if (len(set(offsets)) != len(offsets) or offsets[0] < 0 or offsets[-1] >= z.start_dir):
                raise ValueError('Invalid ZIP local member offsets.')
            end_offsets = dict(zip(offsets, offsets[1:] + [z.start_dir]))
            # Qualify the exact bytes even when ZipExtFile would stop at the
            # claimed length (including empty directory entries).
            for info in infos:
                if info.is_dir():
                    exact_member_digest(raw, z, info, end_offsets[info.header_offset])
            meta_info = files[metadata[0]]
            if meta_info.file_size > MAX_METADATA:
                raise ValueError('Oversized package metadata.')
            metadata_digest = exact_member_digest(raw, z, meta_info, end_offsets[meta_info.header_offset])
            with z.open(meta_info) as stream:
                meta = json.loads(stream.read(MAX_METADATA + 1).decode('utf-8'),
                                  object_pairs_hook=unique,
                                  parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite metadata.')))
            source, target, version, runtime = CANDIDATES[direction]
            expected = dict(from_code=source, to_code=target,
                            package_version=version, argos_version=runtime)
            if (type(meta) is not dict or any(meta.get(k) != v for k, v in expected.items())
                    or meta.get('type', 'translate') != 'translate'):
                raise ValueError('Package metadata does not match the reviewed direction/version.')
            relative = {str(name.relative_to(root)): info for name, info in files.items()}
            if ('model/model.bin' not in relative or not relative['model/model.bin'].file_size
                    or not any(name in relative and relative[name].file_size
                               for name in ('sentencepiece.model', 'bpe.model'))):
                raise ValueError('Expected non-empty CTranslate2 weights and tokenizer.')
            entries = []
            for name, info in sorted(relative.items()):
                digest, count = (metadata_digest if info is meta_info else
                                 exact_member_digest(raw, z, info, end_offsets[info.header_offset]))
                entries.append(dict(path=name, bytes=count, sha256=digest))
        raw.seek(0)
        after_sha, after_size = file_digest(raw, MAX_ARCHIVE)
        end = os.fstat(raw.fileno())
        if (archive_sha != after_sha or size != after_size or
                identity(start) != identity(end) or
                identity(end) != identity(selected_stat(path))):
            raise ValueError('Archive changed during inspection.')
    notices = [row['path'] for row in entries if any(
        token in PurePosixPath(row['path']).name.casefold()
        for token in ('readme', 'license', 'licence', 'notice', 'copyright', 'copying'))]
    return dict(direction=direction, reviewed_index_commit=INDEX, metadata=expected,
                archive_bytes=size, archive_sha256=archive_sha,
                archive_identity='PIN_MATCH' if expected_sha256 else 'MEASURED_UNPINNED',
                files=entries, candidate_notice_paths=notices,
                rights='REVIEW_REQUIRED', installed_runtime='NOT_RUN', inference='NOT_RUN',
                server_loaded_weights='NOT_ATTESTED', distribution='NOT_CLEARED')


def archive_snapshot(path, *, hash_contents=False):
    """Bind native freshness and optional content to the selected descriptor."""
    before = identity(selected_stat(path))
    flags = getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with open(path, 'rb', opener=lambda name, mode: os.open(name, mode | flags)) as stream:
        if identity(os.fstat(stream.fileno())) != before:
            raise ValueError('Selected archive changed before its snapshot.')
        changed = _native_metadata.stream_change_time(stream)
        content = file_digest(stream, MAX_ARCHIVE) if hash_contents else None
        if (identity(os.fstat(stream.fileno())) != before or
                identity(selected_stat(path)) != before or
                _native_metadata.stream_change_time(stream) != changed or
                (content is not None and content[1] != before[3])):
            raise ValueError('Selected archive changed during its snapshot.')
    return (before, changed, content) if hash_contents else (before, changed)


def archive_pair_snapshot(paths):
    """Select both local files before inspecting either one; no atomic OS snapshot."""
    selected = []
    for value in paths:
        if os.fspath(value).startswith(('\\\\', '//')) or '..' in Path(value).parts:
            raise ValueError('Choose an explicit local archive path without parent aliases.')
        selected.append(Path(value).absolute())
    if len(selected) != 2:
        raise ValueError('Choose two distinct model archives.')
    # Native timestamps may be delayed or coalesced even after a write closes.
    # Capture the selected bytes before either inspection, not just timestamps.
    identities = [archive_snapshot(path, hash_contents=True) for path in selected]
    if identities[0][0][:2] == identities[1][0][:2]:
        raise ValueError('Choose two distinct model archives.')
    return selected, identities


def require_archive_pair(paths, identities, *, hash_contents=False):
    expected = identities if hash_contents else [row[:2] for row in identities]
    if [archive_snapshot(path, hash_contents=hash_contents) for path in paths] != expected:
        raise ValueError('A selected archive changed before the combined report.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--en-uk', required=True, type=Path)
    parser.add_argument('--uk-en', required=True, type=Path)
    parser.add_argument('--en-uk-sha256')
    parser.add_argument('--uk-en-sha256')
    args = parser.parse_args(argv)
    try:
        paths, identities = archive_pair_snapshot((args.en_uk, args.uk_en))
        rows = []
        for path, direction, pin, selected in zip(
                paths, CANDIDATES, (args.en_uk_sha256, args.uk_en_sha256), identities):
            require_archive_pair(paths, identities)
            row = inspect_archive(path, direction, pin)
            if (row['archive_sha256'], row['archive_bytes']) != selected[2]:
                raise ValueError('Archive bytes changed since pair selection.')
            rows.append(row)
            require_archive_pair(paths, identities)
        payload = json.dumps({'schema': 'res09-argos-archive-evidence/1', 'packages': rows},
                             ensure_ascii=False, indent=2, allow_nan=False)
        # Re-read both bounded files after report serialization. Metadata-only
        # checks cannot detect all same-size writes on Windows. This is still
        # sequential evidence, not an atomic filesystem or loaded-weight snapshot.
        require_archive_pair(paths, identities, hash_contents=True)
        require_archive_pair(paths, identities)
    except (OSError, ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(2, f'Archive qualification failed: {exc}\n')
    print(payload)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
