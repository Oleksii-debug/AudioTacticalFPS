"""Catalog report checks with real version-3 SQLite sources and read snapshots.

These are service tests, not native desktop or screen-reader acceptance.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import sqlite3

import pytest

import carr_library.application as application_module
from carr_library.application import LibraryApp
from carr_library.catalog import catalog_reports
from carr_library.catalog.catalog_reports import catalog_report
from carr_library.catalog.membership import Catalog
from carr_library.storage.revisions import Page, Storage


@contextmanager
def snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True,
                                isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        try:
            yield db
        finally:
            db.rollback()


def add_edition(storage, workspace, edition, *, work=None, title='Book', authors=('Author',),
                digest='a' * 64, mime='application/pdf', size=100,
                language='en', label='1'):
    catalog = Catalog(storage.db, workspace)
    work = work or edition
    if not storage.db.execute('SELECT 1 FROM catalog_work WHERE workspace=? AND id=?',
                              (workspace, work)).fetchone():
        catalog.add_work(work, title, authors)
    catalog.add_edition(edition, work, dict(sha256=digest, mime=mime, size=size),
                        language=language, edition=label)


def record_review(storage, workspace, edition, revision, physical, raw, *, active=1):
    storage.db.execute('INSERT INTO source_page_review VALUES(?,?,?,?,?,?,?,?,?)',
        (workspace, edition, revision, physical, sha256(raw.encode()).hexdigest(),
         'f' * 64, 'synthetic-renderer', 'synthetic-reviewer', active))


@pytest.fixture
def library(tmp_path):
    path = tmp_path / 'catalog.sqlite'
    with closing(Storage(path, schema_version=3)) as storage:
        assert storage.db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
        with storage.transaction():
            for workspace, name in (('a', 'Main library'), ('b', 'Private library'), ('empty', 'Empty')):
                storage.db.execute('INSERT INTO workspace VALUES(?)', (workspace,))
                storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)',
                                   (workspace, name))
            add_edition(storage, 'a', 'e1', title='Історія', authors=('Олена', 'Žan'), language='uk')
            add_edition(storage, 'a', 'e2', title='Second edition', language=None, label=None)
            add_edition(storage, 'a', 'e3', title=None, authors=(), digest='b' * 64,
                        mime='text/plain', size=10, language='\u2003', label=None)
            add_edition(storage, 'a', 'e4', title='Archived membership', digest='c' * 64,
                        mime='application/epub+zip', size=40, label=None)
            add_edition(storage, 'b', 'e1', title='Secret title', authors=('Private author',))
            for workspace in ('a', 'b'):
                catalog = Catalog(storage.db, workspace)
                catalog.create_collection('c', workspace + ' selected collection')
                catalog.assign('c', 'e1')
            catalog = Catalog(storage.db, 'a')
            catalog.assign('c', 'e2')
            catalog.create_collection('empty-c', 'Empty collection')
            catalog.create_collection('archived-c', 'Archived collection')
            catalog.assign('archived-c', 'e4')
            catalog.archive('archived-c')
            Catalog(storage.db, 'b').create_collection('private-c', 'Private collection')

            storage.stage_revision('a', 'e1', 'old-revision', 'a' * 64, 'synthetic',
                                   [Page('Historical text', 1, 'old', True)])
            record_review(storage, 'a', 'e1', 'old-revision', 1, 'Historical text')
            storage.db.execute('INSERT INTO source_metadata VALUES(?,?,?,?,?,?,?)',
                ('a', 'e1', 'old-revision', 'Old author', 'Old title', None, 'Old edition'))
            storage.stage_revision('a', 'e1', 'active-revision', 'a' * 64, 'synthetic',
                                   [Page('Current text', 1, 'i', True), Page(' \t\n', 2)])
            record_review(storage, 'a', 'e1', 'active-revision', 1, 'Current text')
            record_review(storage, 'a', 'e1', 'active-revision', 2, 'Different old text')
            storage.db.execute('INSERT INTO source_metadata VALUES(?,?,?,?,?,?,?)',
                ('a', 'e1', 'active-revision', 'Олена; Žan', 'Історія', None, '1'))
            storage.stage_revision('a', 'e3', 'text-revision', 'b' * 64, 'synthetic',
                                   [Page('Original plain text')])
        yield storage, path


def report(path, workspace='a', **kwargs):
    with snapshot(path) as db:
        return catalog_report(db, workspace, **kwargs)


def test_complete_counts_distinguish_publication_text_index_review_and_metadata(library):
    _, path = library
    result = report(path)
    for expected in (
        'Registered editions: 4.', 'Distinct works: 4.',
        'Distinct registered originals: 3.',
        'Registered original bytes, counted once per digest: 150.',
        'Active collections in the whole library: 2.',
        'Editions with an active published revision: 2.',
        'Editions without an active published revision: 2.',
        'Raw pages: 3.', 'Pages containing nonblank text: 2.',
        'Editions containing nonblank text: 2.',
        'Indexed active pages matching stored raw text: 3.',
        'Editions with every active raw page indexed: 2.',
        'Pages with recorded verified printed labels: 1.',
        'Pages with active recorded reviews matching stored text digests: 1.',
        'Active review records with mismatched stored text digests: 1.',
        'Active revisions with frozen citation metadata: 1.',
        'Editions registered as plain-text sources: 1.',
        'Editions missing a title: 1.', 'Editions missing authors: 1.',
        'Editions missing a language: 2.', 'Editions missing an edition label: 3.',
    ):
        assert expected in result
    assert 'They do not certify quote accuracy or citation eligibility.' in result
    assert 'validate review provenance' in result
    assert 'Historical text' not in result
    assert 'old-revision' not in result
    assert 'Old title' not in result


def test_ordered_unicode_authors_and_edition_identities_are_kept(library):
    _, path = library
    result = report(path)
    assert 'Title: "Історія".' in result
    assert 'Authors: "Олена"; "Žan".' in result
    assert 'Language: "uk"; edition: "1"; volume: Unknown.' in result
    assert 'Edition "e1"; work "e1".' in result
    assert result.index('Edition "e1"; work') < result.index('Edition "e2"; work')
    assert 'Secret title' not in result
    assert 'Private author' not in result
    assert 'Private library' not in result


def test_selected_collection_totals_and_duplicates_do_not_mix_other_sources(library):
    _, path = library
    result = report(path, collection='c')
    inventory = result.split('Source inventory (selected scope)\n', 1)[1].split(
        'Collection coverage (whole authorized library)', 1)[0]
    assert 'Registered editions: 2.' in result
    assert 'Distinct registered originals: 1.' in result
    assert 'Raw pages: 2.' in result
    assert 'Editions missing authors: 0.' in result
    assert 'Duplicate candidate groups: 1.' in result
    assert 'Editions in candidate groups: 2.' in result
    assert 'Edition "e3";' not in inventory and 'Edition "e4";' not in inventory
    assert 'Library editions outside the selected collection: first 2 of 2.' in result
    assert 'Secret title' not in result
    other = report(path, 'b', collection='c')
    assert 'Registered editions: 1.' in other
    assert 'Duplicate candidate groups: 0.' in other
    assert 'Історія' not in other


def test_archived_membership_counts_as_uncollected_but_active_membership_does_not(library):
    _, path = library
    result = report(path)
    coverage = result.split('Collection coverage (whole authorized library)\n', 1)[1].split(
        'Exact-byte duplicate candidates', 1)[0]
    assert 'Library editions in no active collection: first 2 of 2.' in coverage
    assert 'Edition "e3"' in coverage and 'Edition "e4"' in coverage
    assert 'Edition "e1"' not in coverage and 'Edition "e2"' not in coverage


def test_unknown_archived_or_other_library_collection_rejected(library):
    _, path = library
    for collection in ('missing', 'archived-c', 'private-c'):
        with pytest.raises(ValueError, match='unknown or archived collection'):
            report(path, collection=collection)


def test_empty_library_and_empty_collection_are_explicit_not_unknown(library):
    _, path = library
    empty = report(path, 'empty')
    assert 'Registered editions: 0.' in empty
    assert 'Raw pages: 0.' in empty
    assert 'Edition details: first 0 of 0.' in empty
    assert 'Groups shown: first 0 of 0.' in empty
    selected = report(path, collection='empty-c')
    assert 'Registered editions: 0.' in selected
    assert 'Library editions outside the selected collection: first 4 of 4.' in selected


def test_missing_or_archived_workspace_rejected_even_on_direct_service_call(library):
    storage, path = library
    with pytest.raises(ValueError, match='missing or archived'):
        report(path, 'unknown')
    with storage.transaction():
        storage.db.execute("UPDATE workspace_meta SET archived=1 WHERE workspace='a'")
    with pytest.raises(ValueError, match='missing or archived'):
        report(path)


def test_raw_index_mismatch_and_missing_index_are_not_counted_as_indexed(library):
    storage, path = library
    with storage.transaction():
        page_id = storage.db.execute("SELECT id FROM page WHERE revision='active-revision' "
                                     "AND ordinal=1").fetchone()[0]
        storage.db.execute('DELETE FROM indexed WHERE id=?', (page_id,))
        storage.db.execute('INSERT INTO indexed VALUES(?,?)', (page_id, 'Stale search row'))
        storage.db.execute("DELETE FROM indexed WHERE id IN "
                           "(SELECT id FROM page WHERE revision='text-revision')")
    result = report(path)
    assert 'Pages containing nonblank text: 2.' in result
    assert 'Indexed active pages matching stored raw text: 1.' in result
    assert 'Editions with every active raw page indexed: 0.' in result


def test_revoked_reviews_are_not_counted_and_report_never_writes(library):
    storage, path = library
    with storage.transaction():
        storage.db.execute("UPDATE source_page_review SET active=0 WHERE revision='active-revision'")
    with snapshot(path) as db:
        before = tuple(tuple(row) for row in db.execute('SELECT * FROM source_page_review'))
        result = catalog_report(db, 'a')
        after = tuple(tuple(row) for row in db.execute('SELECT * FROM source_page_review'))
        assert db.total_changes == 0
        assert db.execute('PRAGMA query_only').fetchone()[0] == 1
        assert before == after
    assert 'Pages with active recorded reviews matching stored text digests: 0.' in result
    assert 'Active review records with mismatched stored text digests: 0.' in result


def test_live_writer_does_not_change_counts_mid_snapshot(library):
    storage, path = library
    with snapshot(path) as db:
        before = catalog_report(db, 'a')
        with storage.transaction():
            add_edition(storage, 'a', 'e5', title='Published later')
            Catalog(storage.db, 'a').archive('c')
        assert catalog_report(db, 'a') == before
        assert 'Registered editions: 2.' in catalog_report(db, 'a', collection='c')
    assert 'Registered editions: 5.' in report(path)
    with pytest.raises(ValueError, match='archived'):
        report(path, collection='c')


def test_large_catalog_counts_every_edition_without_active_collections(library):
    storage, path = library
    with storage.transaction():
        for i in range(10001):
            add_edition(storage, 'empty', f'e{i:05d}', work='one-work', title='Shared original')
    result = report(path, 'empty', detail_limit=2)
    assert 'Registered editions: 10001.' in result
    assert 'Distinct works: 1.' in result
    assert 'Distinct registered originals: 1.' in result
    assert 'Registered original bytes, counted once per digest: 100.' in result
    assert 'Edition details: first 2 of 10001.' in result
    assert 'Library editions in no active collection: first 2 of 10001.' in result
    assert 'Duplicate candidate groups: 1.' in result
    assert 'Editions in candidate groups: 10001.' in result
    assert 'Additional edition records sharing an original: 10000.' in result
    assert 'Member editions shown: first 3 of 10001.' in result
    assert 'e00002' in result  # The explicitly bounded third duplicate member.
    assert 'e10000' not in result
    assert len(result) < 15000


def test_each_duplicate_group_is_bounded_and_total_is_complete(library):
    storage, path = library
    with storage.transaction():
        add_edition(storage, 'a', 'e5', digest='b' * 64, mime='text/plain', size=10)
    result = report(path, detail_limit=1)
    assert 'Duplicate candidate groups: 2.' in result
    assert 'Editions in candidate groups: 4.' in result
    duplicates = result.split('Exact-byte duplicate candidates (registered SHA-256)\n', 1)[1]
    assert 'Groups shown: first 1 of 2.' in duplicates
    assert 'SHA-256 ' + 'a' * 64 in duplicates
    assert 'SHA-256 ' + 'b' * 64 not in duplicates


def test_long_metadata_author_samples_and_control_text_have_explicit_bounds(library):
    storage, path = library
    with storage.transaction():
        add_edition(storage, 'empty', 'long', title='Ж' * 4000,
            authors=('Олена\nInvented heading', 'Žan', 'Third', 'Fourth', 'Fifth', 'Hidden sixth', 'Seventh'))
    result = report(path, 'empty', detail_limit=1)
    assert '[first 300 of 4000 characters]' in result
    assert '[first 5 of 7 authors, in stored order]' in result
    assert '"Олена\\nInvented heading"; "Žan"; "Third"; "Fourth"; "Fifth"' in result
    assert '\nInvented heading' not in result
    assert 'Hidden sixth' not in result
    assert len(result) < 12000


def test_cancellation_before_sql_returns_no_partial_report(library):
    _, path = library
    with snapshot(path) as db:
        statements = []
        db.set_trace_callback(statements.append)
        with pytest.raises(TimeoutError, match='cancelled'):
            catalog_report(db, 'a', cancelled=lambda: True)
        assert statements == []


def test_cancellation_interrupts_aggregate_sql_and_cleans_progress_handler(library):
    storage, path = library
    with storage.transaction():
        for i in range(300):
            add_edition(storage, 'empty', f'e{i:04d}', work='one-work')
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 4
    with snapshot(path) as db:
        statements = []
        db.set_trace_callback(statements.append)
        with pytest.raises(TimeoutError, match='cancelled'):
            catalog_report(db, 'empty', cancelled=cancelled)
        assert any(statement.startswith('WITH scoped AS') for statement in statements)
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 305
        assert 'Registered editions: 300.' in catalog_report(db, 'empty', detail_limit=1)


def test_timeout_does_not_return_partial_output_and_reader_remains_usable(library, monkeypatch):
    _, path = library
    times = iter((0.0, 0.0, 0.0, 2.0))
    monkeypatch.setattr(catalog_reports, 'monotonic', lambda: next(times, 2.0))
    with snapshot(path) as db:
        with pytest.raises(TimeoutError, match='timed out'):
            catalog_report(db, 'a', timeout=1)
        assert db.execute('SELECT 42').fetchone()[0] == 42


def test_failing_cancellation_callback_is_preserved_and_handler_removed(library):
    _, path = library
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        if calls >= 4:
            raise RuntimeError('Callback failure')
        return False
    with snapshot(path) as db:
        with pytest.raises(RuntimeError, match='Callback failure'):
            catalog_report(db, 'a', cancelled=cancelled)
        assert db.execute('SELECT 7').fetchone()[0] == 7


@pytest.mark.parametrize('limit', (0, 201, True, 1.5, None))
def test_invalid_detail_limit_rejected(library, limit):
    _, path = library
    with pytest.raises(ValueError, match='detail limit'):
        report(path, detail_limit=limit)


@pytest.mark.parametrize('timeout', (0, -1, 61, True, float('nan'), float('inf'), '10'))
def test_invalid_timeout_rejected(library, timeout):
    _, path = library
    with pytest.raises(ValueError, match='timeout'):
        report(path, timeout=timeout)


def test_invalid_cancel_callback_and_missing_snapshot_rejected(library):
    storage, path = library
    with pytest.raises(ValueError, match='callable'):
        report(path, cancelled=True)
    with pytest.raises(ValueError, match='caller snapshot'):
        catalog_report(storage.db, 'a')
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute('BEGIN')
        with pytest.raises(ValueError, match='foreign keys'):
            catalog_report(db, 'a')


def test_sqlite_errors_are_not_misreported_as_cancellation(library):
    _, path = library
    with snapshot(path) as db:
        def authorizer(operation, table, *_):
            if operation == sqlite3.SQLITE_READ and table == 'page':
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(authorizer)
        with pytest.raises(sqlite3.DatabaseError, match='prohibited'):
            catalog_report(db, 'a')
        db.set_authorizer(None)
        assert 'Registered editions: 4.' in catalog_report(db, 'a')


@pytest.mark.parametrize('signal', ['cancelled', 'timed out'])
def test_stop_or_deadline_at_progress_cleanup_discards_complete_report(library, monkeypatch, signal):
    _, path = library
    state = {'stopped': False, 'time': 0.0}
    monkeypatch.setattr(catalog_reports, 'monotonic', lambda: state['time'])

    class ObserveCleanup:
        def __init__(self, db):
            self.db = db

        def __getattr__(self, name):
            return getattr(self.db, name)

        def set_progress_handler(self, handler, count):
            self.db.set_progress_handler(handler, count)
            if handler is None:
                if signal == 'cancelled':
                    state['stopped'] = True
                else:
                    state['time'] = 2.0

    with snapshot(path) as db:
        before = tuple(db.iterdump())
        with pytest.raises(TimeoutError, match=signal):
            catalog_report(ObserveCleanup(db), 'a',
                           cancelled=lambda: state['stopped'], timeout=1)
        assert state['stopped'] or state['time'] == 2.0
        assert db.execute('SELECT 42').fetchone()[0] == 42
        state.update(stopped=False, time=0.0)
        assert 'Registered editions: 4.' in catalog_report(
            db, 'a', cancelled=lambda: state['stopped'], timeout=1)
        assert tuple(db.iterdump()) == before


def test_late_stop_does_not_replace_primary_report_failure(library):
    _, path = library
    state = {'stopped': False}

    class ObserveCleanup:
        def __init__(self, db):
            self.db = db

        def set_progress_handler(self, handler, count):
            self.db.set_progress_handler(handler, count)
            if handler is None:
                state['stopped'] = True

    primary = ValueError('primary report failure')
    with snapshot(path) as db:
        with pytest.raises(ValueError) as caught:
            with catalog_reports._progress(ObserveCleanup(db),
                    catalog_reports._Budget(lambda: state['stopped'], 10)):
                raise primary
        assert caught.value is primary and state['stopped']
        assert db.execute('SELECT 7').fetchone()[0] == 7


@pytest.mark.parametrize('cleanup_type', [OSError, KeyboardInterrupt],
                         ids=['ordinary-cleanup-error', 'process-control-cleanup'])
def test_primary_report_failure_survives_progress_handler_cleanup_failure(library, cleanup_type):
    _, path = library
    primary = ValueError('primary catalog report failure')
    cleanup = cleanup_type('progress-handler cleanup failed')

    class ObserveCleanup:
        def __init__(self, db):
            self.db = db

        def __getattr__(self, name):
            return getattr(self.db, name)

        def set_progress_handler(self, handler, count):
            self.db.set_progress_handler(handler, count)
            if handler is None:
                raise cleanup

    with snapshot(path) as db:
        if cleanup_type is KeyboardInterrupt:
            with pytest.raises(KeyboardInterrupt) as caught:
                with catalog_reports._progress(ObserveCleanup(db),
                        catalog_reports._Budget(lambda: False, 10)):
                    raise primary
            assert caught.value is cleanup
            assert any('Catalog operation also failed before progress-handler cleanup: ValueError' in note
                       for note in cleanup.__notes__)
        else:
            with pytest.raises(ValueError) as caught:
                with catalog_reports._progress(ObserveCleanup(db),
                        catalog_reports._Budget(lambda: False, 10)):
                    raise primary
            assert caught.value is primary
            assert any('SQLite progress-handler cleanup also failed: OSError' in note
                       for note in primary.__notes__)
        # The handler was actually removed before the injected cleanup error.
        assert db.execute('SELECT 11').fetchone()[0] == 11


@pytest.mark.parametrize('cleanup_stage', ['rollback', 'close', 'both'])
@pytest.mark.parametrize(
    ('primary_type', 'cleanup_type', 'cleanup_wins'),
    [
        (ValueError, OSError, False),
        (ValueError, KeyboardInterrupt, True),
        (KeyboardInterrupt, SystemExit, False),
    ],
    ids=['ordinary-primary-ordinary-cleanup',
         'ordinary-primary-process-control-cleanup',
         'process-control-primary-process-control-cleanup'],
)
def test_application_read_preserves_primary_report_failure_when_teardown_fails(
        tmp_path, monkeypatch, cleanup_stage, primary_type, cleanup_type, cleanup_wins):
    app = LibraryApp(tmp_path / 'application-data')
    with closing(Storage(app.database, schema_version=application_module.CURRENT_SCHEMA_VERSION)) as storage:
        with storage.transaction():
            storage.db.execute('INSERT INTO workspace VALUES(?)', ('a',))
            storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)',
                               ('a', 'Main library'))
            add_edition(storage, 'a', 'e1', title='Retained source', authors=('Author',))

    primary = primary_type('primary catalog report failure')
    rollback_cleanup = cleanup_type('rollback cleanup failure')
    close_cleanup = cleanup_type('close cleanup failure')
    real_connect = application_module.sqlite3.connect
    observed = {}

    class FailingConnection:
        def __init__(self, inner):
            object.__setattr__(self, '_inner', inner)
            object.__setattr__(self, 'calls', [])

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def __setattr__(self, name, value):
            if name in ('_inner', 'calls'):
                object.__setattr__(self, name, value)
            else:
                setattr(self._inner, name, value)

        def rollback(self):
            self.calls.append('rollback')
            self._inner.rollback()
            if cleanup_stage in ('rollback', 'both'):
                raise rollback_cleanup

        def close(self):
            self.calls.append('close')
            self._inner.close()
            if cleanup_stage in ('close', 'both'):
                raise close_cleanup

    def connect(*args, **kwargs):
        connection = FailingConnection(real_connect(*args, **kwargs))
        observed['connection'] = connection
        return connection

    def fail_report(*args, **kwargs):
        raise primary

    with monkeypatch.context() as scoped:
        scoped.setattr(application_module.sqlite3, 'connect', connect)
        scoped.setattr(catalog_reports, 'catalog_report', fail_report)
        expected_cleanup = (rollback_cleanup if cleanup_stage in ('rollback', 'both')
                            else close_cleanup)
        expected = expected_cleanup if cleanup_wins else primary
        with pytest.raises(type(expected)) as caught:
            app.catalog_report('a')

    assert caught.value is expected
    connection = observed['connection']
    assert connection.calls == ['rollback', 'close']
    with pytest.raises(sqlite3.ProgrammingError):
        connection._inner.execute('SELECT 1')

    if cleanup_wins:
        assert any('Database read operation also failed: ValueError' in note
                   for note in expected.__notes__)
        if cleanup_stage == 'both':
            assert any('Database read close cleanup also failed: ' + type(close_cleanup).__name__ in note
                       for note in expected.__notes__)
    else:
        notes = tuple(primary.__notes__)
        if cleanup_stage in ('rollback', 'both'):
            assert any('Database read rollback cleanup also failed: ' + type(rollback_cleanup).__name__ in note
                       for note in notes)
        if cleanup_stage in ('close', 'both'):
            assert any('Database read close cleanup also failed: ' + type(close_cleanup).__name__ in note
                       for note in notes)

    # A failed read snapshot must not poison the next ordinary catalog read.
    assert 'Registered editions: 1.' in app.catalog_report('a')

def test_read_closes_connection_when_interrupted_after_connect_returns(tmp_path, monkeypatch):
    import sys

    app = LibraryApp(tmp_path / 'application-data')
    real_connect = application_module.sqlite3.connect
    state = {'armed': False, 'connection': None}

    class ObservedConnection:
        def __init__(self, inner):
            object.__setattr__(self, '_inner', inner)
            object.__setattr__(self, 'calls', [])

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def __setattr__(self, name, value):
            if name in ('_inner', 'calls'):
                object.__setattr__(self, name, value)
            else:
                setattr(self._inner, name, value)

        def rollback(self):
            self.calls.append('rollback')
            self._inner.rollback()

        def close(self):
            self.calls.append('close')
            self._inner.close()

    def connect(*args, **kwargs):
        connection = ObservedConnection(real_connect(*args, **kwargs))
        state['connection'] = connection
        state['armed'] = True
        return connection

    read_code = LibraryApp.read.__wrapped__.__code__

    def interrupt_after_connect(frame, event, arg):
        if frame.f_code is read_code and event == 'line' and state['armed']:
            state['armed'] = False
            raise KeyboardInterrupt('interrupted after read connection assignment')
        return interrupt_after_connect

    previous_trace = sys.gettrace()
    with monkeypatch.context() as scoped:
        scoped.setattr(application_module.sqlite3, 'connect', connect)
        sys.settrace(interrupt_after_connect)
        try:
            with pytest.raises(KeyboardInterrupt, match='after read connection assignment'):
                with app.read():
                    pytest.fail('The read context must not yield after interruption.')
        finally:
            sys.settrace(previous_trace)

    connection = state['connection']
    assert connection.calls == ['rollback', 'close']
    with pytest.raises(sqlite3.ProgrammingError):
        connection._inner.execute('SELECT 1')
    with app.read() as db:
        assert db.execute('SELECT 7').fetchone()[0] == 7


def test_read_preserves_all_cleanup_notes_when_process_control_is_promoted(
        tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'application-data')
    primary = ValueError('primary read failure')
    progress_error = OSError('progress-handler removal failed')
    rollback_error = OSError('rollback failed')
    close_interrupt = KeyboardInterrupt('close interrupted')
    real_connect = application_module.sqlite3.connect
    observed = {}

    class Budget:
        @staticmethod
        def stopped():
            return False

        @staticmethod
        def check():
            return None

    class FailingConnection:
        def __init__(self, inner):
            object.__setattr__(self, '_inner', inner)
            object.__setattr__(self, 'calls', [])

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def __setattr__(self, name, value):
            if name in ('_inner', 'calls'):
                object.__setattr__(self, name, value)
            else:
                setattr(self._inner, name, value)

        def set_progress_handler(self, handler, count):
            if handler is None:
                self.calls.append('progress-handler-removal')
            self._inner.set_progress_handler(handler, count)
            if handler is None:
                raise progress_error

        def rollback(self):
            self.calls.append('rollback')
            self._inner.rollback()
            raise rollback_error

        def close(self):
            self.calls.append('close')
            self._inner.close()
            raise close_interrupt

    def connect(*args, **kwargs):
        connection = FailingConnection(real_connect(*args, **kwargs))
        observed['connection'] = connection
        return connection

    with monkeypatch.context() as scoped:
        scoped.setattr(application_module.sqlite3, 'connect', connect)
        with pytest.raises(KeyboardInterrupt) as caught:
            with app.read(budget=Budget()):
                raise primary

    assert caught.value is close_interrupt
    connection = observed['connection']
    assert connection.calls == ['progress-handler-removal', 'rollback', 'close']
    notes = tuple(close_interrupt.__notes__)
    assert any(
        'Earlier database read cleanup (progress-handler removal) also failed: OSError' in note
        for note in notes
    )
    assert any(
        'Database read rollback cleanup also failed: OSError' in note
        for note in notes
    )
    assert any('Database read operation also failed: ValueError' in note for note in notes)
    with pytest.raises(sqlite3.ProgrammingError):
        connection._inner.execute('SELECT 1')
    with app.read() as db:
        assert db.execute('SELECT 7').fetchone()[0] == 7

def test_read_preserves_connection_open_failure_without_teardown(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'application-data')
    failure = OSError('SQLite connection open failed')

    def fail_connect(*args, **kwargs):
        raise failure

    monkeypatch.setattr(application_module.sqlite3, 'connect', fail_connect)
    with pytest.raises(OSError) as caught:
        with app.read():
            pytest.fail('The read context must not yield when connection creation fails.')
    assert caught.value is failure
