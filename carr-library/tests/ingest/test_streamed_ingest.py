from contextlib import closing, contextmanager
from hashlib import sha256
import json
import sqlite3

import pytest

from carr_library.ingest.pipeline import canonical, digest, IngestError
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile, FRAGMENT_CHARS
from carr_library.ingest.source_profiles import LargeTextProfile
from carr_library.storage.revisions import Storage


@pytest.fixture
def local(tmp_path):
    storage = Storage(tmp_path / 'library.sqlite')
    ingest = StreamedTextIngest(tmp_path / 'imports.sqlite', storage, profile=TextProfile())
    path = tmp_path / 'book.txt'
    path.write_text('First\r\n' + 'x' * FRAGMENT_CHARS + '\fДруге джерело', encoding='utf-8', newline='')
    try:
        yield path, storage, ingest
    finally:
        ingest.close()
        storage.close()


def test_streamed_resume_uses_existing_journal_and_atomic_logical_fragments(local):
    path, storage, ingest = local
    job = ingest.start('A', 'edition', path.parent, path.name)
    assert ingest.start('A', 'edition', path.parent, path.name) == job
    result = ingest.run('A', job, path.parent, path.name, max_steps=1)
    assert result['state'] == 'pending' and result['completed'] == 1
    assert storage.db.execute('SELECT 1 FROM active_page').fetchone() is None
    with pytest.raises(ValueError):
        ingest.inspect('B', job)
    ingest.close()
    ingest.db = sqlite3.connect(path.parent / 'imports.sqlite', isolation_level=None)
    ingest.db.row_factory = sqlite3.Row
    ingest.db.execute('PRAGMA foreign_keys=ON')
    result = ingest.run('A', job, path.parent, path.name)
    assert result['state'] == 'complete' and result['completed'] == result['total'] == 3
    pages = tuple(storage.db.execute('SELECT physical,raw FROM active_page ORDER BY ordinal'))
    assert all(item[0] is None for item in pages)
    assert pages[0][1] + pages[1][1] + '\f' + pages[2][1] == path.read_bytes().decode('utf-8')
    assert ingest.run('A', job, path.parent, path.name)['state'] == 'complete'
    assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1


def test_cancel_preserves_checkpoints_and_retry_revalidates_everything(local):
    path, storage, ingest = local
    job = ingest.start('A', 'edition', path.parent, path.name)
    ingest.run('A', job, path.parent, path.name, max_steps=1)
    assert ingest.run('A', job, path.parent, path.name, cancelled=lambda: True)['state'] == 'cancelled'
    assert ingest.inspect('A', job)['completed'] == 1
    assert storage.db.execute('SELECT 1 FROM revision').fetchone() is None
    ingest.retry('A', job)
    assert ingest.run('A', job, path.parent, path.name)['state'] == 'complete'


@pytest.mark.parametrize('change', ['text', 'offset', 'extra', 'sequence'])
def test_self_consistent_checkpoint_tampering_cannot_become_source_evidence(local, change):
    path, storage, ingest = local
    job = ingest.start('A', 'edition', path.parent, path.name)
    ingest.run('A', job, path.parent, path.name, max_steps=1)
    row = ingest.db.execute('SELECT payload FROM checkpoint WHERE job=?', (job,)).fetchone()
    value = json.loads(row[0])
    if change == 'text':
        value['raw_text'] = 'invented text'
    elif change == 'offset':
        value['provenance']['offset'] = 1
    elif change == 'extra':
        value['provenance']['approved'] = True
    else:
        ingest.db.execute('UPDATE checkpoint SET ordinal=2 WHERE job=?', (job,))
    raw = canonical(value)
    ingest.db.execute('UPDATE checkpoint SET payload=?,digest=? WHERE job=?', (raw, digest(raw), job))
    with pytest.raises(IngestError):
        ingest.run('A', job, path.parent, path.name)
    assert storage.db.execute('SELECT 1 FROM revision').fetchone() is None


def test_changed_source_and_configuration_do_not_retarget_a_partial_job(local):
    path, storage, ingest = local
    job = ingest.start('A', 'edition', path.parent, path.name)
    ingest.run('A', job, path.parent, path.name, max_steps=1)
    original = path.read_bytes()
    path.write_bytes(original[:-1] + b'X')
    with pytest.raises(ValueError):
        ingest.run('A', job, path.parent, path.name)
    path.write_bytes(original)
    ingest.profile = TextProfile(70 * 1024**2)
    with pytest.raises(ValueError):
        ingest.retry('A', job)
    assert storage.db.execute('SELECT 1 FROM revision').fetchone() is None


def test_real_publication_failure_preserves_resumable_checkpoints(local, monkeypatch):
    path, storage, ingest = local
    job = ingest.start('A', 'edition', path.parent, path.name)
    publish = storage.publish_revision
    def failed(*args):
        raise OSError('injected disk full')
    monkeypatch.setattr(storage, 'publish_revision', failed)
    with pytest.raises(OSError):
        ingest.run('A', job, path.parent, path.name)
    assert ingest.inspect('A', job)['completed'] == 3
    assert storage.db.execute('SELECT 1 FROM revision').fetchone() is None
    monkeypatch.setattr(storage, 'publish_revision', publish)
    ingest.retry('A', job)
    assert ingest.run('A', job, path.parent, path.name)['state'] == 'complete'


def test_cross_database_crash_after_commit_recovers_without_republishing(local, monkeypatch):
    path, storage, ingest = local
    job = ingest.start('A', 'edition', path.parent, path.name)
    publish = storage.publish_revision
    def crashed(*args):
        publish(*args)
        raise KeyboardInterrupt('after durable publication')
    monkeypatch.setattr(storage, 'publish_revision', crashed)
    with pytest.raises(KeyboardInterrupt):
        ingest.run('A', job, path.parent, path.name)
    assert ingest.inspect('A', job)['state'] == 'pending'
    monkeypatch.setattr(storage, 'publish_revision', lambda *_: pytest.fail('must recover exact existing publication'))
    assert ingest.run('A', job, path.parent, path.name)['state'] == 'complete'
    assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1


def test_new_active_revision_is_never_overwritten_by_stale_streamed_work(local):
    path, storage, ingest = local
    original = path.read_bytes()
    first = ingest.start('A', 'edition', path.parent, path.name)
    path.write_bytes(b'New independent revision')
    second = ingest.start('A', 'edition', path.parent, path.name)
    assert ingest.run('A', second, path.parent, path.name)['state'] == 'complete'
    path.write_bytes(original)
    assert ingest.run('A', first, path.parent, path.name)['state'] == 'conflict'
    assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == second


@pytest.mark.parametrize('change', ['field_bool', 'field_float', 'offset_bool', 'offset_float', 'verified_int'])
def test_streamed_checkpoint_preserves_exact_json_types_and_recovers(local, change):
    path, storage, ingest = local
    original = path.read_bytes()
    job = ingest.start('A', 'edition', path.parent, path.name)
    result = ingest.run('A', job, path.parent, path.name, max_steps=1)
    assert result['state'] == 'pending' and result['completed'] == 1
    saved = ingest.db.execute('SELECT payload, digest FROM checkpoint WHERE job=? AND ordinal=1',
                              (job,)).fetchone()
    value = json.loads(saved['payload'])
    assert value['provenance']['field'] == 1 and value['provenance']['offset'] == 0
    if change == 'field_bool':
        value['provenance']['field'] = True
    elif change == 'field_float':
        value['provenance']['field'] = 1.0
    elif change == 'offset_bool':
        value['provenance']['offset'] = False
    elif change == 'offset_float':
        value['provenance']['offset'] = 0.0
    else:
        value['printed_label_verified'] = 0
    # Python equality does not preserve JSON numeric/boolean identity.
    assert value == json.loads(saved['payload'])
    payload = canonical(value)
    assert payload != saved['payload']
    ingest.db.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1',
                      (payload, digest(payload), job))
    with pytest.raises(IngestError, match='streamed checkpoint differs from exact original bytes'):
        ingest.run('A', job, path.parent, path.name)
    assert ingest.inspect('A', job)['state'] == 'failed'
    assert storage.db.execute('SELECT 1 FROM revision').fetchone() is None
    assert path.read_bytes() == original
    # Restore the exact synthetic checkpoint, retry the same job, and verify
    # publication consumes the original Unicode text exactly once.
    ingest.db.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1',
                      (saved['payload'], saved['digest'], job))
    ingest.retry('A', job)
    assert ingest.run('A', job, path.parent, path.name)['state'] == 'complete'
    pages = tuple(storage.db.execute('SELECT raw FROM active_page ORDER BY ordinal'))
    assert pages[0][0] + pages[1][0] + '\f' + pages[2][0] == original.decode('utf-8')
    assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
    assert path.read_bytes() == original


@pytest.mark.parametrize('profile', [TextProfile(), LargeTextProfile()], ids=['v1', 'v2'])
@pytest.mark.parametrize('point', ['after-source', 'transaction-entry', 'after-insert'])
@pytest.mark.parametrize('existing', [False, True], ids=['new', 'retained'])
def test_streamed_start_stop_never_admits_or_changes_job(tmp_path, monkeypatch, profile, point, existing):
    source = tmp_path / 'Ґанок.txt'
    original = ('Ґанок\r\n' + 'x' * FRAGMENT_CHARS + '\fľšč\r\n').encode('utf-8')
    source.write_bytes(original)
    original_hash = sha256(original).hexdigest()
    journal = tmp_path / 'imports.sqlite'
    catalog = tmp_path / 'library.sqlite'
    storage = Storage(catalog)
    ingest = StreamedTextIngest(journal, storage, profile=profile)
    try:
        if existing:
            key = ingest.start('library', 'edition', tmp_path, source.name)
            result = ingest.run('library', key, tmp_path, source.name, max_steps=1)
            assert result['state'] == 'pending' and result['completed'] == 1
        def snapshot(connection):
            return (tuple(tuple(row) for row in connection.execute('SELECT * FROM job ORDER BY id')),
                    tuple(tuple(row) for row in connection.execute('SELECT * FROM checkpoint ORDER BY job,ordinal')))
        before = snapshot(ingest.db)
        stopped = False
        def cancelled():
            return stopped
        with monkeypatch.context() as patch:
            if point == 'after-source':
                original_source = ingest._source
                def after_source(*args, **kwargs):
                    nonlocal stopped
                    result = original_source(*args, **kwargs)
                    stopped = True
                    return result
                patch.setattr(ingest, '_source', after_source)
            elif point == 'transaction-entry':
                original_transaction = ingest.transaction
                @contextmanager
                def after_entry():
                    nonlocal stopped
                    with original_transaction():
                        stopped = True
                        yield
                patch.setattr(ingest, 'transaction', after_entry)
            else:
                original_job = ingest._job
                def after_insert(*args):
                    nonlocal stopped
                    result = original_job(*args)
                    stopped = True
                    return result
                patch.setattr(ingest, '_job', after_insert)
            with pytest.raises(InterruptedError):
                ingest.start('library', 'edition', tmp_path, source.name, cancelled=cancelled)
        assert stopped and not ingest.db.in_transaction
        assert snapshot(ingest.db) == before
        with closing(sqlite3.connect(journal)) as reopened:
            assert snapshot(reopened) == before
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert sha256(source.read_bytes()).hexdigest() == original_hash
        resumed_key = ingest.start('library', 'edition', tmp_path, source.name)
        if existing:
            assert resumed_key == key
        result = ingest.run('library', resumed_key, tmp_path, source.name)
        assert result['state'] == 'complete' and result['completed'] == result['total'] == 3
        if existing:
            assert snapshot(ingest.db)[1][0] == before[1][0]
        storage.check()
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
    finally:
        ingest.close()
        storage.close()
    with closing(sqlite3.connect(catalog)) as reopened:
        pages = [row[0] for row in reopened.execute('SELECT raw FROM page ORDER BY ordinal')]
        assert (pages[0] + pages[1] + '\f' + pages[2]).encode('utf-8') == original
        assert reopened.execute('SELECT count(*) FROM sealed').fetchone() == (1,)
    with closing(sqlite3.connect(journal)) as reopened:
        assert reopened.execute('SELECT state FROM job').fetchall() == [('complete',)]
    assert source.read_bytes() == original


@pytest.mark.parametrize('profile', [TextProfile(), LargeTextProfile()], ids=['v1', 'v2'])
def test_streamed_validation_failure_releases_reader_before_reopen(tmp_path, profile):
    journal = tmp_path / 'imports.sqlite'
    catalog = tmp_path / 'library.sqlite'
    path = tmp_path / 'Ґанок.txt'
    original = ('First\r\n' + 'x' * FRAGMENT_CHARS + '\fДруге джерело').encode('utf-8')
    path.write_bytes(original)
    with closing(Storage(catalog)) as storage:
        with closing(StreamedTextIngest(journal, storage, profile=profile)) as ingest:
            job = ingest.start('A', 'edition', path.parent, path.name)
            result = ingest.run('A', job, path.parent, path.name, max_steps=2)
            assert result['state'] == 'pending' and result['completed'] == 2
            saved = ingest.db.execute('SELECT payload,digest FROM checkpoint WHERE job=? AND ordinal=1', (job,)).fetchone()
            value = json.loads(saved['payload'])
            value['raw_text'] += 'corrupt'
            payload = canonical(value)
            ingest.db.execute('UPDATE checkpoint SET payload=?,digest=? WHERE job=? AND ordinal=1', (payload, digest(payload), job))
            with pytest.raises(IngestError, match='streamed checkpoint differs from exact original bytes') as retained:
                ingest.run('A', job, path.parent, path.name)
            assert ingest.inspect('A', job)['state'] == 'failed'
            assert not ingest.db.in_transaction
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        # Keep the error and its traceback alive across connection close. The
        # unfinished SQLite cursor must not retain a shared lock on the journal.
        assert retained.value.__traceback__ is not None
        with closing(sqlite3.connect(journal, timeout=0, isolation_level=None)) as fresh:
            fresh.execute('UPDATE checkpoint SET payload=?,digest=? WHERE job=? AND ordinal=1', (saved['payload'], saved['digest'], job))
            assert fresh.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        with closing(StreamedTextIngest(journal, storage, profile=profile)) as reopened:
            reopened.retry('A', job)
            assert reopened.run('A', job, path.parent, path.name)['state'] == 'complete'
            assert reopened.run('A', job, path.parent, path.name)['state'] == 'complete'
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
            pages = [row[0] for row in storage.db.execute('SELECT raw FROM active_page ORDER BY ordinal')]
            assert (pages[0] + pages[1] + '\f' + pages[2]).encode('utf-8') == original
            assert path.read_bytes() == original
            storage.check()
        assert retained.value.__traceback__ is not None
