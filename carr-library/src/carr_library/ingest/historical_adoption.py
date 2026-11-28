"""Explicit review and new-request adoption of inert historical import evidence.

No old journal, scan cursor, attempt, page review or policy becomes a current
execution permission. The current worker prepares a separate linked request;
the user starts it later through the ordinary current resume action.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
from tempfile import gettempdir
from threading import Lock
import time
from uuid import uuid4

from ..audio.jobs import file_identity, regular_file
from ..backup_files import local_path, regular, optional_present
from ..backup_historical import DIRECTORY, MAX_ARCHIVES, _manifest, _file_key
from ..backup_historical_pending import MAX_FILES, MAX_JOURNAL, verify_component, recheck_component
from ..catalog.membership import Catalog
from ..operations import ResourceBroker, ResourceRequest
from .historical_identity import ORIGIN_SCHEMA, origin_value
from .pipeline import canonical
from .publication_identity import _registration, validate_configuration
from .source_profiles import (LargeTextProfile, OriginalTextProfile, PdfProfile,
                              profile_from_value)
from .worker import prepare_request


@dataclass(frozen=True)
class HistoricalImportItem:
    archive_sha256: str
    record: str
    row_id: str | None
    request_id: str
    workspace: str
    title: str
    state: str
    mime: str
    size_bytes: int


@dataclass(frozen=True)
class HistoricalImportReview:
    payload: str
    sha256: str


@dataclass(frozen=True)
class HistoricalAdoption:
    request_id: str
    state: str
    origin: str
    prepared: bool = True


class HistoricalImports:
    """One captured current application/workspace and explicitly issued review."""
    def __init__(self, app, workspace):
        from ..application import LibraryApp
        if not isinstance(app, LibraryApp):
            raise TypeError('Historical adoption requires the captured current library.')
        self.app, self.workspace = app, workspace
        self.root = local_path(app.root, exists=True)
        before = regular(self.root, directory=True)
        self._root_identity = before.st_dev, before.st_ino
        self._lock = Lock()
        self._items, self._review, self._review_item = (), None, None
        self._guard()

    def _guard(self):
        if self.app.root != self.root:
            raise ValueError('The captured historical adoption library changed.')
        root = local_path(self.root, exists=True)
        info = regular(root, directory=True)
        if root != self.root or (info.st_dev, info.st_ino) != self._root_identity:
            raise ValueError('The historical adoption library identity changed.')
        with self.app.read(self.workspace):
            pass

    @contextmanager
    def _operation(self, cancelled, *, source_bytes=0):
        if not callable(cancelled):
            raise TypeError('Historical adoption cancellation must be callable.')
        if not self._lock.acquire(blocking=False):
            raise ValueError('Another historical review or adoption is already running.')
        try:
            self._guard()
            started = time.monotonic()
            def stop():
                if cancelled():
                    return True
                if time.monotonic() - started >= 600:
                    raise TimeoutError('Historical review or adoption exceeded its finite deadline.')
                return False
            request = ResourceRequest(cpu_slots=1, memory_bytes=512 * 1024**2,
                disk_bytes=max(16 * 1024**2, source_bytes + 16 * 1024**2),
                disk_path=self.root,
                additional_disks=((Path(gettempdir()), MAX_JOURNAL),))
            with ResourceBroker.for_app(self.root).reserve(request,
                    operation_id='historical-import:' + uuid4().hex,
                    cancelled=stop, timeout=60) as lease:
                self._guard()
                yield lease.cancelled
        finally:
            self._lock.release()

    def _archive(self, digest, cancelled):
        if type(digest) is not str or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError('Invalid historical archive identity.')
        archive = local_path(self.root / DIRECTORY / digest, root=self.root, exists=True)
        regular(archive, directory=True)
        _, manifest = _manifest(archive / 'manifest.json', digest)
        if manifest.get('pending') is None or not optional_present(archive / 'pending'):
            raise ValueError('This older recovery archive did not retain pending bytes; use its original complete backup.')
        evidence = verify_component(archive / 'pending', manifest['pending'],
                                    stored=True, cancelled=cancelled)
        _, fresh_manifest = _manifest(archive / 'manifest.json', digest)
        if fresh_manifest != manifest:
            raise ValueError('Historical archive manifest changed during review.')
        return archive, manifest, evidence

    @staticmethod
    def _entry(evidence, archive, record, row_id):
        if row_id is None:
            value = evidence.requests[Path(record).stem]
            metadata, config, state, identity = (
                value['metadata'], value['config'], value['state'], value['request_id'])
            job, budget = value.get('job'), value.get('import_budget')
        else:
            batch = evidence.batches[Path(record).stem]
            value = next(row for row in batch['rows'] if row['row_id'] == row_id)
            metadata = dict(title=value['title'], authors=[], language=None, edition=None,
                volume=None, collections=batch['collections'], work_id=value['work_id'],
                edition_id=value['edition_id'])
            config, state, identity = batch['config'], value['state'], value['request_id']
            job, budget = None, batch.get('import_budget')
            value = dict(value, workspace=batch['workspace'])
        binding = evidence.bindings[record, row_id]
        asset = evidence.assets[binding['asset_sha256']]
        item = HistoricalImportItem(archive, record, row_id, identity, value['workspace'],
                                    metadata['title'], state, asset['mime'], asset['size_bytes'])
        return item, metadata, config, budget, job, asset

    def list_saved(self, *, cancelled=lambda: False):
        """List typed archived records without adopting or starting any request."""
        with self._operation(cancelled) as stopped:
            self._items, self._review, self._review_item = (), None, None
            base = self.root / DIRECTORY
            if not optional_present(base):
                return ()
            local_path(base, root=self.root, exists=True)
            regular(base, directory=True)
            import os
            selected = []
            with os.scandir(base) as entries:
                for entry in entries:
                    if stopped():
                        raise InterruptedError('Historical import review cancelled.')
                    if len(selected) >= MAX_ARCHIVES:
                        raise ValueError('Too many historical recovery archives.')
                    selected.append(entry.name)
            items = []
            for digest in sorted(selected):
                archive = local_path(base / digest, root=self.root, exists=True)
                regular(archive, directory=True)
                _, manifest = _manifest(archive / 'manifest.json', digest)
                if manifest.get('pending') is None or not optional_present(archive / 'pending'):
                    continue
                _, _, evidence = self._archive(digest, stopped)
                for request_id, request in evidence.requests.items():
                    if request['workspace'] == self.workspace:
                        items.append(self._entry(evidence, digest,
                            'import-requests/' + request_id + '.json', None)[0])
                for batch_id, batch in evidence.batches.items():
                    if batch['workspace'] != self.workspace:
                        continue
                    for row in batch['rows']:
                        if row['manifest'] is not None and row['request_id'] not in evidence.requests:
                            items.append(self._entry(evidence, digest,
                                'import-batches/' + batch_id + '.json', row['row_id'])[0])
                if len(items) > MAX_FILES:
                    raise ValueError('Too many archived imports for one review.')
            if stopped():
                raise InterruptedError('Historical import review cancelled.')
            self._guard()
            self._items = tuple(items)
            return self._items

    def _review_payload(self, item, profile, config, cancelled):
        archive, manifest, evidence = self._archive(item.archive_sha256, cancelled)
        actual, metadata, old_config, old_budget, job, asset = self._entry(
            evidence, item.archive_sha256, item.record, item.row_id)
        if actual != item or actual.workspace != self.workspace:
            raise ValueError('The archived import changed after selection.')
        if item.state in ('complete', 'superseded', 'duplicate', 'rejected', 'excluded'):
            raise ValueError('Choose an unfinished, accepted historical import for a new request.')
        if profile.mime != item.mime or item.size_bytes > profile.maximum_bytes:
            raise ValueError('The selected current source profile does not cover this original.')
        metadata = _registration(dict(metadata, title=metadata['title'] or asset['sha256']))
        with self.app.read(self.workspace) as db:
            catalog = Catalog(db, self.workspace)
            for collection in metadata['collections']:
                catalog._active_collection(collection)
            known = db.execute('SELECT work FROM catalog_edition WHERE workspace=? AND id=?',
                               (self.workspace, metadata['edition_id'])).fetchone()
            if known is not None and known[0] != metadata['work_id']:
                raise ValueError('Historical work and edition IDs now belong to different current records.')
        original = archive / 'pending' / _file_key('originals/' + asset['filename'])
        identity = file_identity(regular_file(local_path(original, root=archive, exists=True)))
        file_entry = next(row for row in manifest['pending']['files'] if row['filename'] == item.record)
        payload = dict(schema='carr-historical-import-review/1',
            workspace=self.workspace, archive_sha256=item.archive_sha256, record=item.record,
            row_id=item.row_id, request_id=item.request_id, record_sha256=file_entry['sha256'],
            old_state=item.state, old_job=job,
            old_checkpoints=evidence.checkpoints.get(job, 0), old_import_budget=old_budget,
            old_config=old_config, source=dict(sha256=asset['sha256'], mime=asset['mime'], size=asset['size_bytes']),
            metadata=metadata, current_source_profile=profile.to_dict(), current_config=asdict(config),
            action='prepare-separate-current-request',
            notice=('All old request, journal, receipt and review bytes remain inert. '
                    'The new request uses the selected current profile and fresh extraction; '
                    'old checkpoints, scan cursors and OCR approvals are not resumed. '
                    'Current TXT fragment boundaries may differ. Starting it is a separate user action.'))
        def proof():
            _, current = _manifest(archive / 'manifest.json', item.archive_sha256)
            if current != manifest:
                raise ValueError('Historical archive manifest changed after review.')
            recheck_component(archive / 'pending', manifest['pending'], evidence)
        return canonical(payload), original, identity, proof

    def review(self, item, *, source_profile, config, cancelled=lambda: False):
        if type(item) is not HistoricalImportItem or not any(item is value for value in self._items):
            raise ValueError('Select an archived import issued by this current review owner.')
        if type(source_profile) not in (LargeTextProfile, OriginalTextProfile, PdfProfile):
            raise TypeError('Choose an exact current TXT or PDF source profile.')
        chosen = profile_from_value(source_profile.to_dict())
        config = validate_configuration(asdict(config))
        with self._operation(cancelled) as stopped:
            self._review, self._review_item = None, None
            payload, _, _, proof = self._review_payload(item, chosen, config, stopped)
            if len(payload.encode('utf-8')) > 256 * 1024:
                raise ValueError('Historical import review exceeds its metadata allowance.')
            if stopped():
                raise InterruptedError('Historical import review cancelled.')
            self._guard()
            proof()
            result = HistoricalImportReview(payload, sha256(payload.encode('utf-8')).hexdigest())
            self._review, self._review_item = result, item
            return result

    def adopt(self, review, *, acknowledge_new_request=False, cancelled=lambda: False):
        """Prepare through the current worker; never run, reuse or erase old work."""
        if type(review) is not HistoricalImportReview or review is not self._review:
            raise ValueError('Use the exact current historical import review.')
        if acknowledge_new_request is not True:
            raise ValueError('Explicitly acknowledge a separate current request and retained old progress.')
        expected = json.loads(review.payload)
        if sha256(review.payload.encode('utf-8')).hexdigest() != review.sha256:
            raise ValueError('Historical import review checksum changed.')
        profile = profile_from_value(expected['current_source_profile'])
        config = validate_configuration(expected['current_config'])
        with self._operation(cancelled, source_bytes=expected['source']['size']) as stopped:
            payload, original, identity, proof = self._review_payload(self._review_item, profile, config, stopped)
            if payload != review.payload:
                raise ValueError('Historical import review is stale; review it again.')
            origin = origin_value(dict(schema=ORIGIN_SCHEMA,
                archive_sha256=expected['archive_sha256'], record_sha256=expected['record_sha256'],
                request_id=expected['request_id'], record=expected['record'], row_id=expected['row_id'],
                job=expected['old_job'], checkpoints=expected['old_checkpoints'],
                source_sha256=expected['source']['sha256'], review_sha256=review.sha256))
            request_id = sha256(('carr-historical-adoption/1:' + review.sha256).encode('ascii')).hexdigest()[:32]
            source = expected['source']
            from .writer_guard import exclusive_writer
            with exclusive_writer(self.root):
                self._guard()
                retained = self.app.assets.retain_file(original, source['mime'], source['sha256'],
                    source['size'], profile=profile, expected_identity=identity, cancelled=stopped)
                if stopped():
                    raise InterruptedError('Historical adoption cancelled before request preparation.')
                self._guard()
                proof()
                record = prepare_request(self.root, self.workspace, retained,
                    expected['metadata'], config, request_id=request_id,
                    expected_manifest=source, source_profile=profile, historical_origin=origin)
                # No caller callback after the atomic current request was prepared.
                return HistoricalAdoption(record['request_id'], record['state'], canonical(origin))
