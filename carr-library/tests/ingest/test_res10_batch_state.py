"""Exercise durable import queue state independently of native extractors."""
from contextlib import contextmanager, closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest
from carr_library.ingest import batches


class LocalCatalog:
    def __init__(self, root):
        self.root = root
        with closing(sqlite3.connect(root / 'catalog.sqlite')) as db:
            db.execute('CREATE TABLE catalog_edition(workspace TEXT,id TEXT,asset TEXT)')
            db.commit()

    @contextmanager
    def read(self, workspace):
        with closing(sqlite3.connect(self.root / 'catalog.sqlite')) as db:
            yield db


@pytest.fixture
def store(tmp_path, monkeypatch):
    value = batches.ImportBatchStore(LocalCatalog(tmp_path))
    # Authorization and child-worker responses are separate integration tests.
    monkeypatch.setattr(value, '_authorize', lambda *args: None)
    def missing(*args):
        raise FileNotFoundError
    monkeypatch.setattr(batches, 'load_request', missing)
    return value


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
    result = dict(state='complete', edition=target['edition_id'])
    request = dict(state='complete', workspace=record['workspace'], source=target['source'],
        metadata=batches._copy(store._metadata(target, record)), config=record['config'],
        expected_manifest=target['manifest'], result=result)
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


@pytest.mark.parametrize('state', ['failed', 'quarantined'])
@pytest.mark.parametrize('other_duplicate', [False, True])
def test_no_retry_does_not_prepare_or_reclassify_failed_rows(store, monkeypatch, state, other_duplicate):
    record = saved(store, (state,))
    item = record['rows'][0]
    item.update(message='previous diagnostic', result=dict(state=state, message='previous diagnostic'))
    store._store(record)
    if other_duplicate:
        with closing(sqlite3.connect(store.root / 'catalog.sqlite')) as db:
            db.execute('INSERT INTO catalog_edition VALUES(?,?,?)',
                (record['workspace'], 'another-edition', item['manifest']['sha256']))
            db.commit()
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
