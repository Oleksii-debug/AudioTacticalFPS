#!/usr/bin/env python3
"""Read-only qualification evidence for the two RES-09 Argos candidates.

No explicit network client, installation, extraction, inference, or distribution approval.
Use a locally staged file; mapped/network-mounted volumes require OS-level review.
This does not attest which weights a running LibreTranslate server has loaded.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile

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
WINDOWS_DEVICES = frozenset({'CON', 'PRN', 'AUX', 'NUL', 'CONIN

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
    if info.is_dir() and info.file_size:
        raise ValueError('Archive directory contains unaccounted payload.')
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError('Non-regular archive member.')
    if mode == stat.S_IFDIR and not info.is_dir() or mode == stat.S_IFREG and info.is_dir():
        raise ValueError('Inconsistent archive member type.')
    if info.flag_bits & 1:
        raise ValueError('Encrypted archive member.')
    return PurePosixPath(*parts)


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
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Supply a local regular archive file.')
    with path.open('rb') as raw:
        start = os.fstat(raw.fileno())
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
            meta_info = files[metadata[0]]
            if meta_info.file_size > MAX_METADATA:
                raise ValueError('Oversized package metadata.')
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
                with z.open(info) as stream:
                    digest, count = file_digest(stream, MAX_UNPACKED)
                if count != info.file_size:
                    raise ValueError('Archive member length changed or disagrees with metadata.')
                entries.append(dict(path=name, bytes=count, sha256=digest))
        raw.seek(0)
        after_sha, after_size = file_digest(raw, MAX_ARCHIVE)
        end = os.fstat(raw.fileno())
        if (archive_sha != after_sha or size != after_size or
                (start.st_dev, start.st_ino, start.st_size, start.st_mtime_ns) !=
                (end.st_dev, end.st_ino, end.st_size, end.st_mtime_ns)):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--en-uk', required=True, type=Path)
    parser.add_argument('--uk-en', required=True, type=Path)
    parser.add_argument('--en-uk-sha256')
    parser.add_argument('--uk-en-sha256')
    args = parser.parse_args(argv)
    try:
        rows = [inspect_archive(args.en_uk, 'en-uk', args.en_uk_sha256),
                inspect_archive(args.uk_en, 'uk-en', args.uk_en_sha256)]
    except (OSError, ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(2, f'Archive qualification failed: {exc}\n')
    print(json.dumps({'schema': 'res09-argos-archive-evidence/1', 'packages': rows},
                     ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
, 'CONOUT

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


def archive_name(info):
    name = info.orig_filename
    parts = name.rstrip('/').split('/')
    if (not name or name.startswith('/') or '\\' in name or ':' in name
            or any(ord(char) < 32 or ord(char) == 127 for char in name)
            or any(part in ('', '.', '..') for part in parts)):
        raise ValueError('Unsafe archive member name.')
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError('Non-regular archive member.')
    if mode == stat.S_IFDIR and not info.is_dir() or mode == stat.S_IFREG and info.is_dir():
        raise ValueError('Inconsistent archive member type.')
    if info.flag_bits & 1:
        raise ValueError('Encrypted archive member.')
    return PurePosixPath(*parts)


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
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Supply a local regular archive file.')
    with path.open('rb') as raw:
        start = os.fstat(raw.fileno())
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
            files, explicit, prefixes = {}, set(), {}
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
                if not info.is_dir():
                    files[name] = info
            if any(parent in files for name in files for parent in name.parents):
                raise ValueError('Archive file also used as a directory.')
            metadata = [p for p in files if p.name == 'metadata.json' and len(p.parts) in (1, 2)]
            if len(metadata) != 1:
                raise ValueError('Expected one package-root metadata.json.')
            root = metadata[0].parent
            if any(not p.is_relative_to(root) for p in files):
                raise ValueError('Archive contains files outside its package root.')
            meta_info = files[metadata[0]]
            if meta_info.file_size > MAX_METADATA:
                raise ValueError('Oversized package metadata.')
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
                with z.open(info) as stream:
                    digest, count = file_digest(stream, MAX_UNPACKED)
                if count != info.file_size:
                    raise ValueError('Archive member length changed or disagrees with metadata.')
                entries.append(dict(path=name, bytes=count, sha256=digest))
        raw.seek(0)
        after_sha, after_size = file_digest(raw, MAX_ARCHIVE)
        end = os.fstat(raw.fileno())
        if (archive_sha != after_sha or size != after_size or
                (start.st_dev, start.st_ino, start.st_size, start.st_mtime_ns) !=
                (end.st_dev, end.st_ino, end.st_size, end.st_mtime_ns)):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--en-uk', required=True, type=Path)
    parser.add_argument('--uk-en', required=True, type=Path)
    parser.add_argument('--en-uk-sha256')
    parser.add_argument('--uk-en-sha256')
    args = parser.parse_args(argv)
    try:
        rows = [inspect_archive(args.en_uk, 'en-uk', args.en_uk_sha256),
                inspect_archive(args.uk_en, 'uk-en', args.uk_en_sha256)]
    except (OSError, ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(2, f'Archive qualification failed: {exc}\n')
    print(json.dumps({'schema': 'res09-argos-archive-evidence/1', 'packages': rows},
                     ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
} |
                            {prefix + digit for prefix in ('COM', 'LPT')
                             for digit in '123456789¹²³'})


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


def archive_name(info):
    name = info.orig_filename
    parts = name.rstrip('/').split('/')
    if (not name or name.startswith('/') or '\\' in name or ':' in name
            or any(ord(char) < 32 or ord(char) == 127 for char in name)
            or any(part in ('', '.', '..') for part in parts)):
        raise ValueError('Unsafe archive member name.')
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError('Non-regular archive member.')
    if mode == stat.S_IFDIR and not info.is_dir() or mode == stat.S_IFREG and info.is_dir():
        raise ValueError('Inconsistent archive member type.')
    if info.flag_bits & 1:
        raise ValueError('Encrypted archive member.')
    return PurePosixPath(*parts)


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
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Supply a local regular archive file.')
    with path.open('rb') as raw:
        start = os.fstat(raw.fileno())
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
            files, explicit, prefixes = {}, set(), {}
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
                if not info.is_dir():
                    files[name] = info
            if any(parent in files for name in files for parent in name.parents):
                raise ValueError('Archive file also used as a directory.')
            metadata = [p for p in files if p.name == 'metadata.json' and len(p.parts) in (1, 2)]
            if len(metadata) != 1:
                raise ValueError('Expected one package-root metadata.json.')
            root = metadata[0].parent
            if any(not p.is_relative_to(root) for p in files):
                raise ValueError('Archive contains files outside its package root.')
            meta_info = files[metadata[0]]
            if meta_info.file_size > MAX_METADATA:
                raise ValueError('Oversized package metadata.')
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
                with z.open(info) as stream:
                    digest, count = file_digest(stream, MAX_UNPACKED)
                if count != info.file_size:
                    raise ValueError('Archive member length changed or disagrees with metadata.')
                entries.append(dict(path=name, bytes=count, sha256=digest))
        raw.seek(0)
        after_sha, after_size = file_digest(raw, MAX_ARCHIVE)
        end = os.fstat(raw.fileno())
        if (archive_sha != after_sha or size != after_size or
                (start.st_dev, start.st_ino, start.st_size, start.st_mtime_ns) !=
                (end.st_dev, end.st_ino, end.st_size, end.st_mtime_ns)):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--en-uk', required=True, type=Path)
    parser.add_argument('--uk-en', required=True, type=Path)
    parser.add_argument('--en-uk-sha256')
    parser.add_argument('--uk-en-sha256')
    args = parser.parse_args(argv)
    try:
        rows = [inspect_archive(args.en_uk, 'en-uk', args.en_uk_sha256),
                inspect_archive(args.uk_en, 'uk-en', args.uk_en_sha256)]
    except (OSError, ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(2, f'Archive qualification failed: {exc}\n')
    print(json.dumps({'schema': 'res09-argos-archive-evidence/1', 'packages': rows},
                     ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
