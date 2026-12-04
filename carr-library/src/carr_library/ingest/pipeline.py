"""Resumable local ingestion candidate; one writer per private job journal.

Requires the pinned catalog, extraction and storage candidates. Originals are
never modified. Only native/blank PDF pages and strict UTF-8 TXT are eligible
for publication here. OCR candidates require a separate review workflow.
"""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import importlib.metadata
import json
import sqlite3
import tempfile

from carr_library.catalog.intake import snapshot, IntakeError
from carr_library.extract.page_ocr import Config, config_dict, extract_page
from carr_library.storage.revisions import Page
from bootstrap.vendor.cairn_extractors.hasher import hash_file


class IngestError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


def _text_checkpoint(text, asset):
    """The ordinary TXT checkpoint is determined by the exact decoded source."""
    return dict(physical_index=None, printed_label=None, printed_label_verified=False,
                raw_text=text, status='candidate', blocks=[], warnings=[],
                provenance=dict(asset_sha256=asset, method='strict_utf8'))


class Ingest:
    def __init__(self, journal, storage):
        self.storage = storage
        self.db = sqlite3.connect(journal, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS job(id TEXT PRIMARY KEY, workspace TEXT NOT NULL,
          edition TEXT NOT NULL, asset TEXT NOT NULL, config TEXT NOT NULL,
          count INTEGER NOT NULL, expected_active TEXT, state TEXT NOT NULL,
          error TEXT);
        CREATE TABLE IF NOT EXISTS checkpoint(job TEXT NOT NULL REFERENCES job(id),
          ordinal INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
          PRIMARY KEY(job,ordinal));
        ''')

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        if getattr(self, '_journal_transaction_failed', False):
            raise RuntimeError('import journal transaction invalidated; reopen journal')
        # A failed nested acquisition must never roll back its caller's work.
        if self.db.in_transaction:
            raise sqlite3.OperationalError('cannot start a transaction within a transaction')
        try:
            self.db.execute('BEGIN IMMEDIATE')
            yield
            if not self.db.in_transaction:
                raise RuntimeError('import journal transaction ended unexpectedly')
            self.db.commit()
        except BaseException as primary:
            from ..audio.jobs import _close_stage_resource
            # Reuse the storage rollback/close owner contract. A failed
            # rollback that actually finished leaves the handle usable;
            # a still-active or unknown transaction cannot be published.
            with _close_stage_resource(self.db, label='SQLite invalidated import journal',
                    close=lambda db: db.close() if getattr(self, '_journal_transaction_failed', False) else None,
                    close_errors=(OSError, sqlite3.Error)):
                try:
                    with _close_stage_resource(self.db, label='SQLite import journal rollback',
                            close=lambda db: db.rollback() if db.in_transaction else None,
                            close_errors=(OSError, sqlite3.Error)):
                        raise
                finally:
                    try:
                        active = self.db.in_transaction
                    except (OSError, sqlite3.Error) as cleanup:
                        active = True
                        primary.add_note(f'SQLite import journal state unavailable ({type(cleanup).__name__}).')
                    if active:
                        self._journal_transaction_failed = True
                        primary.add_note('SQLite import journal still active or unknown after rollback; '
                                         'transaction invalidated, reopen journal.')

    def _record_failure(self, job, state, error, primary, *, preserve_terminal=False,
                        recover_publication=None):
        """Do not let a secondary status write hide the original operation error."""
        if getattr(self, '_journal_transaction_failed', False):
            raise primary
        # Only callers that already verified publication and attempted its
        # terminal status may retain a committed completion receipt. A failed
        # source/checkpoint validation must still fail closed.
        retained = recovery_failed = False
        try:
            with self.transaction():
                if preserve_terminal:
                    receipt = self.db.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()
                    retained = receipt is not None and receipt[0] in ('complete', 'superseded')
                if not retained and recover_publication is not None:
                    try:
                        retained = recover_publication()
                    except Exception as recovery:
                        recovery_failed = True
                        primary.add_note('Catalog publication reconciliation did not finish '
                                         f'({type(recovery).__name__}); reopen and inspect the import.')
                # The catalog may already be durable. An unavailable proof
                # cannot truthfully turn that result into failure/cancellation.
                # Keep the last durable journal state until reopening can run
                # the same source and catalog validation again.
                if not retained and not recovery_failed:
                    self._set(job, state, error)
        except (OSError, sqlite3.Error, RuntimeError) as cleanup:
            detail = (f'errno={cleanup.errno}' if isinstance(cleanup, OSError)
                      else type(cleanup).__name__)
            primary.add_note(f'Import journal failure status write also failed ({detail}); reopen and inspect journal.')
            raise primary from None
        if retained:
            primary.add_note('Import journal retains a durable publication receipt; inspect journal before retry.')
            raise primary from None
        if recovery_failed:
            raise primary from None

    def _reconcile_publication(self, row, validate):
        """Record only an independently revalidated, settled catalog commit.

        Called inside the failure-status journal transaction, and only after
        the run reached publication with a verified source and checkpoints.
        """
        if (getattr(self.storage, '_revision_transaction_failed', False)
                or self.storage.db.in_transaction):
            raise RuntimeError('catalog transaction is not settled; reopen storage')
        current = self._job(row['workspace'], row['id'])
        identity = ('id', 'workspace', 'edition', 'asset', 'config', 'count', 'expected_active')
        if any(current[key] != row[key] for key in identity):
            raise IngestError('publication journal identity changed')
        if not validate(current):
            return False
        self._set(row['id'], 'complete' if self._active(row['workspace'], row['edition']) == row['id']
                  else 'superseded')
        return True

    def _active(self, workspace, edition):
        row = self.storage.db.execute('SELECT revision FROM active WHERE workspace=? AND edition=?',
                                      (workspace, edition)).fetchone()
        return row[0] if row else None

    def _job(self, workspace, job):
        row = self.db.execute('SELECT * FROM job WHERE workspace=? AND id=?', (workspace, job)).fetchone()
        if row is None:
            raise IngestError('unknown job in workspace')
        return row

    def inspect(self, workspace, job):
        row = self._job(workspace, job)
        count = self.db.execute('SELECT count(*) FROM checkpoint WHERE job=?', (job,)).fetchone()[0]
        return dict(id=job, workspace=workspace, edition=row['edition'], asset=row['asset'],
                    state=row['state'], completed=count, total=row['count'], error=row['error'])

    def _plan(self, asset, config):
        if asset.mime == 'text/plain':
            # Upstream TXT extractor replaces invalid bytes and normalizes CRLF;
            # preserve exact decoded source instead, and do not invent pagination.
            segments = asset.data.decode('utf-8-sig', errors='strict').split('\f')
            if not any(t.strip() for t in segments):
                raise IngestError('empty text')
            count = len(segments)
            settings = dict(adapter='strict-utf8-v1', kind='logical_segment')
        elif asset.mime == 'application/pdf':
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(asset.data))
            if reader.is_encrypted:
                raise IngestError('encrypted PDF')
            count = len(reader.pages)
            settings = dict(adapter='page_ocr-v1', kind='physical_page', config=config_dict(config),
                            pypdf=importlib.metadata.version('pypdf'),
                            pdfium=importlib.metadata.version('pypdfium2'))
            segments = None
        else:
            raise IngestError('unsupported source format')
        if not 1 <= count <= 1000:
            raise IngestError('invalid segment count')
        return count, canonical(settings), segments

    def dry_run(self, root, relative, config=Config()):
        asset = snapshot(root, relative)
        count, settings, _ = self._plan(asset, config)
        return dict(asset.manifest(), segments=count, extraction=json.loads(settings))

    def start(self, workspace, edition, root, relative, config=Config()):
        if not all(isinstance(v, str) and v for v in (workspace, edition)):
            raise IngestError('missing scope or edition')
        asset = snapshot(root, relative)
        count, settings, _ = self._plan(asset, config)
        job = digest(canonical([workspace, edition, asset.digest, settings]))
        with self.transaction():
            self.db.execute('INSERT INTO job VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING',
                            (job, workspace, edition, asset.digest, settings, count,
                             self._active(workspace, edition), 'pending', None))
        return job

    def _set(self, job, state, error=None):
        self.db.execute('UPDATE job SET state=?, error=? WHERE id=?', (state, error, job))

    def _eligible(self, record):
        """Base publication policy; an application may supply authenticated review."""
        return (record['status'] in ('candidate', 'blank') and
                record['provenance'].get('method') in ('native', 'render_blank', 'strict_utf8'))

    def _validated(self, row):
        records = []
        kind = json.loads(row['config'])['kind']
        # Apply the same persisted byte ceiling as checkpoint creation before
        # copying an oversized SQLite value into Python. A rehashed row is not
        # sufficient evidence of a uniquely represented, finite JSON record.
        for i, rec in enumerate(self.db.execute(
                'SELECT ordinal,CASE WHEN length(CAST(payload AS BLOB))<=? '
                'THEN payload ELSE NULL END AS payload,digest FROM checkpoint '
                'WHERE job=? ORDER BY ordinal', (16 * 1024 * 1024, row['id'])), 1):
            payload = rec['payload']
            if (rec['ordinal'] != i or not isinstance(payload, str)
                    or digest(payload) != rec['digest']):
                raise IngestError('checkpoint integrity failure')
            try:
                p = json.loads(payload)
                if (not isinstance(p, dict)
                        or json.dumps(p, sort_keys=True, ensure_ascii=False,
                                      separators=(',', ':'), allow_nan=False) != payload):
                    raise ValueError('noncanonical checkpoint')
            except (ValueError, RecursionError, UnicodeError) as exc:
                raise IngestError('invalid checkpoint JSON') from exc
            if (p['physical_index'] != (i if kind == 'physical_page' else None)
                    or (kind == 'physical_page' and type(p['physical_index']) is not int)):
                raise IngestError('locator mismatch')
            if p['provenance']['asset_sha256'] != row['asset'] or p['printed_label'] is not None or p['printed_label_verified']:
                raise IngestError('checkpoint identity mismatch')
            if not isinstance(p['raw_text'], str) or '\x00' in p['raw_text']:
                raise IngestError('invalid raw text')
            records.append(p)
        if len(records) > row['count']:
            raise IngestError('checkpoint count mismatch')
        return records

    def _recover(self, row, records, *, write_receipt=True):
        # Cross-database crash window: storage committed, journal not yet committed.
        rev = self.storage.db.execute('SELECT * FROM revision WHERE id=?', (row['id'],)).fetchone()
        if rev is None:
            return False
        if (rev['workspace'], rev['edition'], rev['asset'], rev['config']) != (
                row['workspace'], row['edition'], row['asset'], row['config']):
            raise IngestError('published identity mismatch')
        if len(records) != row['count'] or self.storage.db.execute('SELECT 1 FROM sealed WHERE revision=?', (row['id'],)).fetchone() is None:
            raise IngestError('incomplete published revision')
        stored = self.storage.db.execute('SELECT * FROM page WHERE revision=? ORDER BY ordinal', (row['id'],)).fetchall()
        if len(stored) != len(records):
            raise IngestError('published count mismatch')
        for i, (p, r) in enumerate(zip(records, stored), 1):
            if (r['ordinal'], r['physical'], r['printed'], r['verified'], r['raw'], r['digest']) != (
                    i, p['physical_index'], None, 0, p['raw_text'], digest(p['raw_text'])):
                raise IngestError('published page mismatch')
        self.storage.check()
        if write_receipt:
            self._set(row['id'], 'complete' if self._active(row['workspace'], row['edition']) == row['id'] else 'superseded')
        return True

    def retry(self, workspace, job):
        """Explicitly discard only the last unverified page, not prior checkpoints."""
        with self.transaction():
            row = self._job(workspace, job)
            records = self._validated(row)
            if row['state'] not in ('quarantined', 'failed', 'cancelled'):
                raise IngestError('job is not retryable')
            if self._recover(row, records):
                return
            if row['state'] == 'quarantined':
                self.db.execute('DELETE FROM checkpoint WHERE job=? AND ordinal=?', (job, len(records)))
            self._set(job, 'pending')

    def run(self, workspace, job, root, relative, config=Config(), *, max_steps=1001, cancelled=lambda: False):
        """Run bounded sequential steps. Resume checks same input and configuration.

        max_steps includes the final publish step; checkpoint writes are durable
        before the next extraction. A single journal must mediate all writers.
        """
        if not 1 <= max_steps <= 1001:
            raise IngestError('invalid step limit')
        row = self._job(workspace, job)
        asset = snapshot(root, relative)
        count, settings, segments = self._plan(asset, config)
        if (asset.digest, count, settings) != (row['asset'], row['count'], row['config']):
            raise IngestError('source or configuration changed')
        with tempfile.TemporaryDirectory(prefix='carr-ingest-') as tmp:
            staged = Path(tmp) / ('source.pdf' if segments is None else 'source.txt')
            staged.write_bytes(asset.data)
            if hash_file(staged) != asset.digest:
                raise IngestError('staging digest mismatch')
            for _ in range(max_steps):
                completion_write = False
                recover_publication = None
                try:
                    with self.transaction():
                        row = self._job(workspace, job)
                        records = self._validated(row)
                        if segments is not None:
                            for ordinal, record in enumerate(records):
                                expected = _text_checkpoint(segments[ordinal], asset.digest)
                                if record != expected or record['printed_label_verified'] is not False:
                                    raise IngestError('TXT checkpoint differs from exact original bytes')
                        if self._recover(row, records):
                            completion_write = True
                            break
                        if row['state'] != 'pending':
                            break
                        if cancelled():
                            self._set(job, 'cancelled')
                            break
                        if len(records) == count:
                            if not any(p['raw_text'].strip() for p in records):
                                self._set(job, 'failed', 'empty_source')
                                break
                            if any(not self._eligible(p) for p in records):
                                raise IngestError('unverified checkpoint')
                            if hash_file(staged) != asset.digest:
                                raise IngestError('staging digest mismatch')
                            if self._active(workspace, row['edition']) != row['expected_active']:
                                self._set(job, 'conflict', 'active_revision_changed')
                                break
                            def verify_publication(current):
                                durable = self._validated(current)
                                if durable != records:
                                    raise IngestError('publication checkpoints changed')
                                return self._recover(current, durable, write_receipt=False)

                            recover_publication = lambda: self._reconcile_publication(row, verify_publication)
                            self.storage.publish_revision(workspace, row['edition'], job, asset.digest, settings,
                                                          [Page(p['raw_text'], p['physical_index']) for p in records])
                            self.storage.check()
                            recover_publication = None
                            completion_write = True
                            self._set(job, 'complete')
                            break
                        i = len(records) + 1
                        if segments is None:
                            p = extract_page(staged, i, config)
                        else:
                            p = _text_checkpoint(segments[i-1], asset.digest)
                        payload = canonical(p)
                        if len(payload.encode('utf-8')) > 16 * 1024 * 1024:
                            raise IngestError('checkpoint resource limit')
                        self.db.execute('INSERT INTO checkpoint VALUES(?,?,?,?)', (job, i, payload, digest(payload)))
                        self._validated(row)
                        if not self._eligible(p):
                            self._set(job, 'quarantined', 'extraction_review_required')
                            break
                except Exception as primary:
                    # Do not publish an exception string containing source paths.
                    # If the journal is unusable, retain the original failure and
                    # its last durable checkpoint rather than masking it.
                    self._record_failure(job, 'failed', 'step_failed', primary,
                                         preserve_terminal=completion_write,
                                         recover_publication=recover_publication)
                    raise
        return self.inspect(workspace, job)
