"""One bounded transaction over the existing TXT publisher and journal.

This module owns no catalog, receipt, schema, process or request store. The
current worker owns admission and the native family; Storage still performs
its unchanged complete validation before a real outer COMMIT.
"""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import stat
import threading

from .group_policy import group_policy_from_value
from .pipeline import Ingest, IngestError, canonical, digest as text_digest
from .publication_identity import PublicationAttempt, request_identity
from .source_profiles import OriginalTextProfile, profile_from_value
from .streamed_text import check_cancelled, inspect_text
from .writer_guard import exclusive_writer, _WRITERS
from ..backup_files import local_path


def _node(path, *, directory=False):
    info = Path(path).lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if not valid or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('An atomic import owner path changed.')
    return info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode)


def _entries(app, workspace, entries, policy):
    if type(entries) not in (tuple, list) or not 1 <= len(entries) <= policy.maximum_requests:
        raise ValueError('Choose a nonempty bounded atomic TXT group.')
    selected, identities, editions = [], set(), set()
    source_bytes = fragments = identity_bytes = 0
    for value in entries:
        if type(value) not in (tuple, list) or len(value) != 2:
            raise ValueError('Invalid frozen atomic import entry.')
        record, attempt = value
        if type(record) is not dict or type(attempt) is not PublicationAttempt:
            raise ValueError('An atomic import needs frozen publication attempts.')
        expected = attempt.request()
        if (request_identity(record) != attempt.identity
                or record.get('attempt') != attempt.attempt_id
                or expected['workspace'] != workspace
                or Path(expected['data_dir']).resolve(strict=True) != app.root):
            raise ValueError('The frozen atomic import identity changed.')
        profile = profile_from_value(expected.get('source_profile'))
        manifest = expected['expected_manifest']
        edition = expected['metadata']['edition_id']
        if (type(profile) is not OriginalTextProfile or manifest is None
                or manifest['mime'] != 'text/plain'
                or expected['request_id'] in identities or edition in editions):
            raise ValueError('Atomic groups require distinct planned original-TXT requests.')
        identities.add(expected['request_id'])
        editions.add(edition)
        source_bytes += manifest['size']
        fragments += profile.maximum_fragments
        identity_bytes += len(attempt.identity.encode('utf-8'))
        policy.check_usage(requests=len(selected) + 1, source_bytes=source_bytes,
                           fragments=fragments, identity_bytes=identity_bytes)
        # Canonical launch bytes own this copy; caller dictionaries are not borrowed.
        selected.append((json.loads(canonical(record)), attempt, expected, profile))
    return tuple(selected)


class _AtomicCatalogGroup:
    """A same-thread capability for one already-owned outer catalog transaction."""
    def __init__(self, app, storage, entries, policy):
        self.app, self.storage, self.entries, self.policy = app, storage, entries, policy
        self.pid, self.thread = os.getpid(), threading.get_ident()
        self.root_identity = _node(app.root, directory=True)
        self.assets_identity = _node(app.assets_dir, directory=True)
        self.database_identity = _node(app.database)
        self.active, self.committed = True, False
        self.current = None
        self.staged = {}
        self.checkpoints = {}
        self.checkpoint_bytes = 0
        self.journal_identity = None
        self.validated_sources = {}
        self.check(transaction=False)

    def check(self, storage=None, *, transaction=True, paths=True):
        if (not self.active or self.pid != os.getpid() or self.thread != threading.get_ident()
                or storage is not None and storage is not self.storage
                or transaction and not self.storage.db.in_transaction):
            raise ValueError('The atomic import transaction is no longer owned.')
        if not paths:
            return
        app = self.app
        if (local_path(app.root, exists=True) != app.root
                or _node(app.root, directory=True) != self.root_identity
                or _node(app.assets_dir, directory=True) != self.assets_identity
                or _node(app.database) != self.database_identity):
            raise ValueError('The atomic import root or catalog was replaced.')
        app._check_database_paths()
        held = getattr(_WRITERS, 'held', {}).get(str(app.root))
        if held is None:
            raise ValueError('The atomic import has no native writer owner.')
        lock, pid, root_identity, lock_identity = held
        descriptor = lock._context.lock_file_fd
        if (pid != self.pid or not lock.is_locked or descriptor is None
                or tuple(root_identity) != self.root_identity[:2]
                or _node(Path(lock.lock_file))[:2] != tuple(lock_identity)
                or (os.fstat(descriptor).st_dev, os.fstat(descriptor).st_ino) != tuple(lock_identity)):
            raise ValueError('The atomic import writer descriptor changed.')
        journal = app.root / 'imports.sqlite'
        if self.journal_identity is not None and _node(journal) != self.journal_identity:
            raise ValueError('The atomic import journal was replaced.')

    @contextmanager
    def publication(self, publisher):
        self.check(publisher.storage)
        if self.committed or self.current is None:
            raise ValueError('No atomic request is being staged.')
        expected = self.current[2]
        if (publisher.record.edition_id != expected['metadata']['edition_id']
                or publisher.record.manifest != expected['expected_manifest']):
            raise ValueError('The atomic publication registration changed.')
        db = self.storage.db
        db.execute('SAVEPOINT carr_atomic_publication')
        try:
            yield
            self.check()
            db.execute('RELEASE carr_atomic_publication')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK TO carr_atomic_publication')
                db.execute('RELEASE carr_atomic_publication')
            raise

    def checkpoint(self, job, ordinal, payload, digest):
        self.check(paths=False)
        if type(payload) is not str or type(ordinal) is not int or ordinal < 1:
            raise IngestError('Invalid atomic import checkpoint.')
        self._account_checkpoint(job, ordinal, len(payload.encode('utf-8')), digest)

    def _account_checkpoint(self, job, ordinal, size, digest):
        if (type(ordinal) is not int or ordinal < 1 or type(size) is not int or size < 0
                or type(digest) is not str or len(digest) != 64
                or any(character not in '0123456789abcdef' for character in digest)):
            raise IngestError('Invalid atomic checkpoint dimensions.')
        key, value = (job, ordinal), (size, digest)
        previous = self.checkpoints.get(key)
        if previous is not None:
            if previous != value:
                raise IngestError('An atomic import checkpoint changed.')
            return
        self.policy.check_usage(fragments=len(self.checkpoints) + 1,
                                checkpoint_bytes=self.checkpoint_bytes + value[0])
        self.checkpoints[key] = value
        self.checkpoint_bytes += value[0]

    def prepare_checkpoints(self, cancelled=lambda: False):
        """Charge all surviving member payloads before the first new write."""
        from .streamed_ingest import checkpoint_limit
        self.check()
        with closing(Ingest(self.app.root / 'imports.sqlite', self.storage)) as journal:
            self.journal_identity = _node(self.app.root / 'imports.sqlite')
            for record, attempt, expected, profile in self.entries:
                check_cancelled(cancelled)
                self.check()
                settings = canonical(profile.configuration())
                job = text_digest(canonical([expected['workspace'],
                    expected['metadata']['edition_id'],
                    expected['expected_manifest']['sha256'], settings]))
                if expected['resume_job'] not in (None, job):
                    raise IngestError('The atomic resume journal identity changed.')
                count = 0
                for row in journal.db.execute(
                        "SELECT ordinal,length(CAST(payload AS BLOB)),"
                        "CASE WHEN typeof(digest)='text' AND length(CAST(digest AS BLOB))=64 "
                        "THEN digest ELSE NULL END FROM checkpoint "
                        'WHERE job=? ORDER BY ordinal', (job,)):
                    count += 1
                    if (row[0] != count or count > profile.maximum_fragments
                            or type(row[1]) is not int
                            or not 0 <= row[1] <= checkpoint_limit(profile)):
                        raise IngestError('The existing atomic checkpoints exceed their source bounds.')
                    # Contents are still checked against independently read
                    # source bytes by the existing streamed importer.
                    self._account_checkpoint(job, row[0], row[1], row[2])
            self.check()

    def defer(self, ingest, row, plan):
        self.check(ingest.storage.storage)
        if self.committed or self.current is None or ingest.storage.group is not self:
            raise IngestError('No atomic publication owns this journal.')
        record, attempt, expected, profile = self.current
        if (row['workspace'] != expected['workspace']
                or row['edition'] != expected['metadata']['edition_id']
                or row['asset'] != expected['expected_manifest']['sha256']
                or row['config'] != canonical(profile.configuration())
                or row['count'] != len(plan.fragments)
                or plan.manifest() != expected['expected_manifest']):
            raise IngestError('The atomic journal differs from its frozen source.')
        journal = _node(self.app.root / 'imports.sqlite')
        if self.journal_identity not in (None, journal):
            raise IngestError('The atomic journal identity changed.')
        self.journal_identity = journal
        request_id = expected['request_id']
        value = dict(job=row['id'], workspace=row['workspace'], edition=row['edition'],
                     asset=row['asset'], config=row['config'], count=row['count'],
                     source_identity=tuple(plan.identity), source_change_time=plan.change_time)
        if request_id in self.staged and self.staged[request_id] != value:
            raise IngestError('The staged atomic journal changed.')
        self.staged[request_id] = value

    def current_request(self, entry, job):
        from .worker import load_request
        record, attempt, expected, profile = entry
        current = load_request(self.app.root, expected['request_id'])
        observed = PublicationAttempt(attempt.attempt_id, request_identity(current)).request()
        if (current.get('attempt') != attempt.attempt_id
                or {key: value for key, value in observed.items()
                    if key not in ('pinned_asset', 'resume_job')} !=
                   {key: value for key, value in expected.items()
                    if key not in ('pinned_asset', 'resume_job')}
                or current.get('asset_sha256') != expected['expected_manifest']['sha256']
                or current.get('job') != job
                or expected['pinned_asset'] not in (None, current['asset_sha256'])
                or expected['resume_job'] not in (None, job)):
            raise ValueError('The atomic request changed after launch.')
        return current

    def validate(self, entry, job, *, retained_identity=None, retained_change_time=None):
        """Use current source/checkpoint/page and immutable receipt authorities."""
        from .streamed_ingest import StreamedTextIngest
        from .worker import _publication_state
        from ..application import _CatalogPublisher
        from ..catalog.registration import Registration
        record, attempt, expected, profile = entry
        self.check()
        current = self.current_request(entry, job)
        candidate = current.get('publication_candidate')
        if (type(candidate) is not dict
                or set(candidate) != {'attempt', 'revision', 'sha256', 'completed', 'manifest'}
                or candidate['attempt'] != attempt.attempt_id or candidate['revision'] != job):
            raise ValueError('The atomic publication candidate changed.')
        db = self.storage.db
        receipt = db.execute('SELECT request_id,attempt,sha256 FROM import_publication '
                             'WHERE revision=?', (job,)).fetchone()
        if receipt is None or tuple(receipt) != (
                expected['request_id'], attempt.attempt_id, candidate['sha256']):
            raise ValueError('No exact atomic publication receipt exists.')
        state = _publication_state(db, current, job, allow_superseded=True)
        if state is None or state != {key: candidate[key] for key in ('sha256', 'completed', 'manifest')}:
            raise ValueError('The atomic source differs from its receipt.')
        # Re-resolve through the one retained-original owner, then read every byte
        # and compare every surviving checkpoint and stored page again.
        path = self.app.assets.resolve(state['manifest']['sha256'], profile=profile)
        plan = inspect_text(path, profile, expected_digest=state['manifest']['sha256'],
                            expected_size=state['manifest']['size'],
                            expected_identity=retained_identity)
        if retained_change_time is not None and plan.change_time != retained_change_time:
            raise ValueError('The atomic original changed after staging.')
        self.validated_sources[path] = (tuple(plan.identity), plan.change_time)
        journal_identity = _node(self.app.root / 'imports.sqlite')
        if self.journal_identity not in (None, journal_identity):
            raise IngestError('The atomic journal was replaced during validation.')
        self.journal_identity = journal_identity
        metadata = expected['metadata']
        registration = Registration(metadata['work_id'], metadata['edition_id'],
            expected['expected_manifest'], metadata['title'], tuple(metadata['authors']),
            metadata['language'], metadata['edition'], metadata['volume'],
            tuple(metadata['collections']))
        publisher = _CatalogPublisher(self.storage, registration, _group=self)
        with closing(StreamedTextIngest(self.app.root / 'imports.sqlite', publisher,
                                       profile=profile, _publication_group=self)) as ingest:
            row = ingest._job(expected['workspace'], job)
            if (row['edition'], row['asset'], row['config'], row['count']) != (
                    metadata['edition_id'], plan.digest, canonical(profile.configuration()),
                    len(plan.fragments)):
                raise IngestError('The committed atomic journal identity changed.')
            status = ingest._published_state(row, plan, lambda: False)
            if status not in ('complete', 'superseded'):
                raise IngestError('The atomic journal has no complete source revision.')
            result = dict(ingest.inspect(expected['workspace'], job), state=status,
                          verified=status == 'complete', error=None,
                          request_id=expected['request_id'])
        return result

    def finish_sources(self):
        from ..audio.jobs import verified_reader
        from ..native_file_metadata import stream_change_time
        for path, (identity, changed) in self.validated_sources.items():
            with verified_reader(path, expected_identity=identity) as source:
                if stream_change_time(source) != changed:
                    raise ValueError('An earlier atomic original changed before COMMIT.')
        self.check()

    def settle(self, results):
        """Only a completed outer catalog transaction may finish journal rows."""
        self.check(transaction=False)
        if not self.committed or self.storage.db.in_transaction:
            raise ValueError('The atomic catalog has not committed.')
        with closing(Ingest(self.app.root / 'imports.sqlite', self.storage)) as journal:
            with journal.transaction():
                for entry, result in zip(self.entries, results):
                    expected, profile = entry[2], entry[3]
                    row = journal._job(expected['workspace'], result['id'])
                    if (row['edition'], row['asset'], row['config'], row['count']) != (
                            expected['metadata']['edition_id'],
                            expected['expected_manifest']['sha256'],
                            canonical(profile.configuration()), result['total']):
                        raise IngestError('The atomic journal changed before settlement.')
                    journal._set(result['id'], result['state'])
                self.check(transaction=False)


def import_group(app, workspace, entries, *, atomic_group, cancelled):
    from ..storage.revisions import Storage, CURRENT_SCHEMA_VERSION
    from .publication_identity import validate_configuration
    policy = group_policy_from_value(atomic_group)
    selected = _entries(app, workspace, entries, policy)
    if not callable(cancelled):
        raise ValueError('Atomic import cancellation must be callable.')
    check_cancelled(cancelled)
    with exclusive_writer(app.root):
        app._check_database_paths()
        with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
            group = _AtomicCatalogGroup(app, storage, selected, policy)
            try:
                with storage.transaction():
                    storage._check()
                    group.prepare_checkpoints(cancelled)
                    for entry in selected:
                        check_cancelled(cancelled)
                        group.current = entry
                        record, attempt, expected, profile = entry
                        source = expected['source']
                        if expected['pinned_asset'] is not None:
                            source = app.assets.resolve(expected['pinned_asset'], profile=profile,
                                                        cancelled=cancelled)
                        result = app._import_file(workspace, source, **expected['metadata'],
                            cancelled=cancelled, config=validate_configuration(expected['config']),
                            _request_id=expected['request_id'], _resume_job=expected['resume_job'],
                            _expected_manifest=expected['expected_manifest'],
                            _publication_attempt=attempt, _source_profile=profile,
                            _publication_group=group)
                        if (result.get('state') != 'group_staged'
                                or expected['request_id'] not in group.staged):
                            raise IngestError('Every atomic request must stage its complete source.')
                    group.current = None
                    # This is the last caller callback. All following source,
                    # request, receipt, owner and commit work is callback-free.
                    check_cancelled(cancelled)
                    group.check()
                    storage._check()
                    results = []
                    for entry in selected:
                        saved = group.staged[entry[2]['request_id']]
                        results.append(group.validate(entry, saved['job'],
                                                      retained_identity=saved['source_identity'],
                                                      retained_change_time=saved['source_change_time']))
                    for entry, result in zip(selected, results):
                        group.current_request(entry, result['id'])
                    group.finish_sources()
                group.committed = True
                group.settle(results)
                return tuple(results)
            finally:
                group.active = False


def settle_import_group(app, entries, results, *, atomic_group):
    """Recover journals only from exact already-committed per-request receipts."""
    from ..storage.revisions import Storage, CURRENT_SCHEMA_VERSION
    policy = group_policy_from_value(atomic_group)
    if (type(results) not in (tuple, list) or type(entries) not in (tuple, list)
            or not entries or len(results) != len(entries)):
        raise ValueError('Atomic recovery needs the exact ordered committed subset.')
    workspace = entries[0][0].get('workspace')
    selected = _entries(app, workspace, entries, policy)
    with exclusive_writer(app.root):
        app._check_database_paths()
        with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
            group = _AtomicCatalogGroup(app, storage, selected, policy)
            try:
                with storage.transaction():
                    storage._check()
                    group.prepare_checkpoints()
                    verified = []
                    for entry, result in zip(selected, results):
                        if (type(result) is not dict
                                or result.get('request_id', entry[2]['request_id']) != entry[2]['request_id']
                                or result.get('state') not in ('complete', 'superseded')):
                            raise ValueError('Only actual committed atomic outcomes may settle.')
                        value = group.validate(entry, result.get('id'))
                        if (value['id'], value['state'], value['completed']) != (
                                result.get('id'), result.get('state'), result.get('completed')):
                            raise ValueError('The recovered atomic outcome changed.')
                        verified.append(value)
                    for entry, result in zip(selected, verified):
                        group.current_request(entry, result['id'])
                    group.finish_sources()
                group.committed = True
                group.settle(verified)
                return tuple(verified)
            finally:
                group.active = False
