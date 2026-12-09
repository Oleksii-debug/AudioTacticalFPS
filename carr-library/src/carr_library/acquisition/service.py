"""Source-preserving DOI workflows composed with the existing library services.

Lookup previews are bound to this application instance and one active workspace.
Only reviewed metadata is saved; provider statements never verify source text,
physical pages, a version match, or the right to redistribute a document.
"""
from contextlib import ExitStack
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory
from threading import Lock, RLock
from time import monotonic
from urllib.parse import quote, urlsplit
from uuid import uuid4

from ..catalog.membership import Catalog
from ..audio.jobs import (RenderCancelled, checked_directory, file_identity,
                         publish_noreplace, regular_file, sha256_file, verified_reader)
from ..audio.paths import filename_component
from ..data_paths import guard_data_directory
from ..research.academic_library import AcademicLibrary, normalize_doi, normalize_isbn
from . import providers as provider_api
from .models import MetadataPreview
from .transport import (NetworkConsent, SafeTransport, PROVIDER_HOSTS,
                        MAX_DOWNLOAD_BYTES, validate_https_url)


@dataclass(frozen=True)
class AcquisitionPreview:
    token: str
    workspace: str
    doi: str
    metadata: MetadataPreview
    provider_records: tuple
    sources: tuple
    warnings: tuple[str, ...]
    fetched_utc: str
    cached: bool = False


@dataclass(frozen=True)
class IsbnSearchPreview:
    isbn: str
    total_results: int
    previews: tuple[AcquisitionPreview, ...]
    coverage: str = ('Crossref DOI records with this deposited ISBN, including chapters; '
                     'at most ten results from one response. This is not a complete book database.')


@dataclass(frozen=True)
class AcquisitionResult:
    path: Path
    receipt_path: Path
    reference_id: str | None
    edition_id: str | None
    state: str
    message: str
    sha256: str


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Acquisition cancelled.')


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _preview_bytes(preview):
    return sum(len(record.raw_json) for record in preview.provider_records)


def _write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return sha256(raw).hexdigest(), len(raw)


def _verified_payload(path, checksum, size, cancelled):
    """Bind the exact downloaded bytes and receipt to the shared publisher."""
    _cancel(cancelled)
    info = regular_file(path)
    identity = (*file_identity(info), info.st_mode, info.st_nlink)
    if (type(size) is not int or not 0 < size <= MAX_DOWNLOAD_BYTES
            or info.st_size != size or info.st_nlink != 1):
        raise ValueError('The acquired file size or identity could not be verified.')
    try:
        actual = sha256_file(path, cancelled=cancelled, expected_identity=identity[:5])
    except RenderCancelled as exc:
        raise InterruptedError('Acquisition cancelled.') from exc
    if actual != checksum:
        raise ValueError('The acquired file checksum changed before publication.')
    current = regular_file(path)
    if (*file_identity(current), current.st_mode, current.st_nlink) != identity:
        raise ValueError('The acquired file changed during verification.')
    return identity


def _sync_directory(path):
    if os.name != 'nt':
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _publish_file(source, target, cancelled, *, expected_stage_identity=None,
                  expected_parent_identity=None):
    """Move a verified staging file without replacing an existing file."""
    try:
        publish_noreplace(source, target, cancelled=cancelled,
            expected_stage_identity=expected_stage_identity,
            expected_parent_identity=expected_parent_identity)
    except RenderCancelled as exc:
        raise InterruptedError('Acquisition cancelled.') from exc


def _destination(value, library_root):
    path = Path(value).absolute()
    try:
        # Use the same portable rules as the final publisher before any
        # transfer or filesystem lookup. Device aliases also include suffixes,
        # superscript digits and names in an existing ancestor directory.
        for component in path.parts[1:]:
            filename_component(component)
    except ValueError as exc:
        raise ValueError('Choose a portable local folder name, without reserved characters.') from exc
    if not path.name or len(path.name) > 120:
        raise ValueError('Choose a portable new folder name of at most 120 characters.')
    path = guard_data_directory(path, purpose='acquired document').absolute()
    if path == library_root or path.is_relative_to(library_root):
        raise ValueError('Choose a download folder outside the private library data directory.')
    parent = path.parent
    if str(path).startswith(('\\\\', '//')):
        raise ValueError('Choose a local download directory.')
    for ancestor in (parent, *parent.parents):
        info = ancestor.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Choose an existing local folder without symbolic links or junctions.')
    if parent.resolve(strict=True) != parent or os.path.lexists(path):
        raise ValueError('The destination must be a new folder; existing folders are never overwritten.')
    return path


class AcquisitionService:
    """An in-memory capability/cache plus durable existing reference/import APIs."""
    def __init__(self, app, *, transport_factory=SafeTransport, clock=monotonic):
        self.app = app
        self.transport_factory = transport_factory
        self.clock = clock
        self._previews = {}
        self._cache = {}
        self._lock = RLock()
        self._lookup_lock = Lock()

    def _scope(self, workspace, cancelled=lambda: False, collection=None):
        _cancel(cancelled)
        with self.app.read(workspace) as db:
            if collection is not None:
                Catalog(db, workspace)._active_collection(collection)
        _cancel(cancelled)

    def _checked(self, workspace, preview, cancelled):
        self._scope(workspace, cancelled)
        with self._lock:
            if (not isinstance(preview, AcquisitionPreview) or preview.workspace != workspace
                    or self._previews.get(preview.token) is not preview):
                raise ValueError('This DOI preview is stale or belongs to another library. Look up the DOI again.')
        return preview

    def lookup(self, workspace, doi, *, online_allowed=False, providers=('crossref',),
               unpaywall_email='', cancelled=lambda: False):
        self._scope(workspace, cancelled)
        if online_allowed is not True:
            raise PermissionError('Online DOI lookup is disabled. Approve this request explicitly.')
        doi = normalize_doi(doi)
        if not doi:
            raise ValueError('Enter a DOI to look up.')
        if (not isinstance(providers, (tuple, list)) or not providers or len(providers) > 4
                or len(set(providers)) != len(providers)
                or any(provider not in PROVIDER_HOSTS for provider in providers)):
            raise ValueError('Select Crossref, Europe PMC, Unpaywall, or OpenAlex once each.')
        providers = tuple(providers)
        config = provider_api.ProviderConfig(unpaywall_email=unpaywall_email)
        if not isinstance(unpaywall_email, str):
            raise ValueError('Unpaywall requires a valid contact email.')
        key = (workspace, doi, providers, sha256(unpaywall_email.encode('utf-8')).hexdigest())
        if not self._lookup_lock.acquire(blocking=False):
            raise ValueError('A DOI lookup is already running. Cancel it or wait for it to finish.')
        try:
            with self._lock:
                cached = self._cache.get(key)
            if cached and self.clock() - cached[0] < 600:
                self._scope(workspace, cancelled)
                preview = replace(cached[1], token=uuid4().hex, cached=True)
            else:
                records, warnings = [], []
                transport = self.transport_factory(NetworkConsent(True, 'metadata',
                    tuple(PROVIDER_HOSTS[p] for p in providers), timeout=60.0))
                for provider in providers:
                    self._scope(workspace, cancelled)
                    try:
                        record = provider_api.lookup_doi(provider, doi, transport=transport,
                            consent=True, config=config, cancelled=cancelled)
                    except (InterruptedError, TimeoutError):
                        raise
                    except (ValueError, OSError):
                        # Provider exceptions already use fixed messages. Do not
                        # include external transport exception text or URLs here.
                        warnings.append(f'{provider}: lookup unavailable or the response could not be validated.')
                        continue
                    records.append(record)
                    warnings.extend(record.warnings)
                if not records:
                    raise ValueError('No selected provider returned valid metadata for this exact DOI. '
                                     'Check the DOI, connection, and Unpaywall contact email, or try another provider.')
                # Prefer Crossref for bibliographic metadata but never splice
                # mismatched fields into a fictitious combined publication.
                metadata = next((r for r in records if r.provider == 'crossref'), records[0])
                sources = []
                seen = set()
                for record in records:
                    for source in record.locations:
                        identity = source.id
                        if identity not in seen:
                            sources.append(source)
                            seen.add(identity)
                if len({r.title for r in records if r.title}) > 1:
                    warnings.append('Providers returned different titles. Review the edition and author list before using metadata.')
                warnings.append('Online metadata and access statements are provider claims; they do not verify source text or citation page numbers.')
                preview = AcquisitionPreview(uuid4().hex, workspace, doi, metadata,
                    tuple(records), tuple(sources), tuple(dict.fromkeys(warnings)), _utc())
                self._scope(workspace, cancelled)
                with self._lock:
                    self._cache[key] = (self.clock(), preview)
                    while (len(self._cache) > 64 or
                           sum(_preview_bytes(item[1]) for item in self._cache.values()) > 16 * 1024 * 1024):
                        self._cache.pop(next(iter(self._cache)))
            with self._lock:
                self._previews[preview.token] = preview
                while (len(self._previews) > 128 or
                       sum(_preview_bytes(item) for item in self._previews.values()) > 24 * 1024 * 1024):
                    self._previews.pop(next(iter(self._previews)))
            return preview
        finally:
            self._lookup_lock.release()

    def lookup_isbn(self, workspace, isbn, *, online_allowed=False, cancelled=lambda: False):
        """Return reviewed DOI candidates under the same preview token authority."""
        self._scope(workspace, cancelled)
        if online_allowed is not True:
            raise PermissionError('Online ISBN lookup is disabled. Approve this request explicitly.')
        from .models import normalize_lookup_isbn
        isbn = normalize_lookup_isbn(isbn)
        if not self._lookup_lock.acquire(blocking=False):
            raise ValueError('An acquisition lookup is already running. Cancel it or wait for it to finish.')
        try:
            transport = self.transport_factory(NetworkConsent(
                True, 'metadata', (PROVIDER_HOSTS['crossref'],), timeout=60.0))
            result = provider_api.lookup_isbn(isbn, transport=transport,
                consent=True, cancelled=cancelled)
            self._scope(workspace, cancelled)
            fetched = _utc()
            previews = tuple(AcquisitionPreview(uuid4().hex, workspace, record.doi, record,
                (record,), record.locations, tuple(dict.fromkeys((*record.warnings,
                    'This DOI record has the requested deposited ISBN; it may describe a chapter rather than the complete book.',
                    'Online metadata and access statements are provider claims; they do not verify source text or citation page numbers.'))),
                fetched) for record in result.records)
            # Ten exact 2 MiB responses fit within the existing 24 MiB token
            # inventory. No second cache, store or automatic DOI request exists.
            with self._lock:
                pending = dict(self._previews)
                for preview in previews:
                    pending[preview.token] = preview
                while (len(pending) > 128 or
                       sum(_preview_bytes(item) for item in pending.values()) > 24 * 1024 * 1024):
                    pending.pop(next(iter(pending)))
                # Do not expose any new token or evict an existing preview if
                # cancellation or workspace revocation wins before publication.
                self._scope(workspace, cancelled)
                self._previews = pending
            return IsbnSearchPreview(result.isbn, result.total_results, previews)
        finally:
            self._lookup_lock.release()

    @staticmethod
    def _provenance(preview):
        return {'schema': 'research-library-acquisition-v1', 'doi': preview.doi,
            'retrieved_utc': preview.fetched_utc,
            'metadata_provider': preview.metadata.provider,
            'metadata_source_url': preview.metadata.source_url,
            'provider_responses': [{'provider': r.provider, 'sha256': r.raw_sha256}
                                   for r in preview.provider_records],
            'source_text_verified': False,
            'note': 'Provider metadata is not an independent source or quotation review.'}

    @staticmethod
    def _fields(preview):
        meta = preview.metadata
        isbn = ''
        for candidate in meta.isbn:
            try:
                isbn = normalize_isbn(candidate)
            except ValueError:
                continue
            if isbn:
                break
        return dict(title=meta.title, authors=meta.authors, item_type=meta.item_type,
            year=meta.year, container_title=meta.container_title, publisher=meta.publisher,
            volume=meta.volume, issue=meta.issue, pages=meta.pages, doi=preview.doi,
            isbn=isbn, url='https://doi.org/' + quote(preview.doi, safe='/'), abstract=meta.abstract,
            notes='Acquisition provenance (metadata only):\n' + json.dumps(
                AcquisitionService._provenance(preview), ensure_ascii=False, sort_keys=True))

    def save_reference(self, workspace, preview, *, cancelled=lambda: False):
        preview = self._checked(workspace, preview, cancelled)
        with self.app.write(workspace) as db:
            _cancel(cancelled)
            library = AcademicLibrary(db, workspace)
            rows = tuple(db.execute('SELECT id FROM academic_reference '
                'WHERE workspace=? AND doi=? AND archived=0 ORDER BY id LIMIT 2', (workspace, preview.doi)))
            if len(rows) > 1:
                raise ValueError('More than one reference already has this DOI. Resolve its duplicates in the academic library first.')
            if rows:
                return library.get(rows[0][0])
            reference = library.create(**self._fields(preview))
            _cancel(cancelled)
            return reference

    def apply_metadata(self, workspace, edition_id, preview, *, expected_metadata,
                       cancelled=lambda: False):
        preview = self._checked(workspace, preview, cancelled)
        meta = preview.metadata
        if expected_metadata is None:
            raise ValueError('Review the current book metadata before applying a DOI suggestion.')
        # Preserve fields absent from the remote record. Publication page extent
        # is never applied as a source locator or printed page assertion.
        return self.app.update_metadata(workspace, edition_id, title=meta.title or expected_metadata.title,
            authors=meta.authors or expected_metadata.authors,
            language=meta.language or expected_metadata.language,
            edition=expected_metadata.edition,
            volume=meta.volume or expected_metadata.volume,
            expected_metadata=expected_metadata, cancelled=cancelled)

    def acquire(self, workspace, preview, source_index, destination, *, online_allowed=False,
                rights_confirmed=False, collection=None, cancelled=lambda: False):
        preview = self._checked(workspace, preview, cancelled)
        self._scope(workspace, cancelled, collection)
        if online_allowed is not True or rights_confirmed is not True:
            raise PermissionError('Approve this separate document download and confirm you may obtain this source.')
        if type(source_index) is not int or not 0 <= source_index < len(preview.sources):
            raise ValueError('Choose a source from this DOI preview.')
        source = preview.sources[source_index]
        if source.reported_open_access is not True or source.format.casefold() != 'pdf':
            raise ValueError('Automatic acquisition requires a provider-reported open-access PDF. Other links remain metadata only.')
        host = urlsplit(source.url).hostname
        validate_https_url(source.url, (host,))
        target = _destination(destination, self.app.root)
        transport = self.transport_factory(NetworkConsent(True, 'download', (host,),
            max_bytes=MAX_DOWNLOAD_BYTES, timeout=120.0))
        receipt = self._provenance(preview)
        receipt.update(source_provider=source.provider, source_url=source.url,
            landing_url=source.landing_url, provider_license=source.license,
            provider_version=source.version, provider_reports_open_access=True,
            user_confirmed_right_to_obtain=True, rights_do_not_imply_redistribution=True,
            acquired_utc=_utc(), title=preview.metadata.title, authors=preview.metadata.authors)
        owned = []
        with TemporaryDirectory(prefix='.carr-acquire-', dir=target.parent) as temporary:
            staging = Path(temporary)
            with (staging / 'document.pdf').open('xb') as stream:
                info = transport.download(source.url, stream, cancelled=cancelled)
                stream.flush()
                os.fsync(stream.fileno())
            receipt.update(final_url=info.url, sha256=info.sha256, bytes=info.size,
                           content_type=info.content_type)
            receipt_checksum, receipt_size = _write_json(staging / 'provenance.json', receipt)
            payloads = {'document.pdf': (info.sha256, info.size),
                        'provenance.json': (receipt_checksum, receipt_size)}
            identities = {name: _verified_payload(staging / name, checksum, size, cancelled)
                          for name, (checksum, size) in payloads.items()}
            self._scope(workspace, cancelled, collection)
            _destination(target, self.app.root)
            target.mkdir(mode=0o700)  # Exclusive reservation; never replace a directory.
            directory_info = checked_directory(target).lstat()
            directory_identity = directory_info.st_dev, directory_info.st_ino
            committed = False
            marker = target / '.acquisition-incomplete'
            marker_identity = None
            try:
                with marker.open('xb') as stream:
                    marker_info = os.fstat(stream.fileno())
                    marker_identity = marker_info.st_dev, marker_info.st_ino
                    stream.write(b'Incomplete acquisition; do not import.\n')
                    stream.flush()
                    os.fsync(stream.fileno())
                for name in ('document.pdf', 'provenance.json'):
                    _cancel(cancelled)
                    output, staged = target / name, staging / name
                    try:
                        _publish_file(staged, output, cancelled,
                            expected_stage_identity=identities[name],
                            expected_parent_identity=directory_identity)
                    finally:
                        # A directory flush can fail after the exclusive move.
                        if not staged.exists():
                            owned.append((output, identities[name][:2]))
                self._scope(workspace, cancelled, collection)
                _sync_directory(target)
                # Windows must retain immutable readers for the entire pair,
                # including callbacks after hashing its first member.
                with ExitStack() as readers:
                    final_identities = {}
                    for name, (checksum, size) in payloads.items():
                        current = regular_file(target / name)
                        readers.enter_context(verified_reader(target / name,
                            expected_identity=file_identity(current)))
                        identity = _verified_payload(target / name, checksum, size, cancelled)
                        previous = identities[name]
                        # The no-replace move changes ctime on some filesystems;
                        # inode, bytes, mtime, type and link count must be retained.
                        if identity[:4] + identity[5:] != previous[:4] + previous[5:]:
                            raise ValueError('The acquired file identity changed during publication.')
                        final_identities[name] = identity
                    _cancel(cancelled)
                    current_directory = checked_directory(target).lstat()
                    if (current_directory.st_dev, current_directory.st_ino) != directory_identity:
                        raise ValueError('The acquisition directory changed before completion.')
                    # Later checks/callbacks must not invalidate an earlier member
                    # of the PDF/receipt pair before its completion marker clears.
                    for name, expected in final_identities.items():
                        current = regular_file(target / name)
                        if (*file_identity(current), current.st_mode, current.st_nlink) != expected:
                            raise ValueError('The acquired file changed before completion.')
                    current_marker = regular_file(marker)
                    if ((current_marker.st_dev, current_marker.st_ino) != marker_identity
                            or current_marker.st_nlink != 1):
                        raise ValueError('The acquisition marker changed before completion.')
                    marker.unlink()
                    committed = True
                _sync_directory(target)
                _sync_directory(target.parent)
            except BaseException:
                # Never remove replacement files or destroy a pair after its
                # completion marker was committed (a later fsync can fail).
                if not committed:
                    for output, owner in reversed(owned):
                        try:
                            parent = checked_directory(target).lstat()
                            current = regular_file(output)
                            if ((parent.st_dev, parent.st_ino) == directory_identity
                                    and (current.st_dev, current.st_ino) == owner
                                    and current.st_nlink == 1):
                                output.unlink()
                        except (OSError, ValueError):
                            pass
                    try:
                        parent = checked_directory(target).lstat()
                        entries = tuple(target.iterdir())
                        if (parent.st_dev, parent.st_ino) == directory_identity:
                            if entries == (marker,):
                                current = regular_file(marker)
                                if ((current.st_dev, current.st_ino) == marker_identity
                                        and current.st_nlink == 1):
                                    marker.unlink()
                                    target.rmdir()
                            elif not entries:
                                target.rmdir()
                    except (OSError, ValueError):
                        pass
                raise
        path, receipt_path = target / 'document.pdf', target / 'provenance.json'
        # Download publication and source import are deliberately separate. A
        # failed/quarantined import retains the verified PDF and its receipt so
        # the existing Import Center can review or retry without downloading.
        try:
            self._scope(workspace, cancelled, collection)
            with self.app.read(workspace) as db:
                existing = db.execute('SELECT e.id FROM catalog_edition e JOIN active a '
                    'ON a.workspace=e.workspace AND a.edition=e.id '
                    'WHERE e.workspace=? AND e.asset=? ORDER BY e.id LIMIT 1',
                    (workspace, info.sha256)).fetchone()
            if existing:
                # Matching database hashes are not proof that the retained file
                # still exists with these exact bytes. Revalidate before linking
                # a reference or publishing collection membership.
                self.app.assets.resolve(info.sha256)
                edition_id, state = existing[0], 'duplicate'
                message = 'Identical source bytes already exist in this library; linked to the existing edition.'
                if collection is not None:
                    with self.app.catalog_transaction(workspace) as catalog:
                        _cancel(cancelled)
                        catalog.assign(collection, edition_id)
            else:
                edition_id = uuid4().hex
                imported = self.app.import_file(workspace, path, title=preview.metadata.title,
                    authors=preview.metadata.authors, language=preview.metadata.language or None,
                    volume=preview.metadata.volume or None, edition_id=edition_id,
                    collections=() if collection is None else (collection,), cancelled=cancelled)
                state = imported['state']
                if state != 'complete':
                    edition_id = None
                message = imported.get('message') or ('Source imported; quotation review remains separate.'
                    if state == 'complete' else 'Source downloaded. Continue its pending review in Import Center.')
            self._scope(workspace, cancelled, collection)
            reference = self.save_reference(workspace, preview, cancelled=cancelled)
            with self.app.write(workspace) as db:
                _cancel(cancelled)
                store = AcademicLibrary(db, workspace)
                current = store.get(reference.id)
                changes = {}
                if edition_id is not None:
                    if current.edition_id is None:
                        changes['edition_id'] = edition_id
                    elif current.edition_id != edition_id:
                        message += ' The existing reference links another edition and was preserved; review the link manually.'
                note = '\n\nDownloaded source provenance:\n' + json.dumps(receipt,
                    ensure_ascii=False, sort_keys=True)
                if note not in current.notes:
                    changes['notes'] = current.notes + note
                if changes:
                    reference = store.update(current.id, expected=current, **changes)
            return AcquisitionResult(path, receipt_path, reference.id, edition_id,
                                     state, message, info.sha256)
        except (ValueError, OSError, RuntimeError, sqlite3.Error):
            return AcquisitionResult(path, receipt_path, None, None, 'downloaded',
                'The PDF and provenance were saved, but import or reference linking did not finish. '
                'Use Import Center to review or retry this local file; no redownload is needed.', info.sha256)


_SERVICE_LOCK = Lock()


def service_for(app):
    with _SERVICE_LOCK:
        if not hasattr(app, '_acquisition_service'):
            app._acquisition_service = AcquisitionService(app)
        return app._acquisition_service
