#!/usr/bin/env python3
"""Compare explicitly selected local Argos package trees with audited archives.

Read-only file evidence, not runtime discovery, loaded-weight attestation,
license clearance, or an OS-level sandbox. Stop the translator during the audit.
Empty directories are ignored; every regular file must match the archive.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import zipfile

from res09_argos_archive_evidence import (
    MAX_FILES, archive_name, archive_pair_snapshot, file_digest, identity,
    inspect_archive, require_archive_pair, selected_stat, _native_metadata,
)


def local_root(value):
    if os.fspath(value).startswith(('\\\\', '//')) or '..' in Path(value).parts:
        raise ValueError('Choose an explicit local package directory without parent aliases.')
    return Path(value).absolute()


def directory_stat(path):
    for component in (*reversed(path.parents), path):
        info = component.lstat()
        if (not stat.S_ISDIR(info.st_mode) or
                getattr(info, 'st_file_attributes', 0) & 0x400):
            raise ValueError('Linked, reparse or non-directory package path.')
    return info


def scan(root):
    """Bound the traversal and refuse links, non-files and Windows aliases."""
    nodes = {root: identity(directory_stat(root))}
    files, aliases, pending = {}, set(), [root]
    while pending:
        folder = pending.pop()
        if identity(directory_stat(folder)) != nodes[folder]:
            raise ValueError('Package directory changed during audit.')
        with os.scandir(folder) as entries:
            for entry in entries:
                path = Path(entry.path)
                if len(nodes) >= MAX_FILES + 1:
                    raise ValueError('Package tree exceeds the evidence entry limit.')
                # Windows DirEntry.stat omits file/device identities. Use
                # fresh, non-following metadata for later lstat/fstat checks.
                info = path.lstat()
                is_dir = stat.S_ISDIR(info.st_mode)
                if (not (is_dir or stat.S_ISREG(info.st_mode)) or
                        getattr(info, 'st_file_attributes', 0) & 0x400):
                    raise ValueError('Linked, reparse or non-regular package entry.')
                name = path.relative_to(root).as_posix()
                name.encode('utf-8', errors='strict')
                member = zipfile.ZipInfo(name + ('/' if is_dir else ''))
                member.CRC = 0
                archive_name(member)
                if name.casefold() in aliases:
                    raise ValueError('Case-colliding package entries.')
                aliases.add(name.casefold())
                nodes[path] = identity(info)
                if is_dir:
                    pending.append(path)
                else:
                    files[name] = path
    return files, nodes


def verify_member(path, expected, before):
    selected = selected_stat(path)
    if identity(selected) != before or selected.st_size != expected['bytes']:
        raise ValueError('Package file identity or length differs from archive.')
    flags = getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with open(path, 'rb', buffering=0,
              opener=lambda name, mode: os.open(name, mode | flags)) as stream:
        if identity(os.fstat(stream.fileno())) != before:
            raise ValueError('Package file changed before hashing.')
        changed = _native_metadata.stream_change_time(stream)
        digest, count = file_digest(stream, expected['bytes'])
        # Native timestamps can remain equal across a same-size write. Re-read
        # the held, unbuffered descriptor within the same declared byte bound.
        stream.seek(0)
        confirmed_digest, confirmed_count = file_digest(stream, expected['bytes'])
        changed_after = _native_metadata.stream_change_time(stream)
        if (digest != expected['sha256'] or count != expected['bytes'] or
                (confirmed_digest, confirmed_count) != (digest, count) or
                changed_after != changed or
                identity(os.fstat(stream.fileno())) != before or
                identity(selected_stat(path)) != before):
            raise ValueError('Package file digest or identity differs from archive.')


def verify_tree(root, archive, *, initial=None):
    root = local_root(root)
    expected = {row['path']: row for row in archive['files']}
    files, nodes = scan(root)
    if initial is not None and nodes[root] != initial:
        raise ValueError('Selected package root changed before audit.')
    if files.keys() != expected.keys():
        raise ValueError('Selected package file set differs from archive.')
    for name in sorted(files):
        verify_member(files[name], expected[name], nodes[files[name]])
    # Revisit the entire tree, including directories, after hashing. This
    # catches ordinary additions, renames and concurrent replacements; it is
    # not a transactional filesystem snapshot or proof of engine-loaded bytes.
    if scan(root) != (files, nodes):
        raise ValueError('Selected package tree changed during audit.')
    # Windows may coalesce write timestamps; matching metadata after the first
    # read does not prove that the bytes still match. Recheck all members
    # against the same archive receipt before returning a standalone verdict.
    for name in sorted(files):
        verify_member(files[name], expected[name], nodes[files[name]])
    if scan(root) != (files, nodes):
        raise ValueError('Selected package tree changed during final content verification.')
    report = dict(direction=archive['direction'], archive_sha256=archive['archive_sha256'],
                reviewed_index_commit=archive['reviewed_index_commit'],
                archive_bytes=archive['archive_bytes'], archive_identity=archive['archive_identity'],
                status='SELECTED_TREE_MATCH', files=len(files),
                bytes=sum(row['bytes'] for row in expected.values()),
                member_evidence=archive['files'], metadata=archive['metadata'],
                candidate_notice_paths=archive['candidate_notice_paths'])
    return report, (files, nodes)


def run(en_archive, uk_archive, en_root, uk_root, en_pin=None, uk_pin=None):
    roots = [local_root(p) for p in (en_root, uk_root)]
    initial = [identity(directory_stat(p)) for p in roots]
    if initial[0][:2] == initial[1][:2] or any(a.is_relative_to(b) for a, b in (roots, roots[::-1])):
        raise ValueError('Choose two distinct, non-overlapping package roots.')
    # Freeze both selected archive identities before either archive is read.
    # inspect_archive binds its own read, but its receipt alone does not
    # establish that the same selected file survives the rest of this audit.
    archive_paths, archive_initial = archive_pair_snapshot((en_archive, uk_archive))
    def check_archives(*, hash_contents=False):
        require_archive_pair(archive_paths, archive_initial, hash_contents=hash_contents)
    archives = []
    for path, direction, pin, selected in zip(
            archive_paths, ('en-uk', 'uk-en'), (en_pin, uk_pin), archive_initial):
        check_archives()
        row = inspect_archive(path, direction, pin)
        if (row['archive_sha256'], row['archive_bytes']) != selected[2]:
            raise ValueError('Archive bytes changed since pair selection.')
        archives.append(row)
        check_archives()
    checked = [verify_tree(root, archive, initial=before)
               for root, archive, before in zip(roots, archives, initial)]
    # Metadata alone cannot expose every same-size write with restored mtime.
    # Re-read each selected member against the original archive receipt before
    # reporting the pair; no claim of an atomic filesystem or loaded snapshot.
    for root, archive, (_, snapshot) in zip(roots, archives, checked):
        if scan(root) != snapshot:
            raise ValueError('A selected package changed before the combined report.')
        files, nodes = snapshot
        for row in archive['files']:
            path = files[row['path']]
            verify_member(path, row, nodes[path])
        if scan(root) != snapshot:
            raise ValueError('A selected package changed during final content verification.')
    check_archives(hash_contents=True)
    for root, (_, snapshot) in zip(roots, checked):
        if scan(root) != snapshot:
            raise ValueError('A selected package changed before the combined report.')
    check_archives()
    return dict(schema='res09-argos-installed-evidence/1', packages=[row for row, _ in checked],
                runtime_discovery='NOT_RUN', server_loaded_weights='NOT_ATTESTED',
                inference='NOT_RUN', rights='REVIEW_REQUIRED', distribution='NOT_CLEARED')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for direction in ('en-uk', 'uk-en'):
        parser.add_argument('--' + direction, required=True, type=Path)
        parser.add_argument('--' + direction + '-installed', required=True, type=Path)
        parser.add_argument('--' + direction + '-sha256')
    args = parser.parse_args(argv)
    try:
        report = run(args.en_uk, args.uk_en, args.en_uk_installed, args.uk_en_installed,
                     args.en_uk_sha256, args.uk_en_sha256)
    except (OSError, ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(2, f'Installed package qualification failed: {exc}\n')
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
