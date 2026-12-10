"""Read-only folder/file preflight for the existing import pipeline.

Only manifests and private source paths leave this module. Every supported file
is screened by the existing bounded intake adapter; nothing is retained,
registered, extracted or marked as independently reviewed here.
"""
from pathlib import Path
import os
import re
import stat

from ..catalog.intake import snapshot
from ..extract.document_formats import SUPPORTED_SUFFIXES


SUPPORTED = SUPPORTED_SUFFIXES
MAX_FILES = 5000
MAX_SCAN_ENTRIES = 20000
MAX_ROOTS = 256
MAX_DEPTH = 64
MAX_REJECTIONS = 100
MAX_EXISTING_ASSETS = 100000
_DIGEST = re.compile(r'[0-9a-f]{64}\Z')


class _ScanLimit(Exception):
    def __init__(self, path, root, message):
        super().__init__(message)
        self.path, self.root = path, root


def _key(path):
    text = os.fspath(path)
    return text.casefold(), text


def _utf8_path(value):
    return not any(0xD800 <= ord(char) <= 0xDFFF for char in value)


def _linked(info):
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, 'st_file_attributes', 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _parents(path):
    # Do not resolve a selected folder first: that would hide a root symlink or
    # junction. Check ancestors as well, since intake resolves its trusted root.
    for parent in reversed(path.parents):
        info = parent.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError('A source folder is a link, reparse point or non-directory.')


def _row(path, root, state, message, manifest=None, duplicate_of=None):
    relative = path.relative_to(root).as_posix() if root != path else path.name
    return dict(source=str(path), file=relative, title=path.stem, state=state,
                message=message, manifest=manifest, duplicate_of=duplicate_of)


def planned_snapshot(path):
    """Read one planned source under the preflight file policy.

    Import workers reuse this helper when consuming a saved plan. They compare
    its returned manifest with the saved manifest and retain these exact bytes,
    so a changed path is neither silently accepted nor reopened for retention.
    """
    path = Path(path).absolute()
    if (not _utf8_path(str(path)) or '..' in path.parts or '\x00' in str(path)
            or path.suffix.casefold() not in SUPPORTED):
        raise ValueError('Choose a direct source path in a supported document format; see Help, Document formats.')
    _parents(path)
    before = path.lstat()
    if _linked(before) or not stat.S_ISREG(before.st_mode):
        raise ValueError('The planned source must be a regular file without links or reparse points.')
    if before.st_nlink != 1:
        raise ValueError('Hard-linked source files are not imported.')
    asset = snapshot(path.parent, path.name)
    after = path.lstat()
    _parents(path)
    if _linked(after) or after.st_nlink != 1 or _stamp(after) != _stamp(before):
        raise ValueError('Source changed during the scan; select it again.')
    return asset


def _existing_asset_digests(existing_assets, check):
    """Bound consumed entries, not only distinct hashes, before reading sources."""
    existing = set()
    for count, digest in enumerate(existing_assets, 1):
        check()
        if count > MAX_EXISTING_ASSETS:
            raise ValueError('Too many existing assets for one import scan; use a scoped asset lookup.')
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise ValueError('Existing assets must be SHA256 digests from the selected library.')
        existing.add(digest)
    return existing


def scan_paths(paths, *, recursive=True, existing_assets=(), cancelled=lambda: False):
    """Return a bounded, deterministic import plan without changing any files.

    ``existing_assets`` contains SHA256 digests from the caller's authorized
    library only. An existing duplicate points to ``existing:<digest>``; a
    duplicate within this plan points to the first queued absolute source path.
    Equal bytes do not merge bibliographic identities. Repeated selected paths
    are scanned once. The existing-assets input is capped by entries consumed,
    including repeated digests. Rejections beyond the first 100 are counted in one row.

    Cancellation raises InterruptedError, discarding this unfinished plan. The
    caller must revalidate bytes when importing: a preflight is not authority to
    read a subsequently changed file. Memory retains one <=64 MiB intake
    snapshot at a time, bounded path lists, manifests and digest identities.
    Recheck enumerated directories before returning; a changed inventory
    invalidates the plan rather than silently dropping new entries.
    """
    if type(recursive) is not bool or isinstance(paths, (str, bytes, os.PathLike)):
        raise ValueError('Choose a sequence of files or folders and a boolean recursion option.')

    def check():
        if cancelled():
            raise InterruptedError('Import scan cancelled.')

    check()
    existing = _existing_asset_digests(existing_assets, check)

    selected = {}
    for count, value in enumerate(paths, 1):
        check()
        if count > MAX_ROOTS:
            raise ValueError('Too many selected files or folders for one import scan.')
        path = Path(value).absolute()
        if not _utf8_path(str(path)):
            raise ValueError('Selected source path cannot be represented in UTF-8. Rename it before scanning.')
        if '..' in path.parts or '\x00' in str(path):
            raise ValueError('Choose a direct local source path without parent traversal.')
        selected.setdefault(os.path.normcase(str(path)), path)

    rows, seen_paths, seen_digests = [], set(), {}
    scanned_directories = {}
    attempts = entries_seen = rejections = omitted = 0
    summary_path = None

    def reject(path, root, message, *, force=False):
        nonlocal rejections, omitted, summary_path
        rejections += 1
        if force or rejections <= MAX_REJECTIONS:
            rows.append(_row(path, root, 'rejected', message))
        else:
            omitted += 1
            summary_path = summary_path or path

    def visit(path, root, depth):
        nonlocal attempts, entries_seen
        check()
        identity = os.path.normcase(str(path))
        if identity in seen_paths:
            return
        seen_paths.add(identity)
        try:
            _parents(path)
            info = path.lstat()
            if _linked(info):
                raise ValueError('Links and reparse points are not imported.')
            if stat.S_ISDIR(info.st_mode):
                # A separately selected folder has its own recursion/depth budget.
                # Defer it to the root loop, without marking it visited.
                if depth and identity in selected:
                    seen_paths.remove(identity)
                    return
                if depth and not recursive:
                    reject(path, root, 'Subfolder skipped because recursive scanning is off.')
                    return
                if depth >= MAX_DEPTH:
                    reject(path, root, 'Folder depth limit reached; this subfolder was skipped.')
                    return
                names = []
                # Reject an oversized directory as a whole. Selecting an
                # arbitrary scandir prefix would make plans platform-dependent.
                with os.scandir(path) as directory:
                    for entry in directory:
                        check()
                        entries_seen += 1
                        if entries_seen > MAX_SCAN_ENTRIES:
                            raise _ScanLimit(path, root,
                                'Scan entry limit reached; this folder and remaining selections '
                                'were not scanned. Select fewer folders.')
                        if not _utf8_path(entry.name):
                            raise ValueError('A source folder contains a filename that cannot be represented in UTF-8. Rename it or select files directly.')
                        names.append(entry.name)
                if _stamp(path.lstat()) != _stamp(info):
                    raise ValueError('Folder changed during the scan; select it again.')
                scanned_directories[path] = _stamp(info)
                for name in sorted(names, key=_key):
                    visit(path / name, root, depth + 1)
                return
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Only regular files are imported.')
            if path.suffix.casefold() not in SUPPORTED:
                reject(path, root, 'Unsupported file skipped; see Help, Document formats for supported sources.')
                return
            if attempts >= MAX_FILES:
                raise _ScanLimit(path, root,
                    'Supported-file limit reached; remaining files were not scanned. Select a smaller batch.')
            attempts += 1
            if info.st_nlink != 1:
                raise ValueError('Hard-linked source files are not imported.')
            check()
            asset = planned_snapshot(path)
            check()
            after = path.lstat()
            _parents(path)
            if _linked(after) or after.st_nlink != 1 or _stamp(after) != _stamp(info):
                raise ValueError('Source changed during the scan; select it again.')
            manifest = asset.manifest()
            del asset
            digest = manifest['sha256']
            if digest in existing:
                rows.append(_row(path, root, 'duplicate',
                    'Exact source bytes already exist in this library.', manifest,
                    'existing:' + digest))
            elif digest in seen_digests:
                rows.append(_row(path, root, 'duplicate',
                    'Exact source bytes match an earlier file in this batch.', manifest,
                    seen_digests[digest]))
            else:
                seen_digests[digest] = str(path)
                rows.append(_row(path, root, 'queued', 'Ready to import.', manifest))
        except (InterruptedError, TimeoutError):
            raise
        except (OSError, ValueError) as exc:
            reject(path, root, str(exc))

    try:
        for path in sorted(selected.values(), key=_key):
            visit(path, path, 0)
    except _ScanLimit as exc:
        # An incomplete scan must remain visible even when ordinary rejected
        # entry details have reached their display cap.
        reject(exc.path, exc.root, str(exc), force=True)
    # An earlier folder can change while a later sibling or selected root
    # is being scanned. Do not return an apparently complete stale inventory.
    for directory, expected in scanned_directories.items():
        check()
        try:
            _parents(directory)
            current = directory.lstat()
            if (_linked(current) or not stat.S_ISDIR(current.st_mode)
                    or _stamp(current) != expected):
                raise ValueError
        except (InterruptedError, TimeoutError):
            raise
        except (OSError, ValueError):
            raise ValueError('Folder changed during the scan; select it again.') from None
    check()
    if omitted:
        rows.append(_row(summary_path, summary_path, 'rejected',
            f'{omitted} additional entries were rejected or skipped; '
            f'{rejections} total rejected or skipped entries in this scan.'))
    return tuple(rows)


def scan_paths_page(paths, **options):
    """Additive bounded preflight; ordinary scan_paths keeps its legacy contract."""
    from .scan_pages import scan_page
    return scan_page(paths, **options)
