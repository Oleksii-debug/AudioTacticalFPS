"""Local page bookmarks and resume positions, separate from quotation evidence.

Locations bind the source, exact revision and page bytes. A reader must resolve
them against the authorized library before showing a page. This module neither
approves extracted text nor changes the research database. It stores a bounded
JSON sidecar using the same cooperative writer lock as the library. Explicit
workspace exports provide portable reading-state backups. Full-library backups
can snapshot the validated sidecar under the same library writer lock.
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
import unicodedata
from uuid import uuid4

from ..ingest.writer_guard import _private_root, _regular_if_present, exclusive_writer
from ..native_file_metadata import identity_timestamp_ns, stream_change_time


FILENAME = 'reading-state.json'
MAX_BYTES = 8 * 1024 * 1024
MAX_POSITIONS = 10000
MAX_BOOKMARKS = 10000
_LOCATION_KEYS = frozenset(('workspace', 'edition', 'revision', 'kind', 'index',
                            'text_sha256', 'asset_sha256'))


def _text(value, label, *, limit=512):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(unicodedata.category(ch) in ('Cc', 'Cs', 'Zl', 'Zp')
                   or ch in '\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069'
                   for ch in value)):
        raise ValueError(f'Invalid {label}. Use nonempty plain text up to {limit} characters.')
    return value


def _timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z', value):
        raise ValueError('Invalid reading-state timestamp.')
    try:
        datetime.strptime(value, '%Y-%m-%dT%H:%M:%S.%fZ')
    except ValueError as exc:
        raise ValueError('Invalid reading-state timestamp.') from exc
    return value


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def _check_cancelled(cancelled):
    if not callable(cancelled):
        raise ValueError('A cancellation callback is required.')
    if cancelled():
        raise InterruptedError('Reading-state operation cancelled; nothing was saved.')


@dataclass(frozen=True)
class ReadingLocation:
    workspace: str
    edition: str
    revision: str
    kind: str
    index: int
    text_sha256: str
    asset_sha256: str

    def __post_init__(self):
        for name in ('workspace', 'edition', 'revision'):
            _text(getattr(self, name), name)
        if self.kind not in ('physical_page', 'logical_segment'):
            raise ValueError('Invalid reading-location kind.')
        if type(self.index) is not int or not 1 <= self.index <= 1000000:
            raise ValueError('Invalid source page or segment index.')
        for name in ('text_sha256', 'asset_sha256'):
            if not isinstance(getattr(self, name), str) or not re.fullmatch(
                    '[0-9a-f]{64}', getattr(self, name)):
                raise ValueError('Invalid reading-location content digest.')


@dataclass(frozen=True)
class Bookmark:
    id: str
    label: str
    location: ReadingLocation
    created_at: str
    updated_at: str

    def __post_init__(self):
        if not isinstance(self.id, str) or not re.fullmatch('[0-9a-f]{32}', self.id):
            raise ValueError('Invalid bookmark identity.')
        _text(self.label, 'bookmark name', limit=200)
        if type(self.location) is not ReadingLocation:
            raise ValueError('A validated reading location is required.')
        _timestamp(self.created_at)
        _timestamp(self.updated_at)
        if self.updated_at < self.created_at:
            raise ValueError('Bookmark modification precedes creation.')


def _location(value):
    if type(value) is not dict or set(value) != _LOCATION_KEYS:
        raise ValueError('Invalid reading-location fields.')
    return ReadingLocation(**value)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate reading-state field.')
        result[key] = value
    return result


def _decode(text, *, exported=False, cancelled=lambda: False):
    _check_cancelled(cancelled)
    # Every valid UTF-8 character occupies at least one byte. Reject a
    # certainly oversized string before allocating its encoded copy.
    if not isinstance(text, str) or len(text) > MAX_BYTES:
        raise ValueError('Reading state exceeds its size limit.')
    try:
        encoded_size = len(text.encode('utf-8'))
    except UnicodeError as exc:
        raise ValueError('Reading state must be valid UTF-8. The existing file was kept.') from exc
    if encoded_size > MAX_BYTES:
        raise ValueError('Reading state exceeds its size limit.')
    try:
        value = json.loads(text, object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid JSON number.')))
    except (ValueError, RecursionError) as exc:
        raise ValueError('Reading state is invalid; the existing file was kept.') from exc
    _check_cancelled(cancelled)
    keys = {'kind', 'version', 'positions', 'bookmarks'} | ({'workspace'} if exported else set())
    if (type(value) is not dict or set(value) != keys
            or value['kind'] != ('carr-reading-export' if exported else 'carr-reading-state')
            or type(value['version']) is not int or value['version'] != 1
            or type(value['positions']) is not list or type(value['bookmarks']) is not list
            or len(value['positions']) > MAX_POSITIONS or len(value['bookmarks']) > MAX_BOOKMARKS):
        raise ValueError('Unsupported or oversized reading state.')
    if exported:
        _text(value['workspace'], 'library identity')
    positions = {}
    for row in value['positions']:
        _check_cancelled(cancelled)
        if type(row) is not dict or set(row) != {'location', 'updated_at'}:
            raise ValueError('Invalid saved position.')
        location = _location(row['location'])
        stamp = _timestamp(row['updated_at'])
        key = location.workspace, location.edition
        if key in positions:
            raise ValueError('Duplicate saved position for a source.')
        positions[key] = (location, stamp)
    bookmarks = {}
    for row in value['bookmarks']:
        _check_cancelled(cancelled)
        if type(row) is not dict or set(row) != {'id', 'label', 'location', 'created_at', 'updated_at'}:
            raise ValueError('Invalid bookmark fields.')
        item = Bookmark(row['id'], row['label'], _location(row['location']),
                        row['created_at'], row['updated_at'])
        if item.id in bookmarks:
            raise ValueError('Duplicate bookmark identity.')
        bookmarks[item.id] = item
    if exported and any(location.workspace != value['workspace'] for location in
                        [row[0] for row in positions.values()] + [b.location for b in bookmarks.values()]):
        raise ValueError('Reading export contains another library.')
    _check_cancelled(cancelled)
    return positions, bookmarks, value.get('workspace')


def _encode(positions, bookmarks, *, workspace=None):
    if len(positions) > MAX_POSITIONS or len(bookmarks) > MAX_BOOKMARKS:
        raise ValueError('Reading-state item limit reached. Export and remove unneeded bookmarks.')
    value = dict(kind='carr-reading-export' if workspace is not None else 'carr-reading-state', version=1,
        positions=[dict(location=asdict(location), updated_at=stamp)
                   for _, (location, stamp) in sorted(positions.items())],
        bookmarks=[asdict(bookmark) for _, bookmark in sorted(bookmarks.items())])
    if workspace is not None:
        value['workspace'] = workspace
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise ValueError('Reading state exceeds its size limit. Export and remove unneeded bookmarks.')
    return text


def _decode_bytes(raw, *, cancelled=lambda: False):
    _check_cancelled(cancelled)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Reading-state file is empty or exceeds its size limit.')
    try:
        text = raw.decode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Reading state must be valid UTF-8. The existing file was kept.') from exc
    return _decode(text, cancelled=cancelled)


def snapshot_locations(raw):
    """Validate an exact sidecar snapshot and return its distinct locations.

    This checks the complete bounded file, including labels and timestamps.
    The backup service must separately bind these locations to its copied
    database. Parsing a bookmark never authorizes a source or changes its
    saved revision, including when that revision has become historical.
    """
    positions, bookmarks, _ = _decode_bytes(raw)
    locations = {row[0] for row in positions.values()} | {
        bookmark.location for bookmark in bookmarks.values()}
    return tuple(sorted(locations, key=lambda item: (
        item.workspace, item.edition, item.revision, item.kind, item.index,
        item.text_sha256, item.asset_sha256)))


def _file_identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, identity_timestamp_ns(info))


class ReadingState:
    """Remember pages without recording or guessing a screen-reader cursor.

    Mutations merge the latest state under the library's cooperative lock.
    Invalid existing data is never silently reset. Imports validate every
    location before one atomic merge, preserve existing resume positions and
    reject conflicting bookmark IDs rather than overwriting personal names.
    """

    def __init__(self, root):
        self.root = _private_root(root)
        self.path = self.root / FILENAME

    def _snapshot(self):
        _regular_if_present(self.path)
        try:
            before = self.path.lstat()
        except FileNotFoundError:
            return None, None
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or getattr(before, 'st_file_attributes', 0) & 0x400):
            raise ValueError('Reading-state file changed while opening.')
        if not 0 < before.st_size <= MAX_BYTES:
            raise ValueError('Reading-state file is empty or exceeds its size limit.')
        flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0)
                 | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
                 | getattr(os, 'O_CLOEXEC', 0))
        try:
            descriptor = os.open(self.path, flags)
        except OSError as exc:
            raise ValueError('Reading-state file could not be opened safely.') from exc
        try:
            stream = os.fdopen(descriptor, 'rb')
        except BaseException as primary:
            try:
                os.close(descriptor)
            except Exception as cleanup:
                primary.add_note('Reading-state descriptor cleanup failure: ' + type(cleanup).__name__)
            raise
        try:
            opened = os.fstat(stream.fileno())
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                    or getattr(opened, 'st_file_attributes', 0) & 0x400
                    or _file_identity(opened) != _file_identity(before)):
                raise ValueError('Reading-state file changed while opening.')
            native_before = stream_change_time(stream)
            raw = stream.read(before.st_size + 1)
            if (stream_change_time(stream) != native_before
                    or _file_identity(os.fstat(stream.fileno())) != _file_identity(before)):
                raise ValueError('Reading-state file changed while reading.')
        except BaseException as primary:
            try:
                stream.close()
            except Exception as cleanup:
                primary.add_note('Reading-state stream cleanup failure: ' + type(cleanup).__name__)
            raise
        else:
            stream.close()
        if len(raw) != before.st_size or _file_identity(self.path.lstat()) != _file_identity(before):
            raise ValueError('Reading-state file changed while reading.')
        return raw, _file_identity(before)

    def snapshot_bytes(self):
        """Return the validated exact file bytes, or None when no state exists.

        Callers taking a database-and-sidecar snapshot hold exclusive_writer
        around both reads. This method does not acquire a second nested lock.
        It rejects linked, replaced, malformed or oversized state rather than
        omitting it from an otherwise successful backup.
        """
        raw, _ = self._snapshot()
        if raw is not None:
            snapshot_locations(raw)
        return raw

    def snapshot(self):
        """Compatibility spelling for the exact validated sidecar snapshot."""
        return self.snapshot_bytes()

    def _read_validated(self):
        """Return decoded state together with the same exact bytes and identity."""
        raw, identity = self._snapshot()
        if raw is None:
            return {}, {}, None, None
        positions, bookmarks, _ = _decode_bytes(raw)
        return positions, bookmarks, identity, raw

    def _read(self, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        try:
            raw, identity = self._snapshot()
        except Exception as read_error:
            # Stop may arrive while the bounded sidecar snapshot is in progress.
            # Report cancellation without discarding the underlying read failure.
            if cancelled():
                raise InterruptedError(
                    'Reading-state operation cancelled; nothing was saved.'
                ) from read_error
            raise
        _check_cancelled(cancelled)
        if raw is None:
            return {}, {}, None
        positions, bookmarks, _ = _decode_bytes(raw, cancelled=cancelled)
        return positions, bookmarks, identity

    def _publish(self, positions, bookmarks, previous, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        raw = _encode(positions, bookmarks).encode('utf-8')
        temporary = None
        try:
            output = NamedTemporaryFile(mode='wb', prefix='.reading-state-', suffix='.tmp',
                                        dir=self.root, delete=False)
            try:
                temporary = Path(output.name)
                output.write(raw)
                output.flush()
                os.fsync(output.fileno())
            except BaseException as primary:
                try:
                    output.close()
                except Exception as cleanup:
                    primary.add_note(f'Reading-state stage close also failed ({type(cleanup).__name__}).')
                raise
            else:
                output.close()
            # Run the final caller callback before checking destination identity.
            # A callback may yield to external work; do not overwrite a change
            # made while it ran. The cooperative lock is not a storage CAS.
            _check_cancelled(cancelled)
            _regular_if_present(self.path)
            try:
                current = _file_identity(self.path.lstat())
            except FileNotFoundError:
                current = None
            if current != previous:
                raise ValueError('Reading state changed before saving. Try the action again.')
            os.replace(temporary, self.path)
            temporary = None
        except BaseException as primary:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except Exception as cleanup:
                    primary.add_note(f'Reading-state stage removal also failed ({type(cleanup).__name__}).')
            raise

    @staticmethod
    def _scope(workspace, edition):
        return _text(workspace, 'library identity'), _text(edition, 'edition identity')

    def resume(self, workspace, edition):
        key = self._scope(workspace, edition)
        positions, _, _ = self._read()
        row = positions.get(key)
        return row[0] if row is not None else None

    def remember(self, location, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        if type(location) is not ReadingLocation:
            raise ValueError('A validated reading location is required.')
        with exclusive_writer(self.root):
            positions, bookmarks, previous = self._read(cancelled=cancelled)
            _check_cancelled(cancelled)
            key = location.workspace, location.edition
            if key in positions and positions[key][0] == location:
                return
            positions[key] = (location, _now())
            self._publish(positions, bookmarks, previous, cancelled=cancelled)

    def bookmarks(self, workspace, edition, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        key = self._scope(workspace, edition)
        _, bookmarks, _ = self._read(cancelled=cancelled)
        selected = []
        for bookmark in bookmarks.values():
            _check_cancelled(cancelled)
            if (bookmark.location.workspace, bookmark.location.edition) == key:
                selected.append(bookmark)
        _check_cancelled(cancelled)
        ordered = tuple(sorted(selected, key=lambda b: (
            b.location.revision, b.location.index, b.label.casefold(), b.id)))
        _check_cancelled(cancelled)
        return ordered

    def add_bookmark(self, location, label, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        if type(location) is not ReadingLocation:
            raise ValueError('A validated reading location is required.')
        stamp = _now()
        bookmark = Bookmark(uuid4().hex, _text(label, 'bookmark name', limit=200).strip(),
                            location, stamp, stamp)
        with exclusive_writer(self.root):
            positions, bookmarks, previous = self._read(cancelled=cancelled)
            bookmarks[bookmark.id] = bookmark
            self._publish(positions, bookmarks, previous, cancelled=cancelled)
        return bookmark

    def _selected(self, bookmarks, workspace, edition, bookmark_id):
        key = self._scope(workspace, edition)
        if not isinstance(bookmark_id, str):
            raise ValueError('Select a bookmark in this source.')
        item = bookmarks.get(bookmark_id)
        if item is None or (item.location.workspace, item.location.edition) != key:
            raise ValueError('Select a bookmark in this source.')
        return item

    def rename_bookmark(self, workspace, edition, bookmark_id, label, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        label = _text(label, 'bookmark name', limit=200).strip()
        with exclusive_writer(self.root):
            positions, bookmarks, previous = self._read(cancelled=cancelled)
            item = self._selected(bookmarks, workspace, edition, bookmark_id)
            updated = Bookmark(item.id, label, item.location, item.created_at,
                               max(item.updated_at, _now()))
            bookmarks[item.id] = updated
            self._publish(positions, bookmarks, previous, cancelled=cancelled)
        return updated

    def delete_bookmark(self, workspace, edition, bookmark_id, *, cancelled=lambda: False):
        _check_cancelled(cancelled)
        with exclusive_writer(self.root):
            positions, bookmarks, previous = self._read(cancelled=cancelled)
            item = self._selected(bookmarks, workspace, edition, bookmark_id)
            del bookmarks[item.id]
            self._publish(positions, bookmarks, previous, cancelled=cancelled)

    def export_state(self, workspace):
        _text(workspace, 'library identity')
        positions, bookmarks, _ = self._read()
        return _encode({key: row for key, row in positions.items() if key[0] == workspace},
                       {key: b for key, b in bookmarks.items() if b.location.workspace == workspace},
                       workspace=workspace)

    def import_state(self, workspace, text, validate_location, *, cancelled=lambda: False):
        """Merge a validated export, returning the number of new saved items.

        Source/workspace identities must still exist unchanged. Existing resume
        positions win over imported positions. Re-importing the same bookmarks
        is a no-op. All locations are checked even when their IDs already exist.
        """
        _check_cancelled(cancelled)
        _text(workspace, 'library identity')
        incoming_positions, incoming_bookmarks, exported_workspace = _decode(
            text, exported=True, cancelled=cancelled)
        if exported_workspace != workspace:
            raise ValueError('This reading export belongs to another library.')
        if not callable(validate_location):
            raise ValueError('Source validation is required before import.')
        locations = {row[0] for row in incoming_positions.values()} | {
            b.location for b in incoming_bookmarks.values()}
        for location in sorted(locations, key=lambda loc: (loc.edition, loc.revision, loc.index)):
            _check_cancelled(cancelled)
            validate_location(location)
        _check_cancelled(cancelled)
        with exclusive_writer(self.root):
            positions, bookmarks, previous = self._read(cancelled=cancelled)
            _check_cancelled(cancelled)
            added = 0
            for key, row in incoming_positions.items():
                _check_cancelled(cancelled)
                if key not in positions:
                    positions[key] = row
                    added += 1
            for identity, incoming in incoming_bookmarks.items():
                _check_cancelled(cancelled)
                existing = bookmarks.get(identity)
                if existing is not None:
                    if (existing.location, existing.label) != (incoming.location, incoming.label):
                        raise ValueError('An imported bookmark ID conflicts with an existing bookmark. Nothing was changed.')
                else:
                    bookmarks[identity] = incoming
                    added += 1
            _check_cancelled(cancelled)
            if added:
                self._publish(positions, bookmarks, previous, cancelled=cancelled)
        return added
