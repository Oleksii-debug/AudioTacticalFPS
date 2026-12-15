"""Exercise durable import queue state independently of native extractors."""
from contextlib import contextmanager, closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest
from carr_library.catalog.membership import Catalog
from carr_library.ingest import batches
from carr_library.ingest.worker import _publication_state
from carr_library.storage.revisions import Page, Storage


class LocalCatalog:
    def __init__(self, root):
        self.root = root
        # Completed journal rows now require a real sealed publication. Keep
        # the canonical schema even though these tests do not run extractors.
        with closing(Storage(root / 'catalog.sqlite', schema_version=5)):
            pass

    @contextmanager
    def read(self, workspace):
        with closing(sqlite3.connect(self.root / 'catalog.sqlite')) as db:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN')
            yield db


@pytest.fixture
def store(tmp_path, monkeypatch):
    value = batches.ImportBatchStore(LocalCatalog(tmp_path))
    # Authorization and child-worker responses are separate integration tests.
    monkeypatch.setattr(value, '_authorize', lambda *args: None)
    def missing(*args):
        raise FileNotFoundError
    monkeypatch.setattr(batches, 'load_request', missing)
    yield value
    with closing(sqlite3.connect(tmp_path / 'catalog.sqlite')) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def _catalog(db, workspace):
    if not db.execute('SELECT 1 FROM workspace WHERE id=?', (workspace,)).fetchone():
        db.execute('INSERT INTO workspace VALUES(?)', (workspace,))
        db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)',
                   (workspace, workspace))
    return Catalog(db, workspace)


def publish_fixture_rows(store, record, rows):
    """Publish synthetic queue evidence through the real schema and storage.

    No parsing or OCR is claimed. Keep the legacy minimal result so journal
    reconciliation must independently find its exact seal and request receipt.
    """
    requests = {}
    with closing(Storage(store.root / 'catalog.sqlite', schema_version=5)) as storage:
        with storage.transaction():
            db = storage.db
            catalog = _catalog(db, record['workspace'])
            for item in rows:
                metadata = batches._copy(store._metadata(item, record))
                catalog.add_work(item['work_id'], metadata['title'], metadata['authors'])
                catalog.add_edition(item['edition_id'], item['work_id'], item['manifest'],
                    language=metadata['language'], edition=metadata['edition'], volume=metadata['volume'])
                for collection in record['collections']:
                    if not db.execute('SELECT 1 FROM catalog_collection WHERE workspace=? AND id=?',
                                      (record['workspace'], collection)).fetchone():
                        catalog.create_collection(collection, collection)
                    catalog.assign(collection, item['edition_id'])
                revision = sha256(item['request_id'].encode('utf-8')).hexdigest()
                storage.stage_revision(record['workspace'], item['edition_id'], revision,
                    item['manifest']['sha256'], batches.canonical(record['config']),
                    [Page('Synthetic queue-state fixture: ' + item['file'])])
                db.execute('INSERT INTO source_metadata VALUES(?,?,?,?,?,?,?)',
                    (record['workspace'], item['edition_id'], revision,
                     '; '.join(metadata['authors']) or None, metadata['title'] or 'Unknown title',
                     metadata['volume'], metadata['edition']))
                request = dict(version=1, request_id=item['request_id'], data_dir=str(store.root),
                    workspace=record['workspace'], source=item['source'], metadata=metadata,
                    config=record['config'], expected_manifest=item['manifest'],
                    asset_sha256=item['manifest']['sha256'], job=revision, attempt=uuid4().hex,
                    state='complete', result=dict(state='complete', edition=item['edition_id']))
                proof = _publication_state(db, request, revision)
                assert proof['completed'] == 1
                db.execute('INSERT INTO import_publication VALUES(?,?,?,?)',
                           (revision, item['request_id'], request['attempt'], proof['sha256']))
                requests[item['request_id']] = request
    return requests


def row(root, index, state='queued'):
    text = f'Ґрунт, čítanie, source {index}'.encode('utf-8')
    path = root / f'Книга-{index}-ľšč.txt'
    path.write_bytes(text)
    return dict(row_id=uuid4().hex, work_id=uuid4().hex, edition_id=uuid4().hex,
        request_id=uuid4().hex, source=str(path), file=path.name, title=path.stem,
        state=state, message='', manifest=dict(sha256=sha256(text).hexdigest(),
        mime='text/plain', size=len(text)), duplicate_of=None, result=None)


def saved(store, states=('queued',), *, paused=False):
    record = dict(version=1, batch_id=uuid4().hex, data_dir=str(store.root),
        workspace='library-one', created=batches._now(), updated=batches._now(),
        state='queued', collections=[], recursive=True,
        config=batches.config_dict(batches.Config()),
        rows=[row(store.root, i, state) for i, state in enumerate(states)],
        counts={}, total=0)
    # A completed row must carry its own publication identity. Keep these
    # fixtures valid so the tests reach the summary/count invariant under test.
    for item in record['rows']:
        if item['state'] == 'complete':
            item['result'] = dict(state='complete', edition=item['edition_id'],
                workspace=record['workspace'], asset=item['manifest']['sha256'])
    completed = [item for item in record['rows'] if item['state'] == 'complete']
    if completed:
        publish_fixture_rows(store, record, completed)
    store._store(record, paused=paused)
    return record


@pytest.mark.parametrize('states,paused,wrong', [
    (('queued',), False, 'complete'),
    (('queued',), True, 'running'),
    (('running', 'queued'), False, 'paused'),
    (('failed',), False, 'queued'),
    (('quarantined',), False, 'complete'),
    (('complete',), False, 'attention'),
    (('duplicate', 'excluded'), False, 'paused'),
    ((), False, 'running'),
])
def test_saved_summary_cannot_disagree_with_row_states(store, states, paused, wrong):
    record = saved(store, states, paused=paused)
    path = store._path(record['batch_id'])
    record['state'] = wrong
    path.write_text(json.dumps(record), encoding='utf-8')
    with pytest.raises(ValueError, match='state differs'):
        store._load(record['batch_id'])


@pytest.mark.parametrize('field', ['source', 'file', 'title', 'message', 'duplicate_of'])
def test_saved_row_strings_require_persistable_unicode(store, field):
    record = saved(store)
    record['rows'][0][field] = (str(store.root) + '/bad\ud800.txt' if field == 'source' else 'bad\ud800')
    path = store._path(record['batch_id'])
    path.write_text(json.dumps(record, ensure_ascii=True), encoding='utf-8')
    original = path.read_bytes()
    with pytest.raises(ValueError, match='Invalid import batch journal file'):
        store._load(record['batch_id'])
    assert path.read_bytes() == original


def test_valid_unicode_and_pause_round_trip(store):
    record = saved(store, ('queued', 'queued'), paused=True)
    assert store._load(record['batch_id']) == record
    assert store.list(record['workspace'])[0]['state'] == 'paused'
    assert all(Path(row['source']).read_bytes() for row in record['rows'])


@pytest.mark.parametrize('remaining,expected', [(1, 'paused'), (0, 'complete')])
def test_external_completion_preserves_pause_until_no_queued_rows(store, monkeypatch, remaining, expected):
    record = saved(store, ('queued',) * (1 + remaining), paused=True)
    target = record['rows'][0]
    request = publish_fixture_rows(store, record, [target])[target['request_id']]
    def load(root, request_id):
        if request_id == target['request_id']:
            return request
        raise FileNotFoundError
    monkeypatch.setattr(batches, 'load_request', load)
    path = store._path(record['batch_id'])
    before = path.read_bytes()
    observed = store.get(record['workspace'], record['batch_id'])
    assert observed['state'] == expected
    assert observed['counts']['complete'] == 1
    assert observed['counts']['queued'] == remaining
    assert store.list(record['workspace'])[0]['state'] == expected
    assert path.read_bytes() == before


@pytest.mark.parametrize('publication', ('missing', 'foreign-request'))
def test_external_completion_requires_its_own_sealed_publication(store, monkeypatch, publication):
    record = saved(store, ('queued',), paused=True)
    target = record['rows'][0]
    request = dict(state='complete', workspace=record['workspace'], source=target['source'],
        metadata=batches._copy(store._metadata(target, record)), config=record['config'],
        expected_manifest=target['manifest'],
        result=dict(state='complete', edition=target['edition_id']))
    if publication == 'foreign-request':
        publish_fixture_rows(store, record, [dict(target, request_id=uuid4().hex)])
    monkeypatch.setattr(batches, 'load_request', lambda *_: request)
    path = store._path(record['batch_id'])
    before = path.read_bytes()
    with store.app.read(record['workspace']) as db:
        catalog_before = tuple(db.iterdump())
    for action in (lambda: store.get(record['workspace'], record['batch_id']),
                   lambda: store.list(record['workspace']),
                   lambda: store.run(record['workspace'], record['batch_id'], cancelled=lambda: True)):
        with pytest.raises(ValueError, match='sealed publication'):
            action()
        assert path.read_bytes() == before
    with store.app.read(record['workspace']) as db:
        assert tuple(db.iterdump()) == catalog_before


@pytest.mark.parametrize('state', ['failed', 'quarantined'])
@pytest.mark.parametrize('other_duplicate', [False, True])
def test_no_retry_does_not_prepare_or_reclassify_failed_rows(store, monkeypatch, state, other_duplicate):
    record = saved(store, (state,))
    item = record['rows'][0]
    item.update(message='previous diagnostic', result=dict(state=state, message='previous diagnostic'))
    store._store(record)
    if other_duplicate:
        with closing(Storage(store.root / 'catalog.sqlite', schema_version=5)) as storage:
            with storage.transaction():
                catalog = _catalog(storage.db, record['workspace'])
                catalog.add_work('another-work', 'Existing synthetic edition')
                catalog.add_edition('another-edition', 'another-work', item['manifest'])
    called = []
    def prepare(*args, **kwargs):
        called.append(True)
        raise ValueError('unexpected new preflight')
    monkeypatch.setattr(batches, 'prepare_request', prepare)
    final = store.run(record['workspace'], record['batch_id'], retry_failed=False)
    assert called == []
    assert final['rows'][0] == item
    assert final['state'] == 'attention'
    if not other_duplicate:
        explicit = store.run(record['workspace'], record['batch_id'], retry_failed=True)
        assert called == [True]
        assert explicit['rows'][0]['message'] == 'unexpected new preflight'
    else:
        explicit = store.run(record['workspace'], record['batch_id'], retry_failed=True)
        assert explicit['rows'][0]['state'] == 'duplicate'


def test_plain_plan_cannot_create_unlistable_number_of_journals(store, monkeypatch):
    from carr_library.ingest import batch_scan
    first = saved(store, ('complete',))
    second = saved(store, ('complete',))
    monkeypatch.setattr(batches, 'MAX_BATCHES', 2)
    monkeypatch.setattr(batch_scan, 'scan_paths', lambda *args, **kwargs: ())
    assert len(store.list(first['workspace'])) == 2
    before = {path.name: path.read_bytes() for path in store._directory().glob('*.json')}
    with pytest.raises(ValueError, match='count limit'):
        store.plan(first['workspace'], [store.root])
    assert {path.name: path.read_bytes() for path in store._directory().glob('*.json')} == before
    assert len(store.list(first['workspace'])) == 2
    assert first['batch_id'] != second['batch_id']


@pytest.mark.parametrize('field,value', [
    ('state', 'queued'), ('edition', 'other-edition'),
    ('workspace', 'other-library'), ('asset', '0' * 64),
])
def test_completed_fixture_rejects_mismatched_publication(store, field, value):
    record = saved(store, ('complete',))
    path = store._path(record['batch_id'])
    before = path.read_bytes()
    record['rows'][0]['result'][field] = value
    with pytest.raises(ValueError, match='result differs from its row identity'):
        store._store(record)
    assert path.read_bytes() == before


def test_completed_fixture_rejects_missing_publication(store):
    record = saved(store, ('complete',))
    path = store._path(record['batch_id'])
    before = path.read_bytes()
    record['rows'][0]['result'] = None
    with pytest.raises(ValueError, match='result differs from its row identity'):
        store._store(record)
    assert path.read_bytes() == before
