"""Private import batch journals: unambiguous snapshots and paused-state edits."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.audio import jobs
from carr_library.ingest import batches
from carr_library.ingest.scan_pages import BATCH_SCAN_SCHEMA


def make_record(store, version=1):
    batch_id = uuid4().hex
    rows = []
    for number, state in enumerate(('complete', 'queued', 'queued', 'excluded')):
        name = f'книга-{number}-č.txt'
        data = name.encode('utf-8')
        source = store.root / name
        source.write_bytes(data)
        edition_id = uuid4().hex
        rows.append(dict(row_id=uuid4().hex, work_id=uuid4().hex,
                         edition_id=edition_id, request_id=uuid4().hex,
                         source=str(source), file=name, title=source.stem,
                         state=state, message='', duplicate_of=None,
                         manifest=dict(sha256=sha256(data).hexdigest(),
                                       mime='text/plain', size=len(data)),
                         result=dict(state='complete', edition=edition_id,
                                     details={'page': 1, 'quality': 0.75,
                                              'labels': ['ї', 'č']})
                         if state == 'complete' else None))
    record = dict(version=version, batch_id=batch_id, data_dir=str(store.root),
                  workspace='бібліотека-A', created='2026-01-01T00:00:00Z',
                  updated='2026-01-01T00:00:00Z', state='paused',
                  collections=['книги'], recursive=True, config={}, rows=rows,
                  counts={}, total=0)
    if version == 2:
        record['scan'] = dict(schema=BATCH_SCAN_SCHEMA, roots=[str(store.root)],
                              input_cursor=None, next_cursor=None, page=1,
                              previous_batch=None, next_batch=None, resumable=True,
                              file_budget=4, entry_budget=4, timeout=60.0,
                              examined_files=4, scanned_entries=4, rejected_entries=0)
    store._refresh(record, paused=True)
    return record


def store_for(tmp_path):
    root = tmp_path / 'Бібліотека č'
    root.mkdir()
    return batches.ImportBatchStore(SimpleNamespace(root=root))


def raw_with_duplicate(value, target, key, identical, path=()):
    """Produce one duplicate at an exact object location, not a string replace."""
    if isinstance(value, dict):
        parts = []
        for k, item in value.items():
            encoded = json.dumps(k, ensure_ascii=False)
            if path == target and k == key:
                shadow = item if identical else 'conflicting first value'
                parts.append(encoded + ':' + json.dumps(shadow, ensure_ascii=False))
            parts.append(encoded + ':' + raw_with_duplicate(item, target, key, identical, path + (k,)))
        return '{' + ','.join(parts) + '}'
    if isinstance(value, list):
        return '[' + ','.join(raw_with_duplicate(item, target, key, identical, path + (i,))
                              for i, item in enumerate(value)) + ']'
    return json.dumps(value, ensure_ascii=False)


TOP = ('version', 'batch_id', 'data_dir', 'workspace', 'created', 'updated',
       'state', 'collections', 'recursive', 'config', 'rows', 'counts', 'total')
ROW = ('row_id', 'work_id', 'edition_id', 'request_id', 'source', 'file', 'title',
       'state', 'message', 'manifest', 'duplicate_of', 'result')
SCAN = ('schema', 'roots', 'input_cursor', 'next_cursor', 'page', 'previous_batch',
        'next_batch', 'resumable', 'file_budget', 'entry_budget', 'timeout',
        'examined_files', 'scanned_entries', 'rejected_entries')


def duplicate_cases():
    for version in (1, 2):
        locations = [((), key) for key in TOP]
        locations += [(('rows', 0), key) for key in ROW]
        locations += [(('rows', 0, 'manifest'), key) for key in ('sha256', 'mime', 'size')]
        locations += [(('counts',), key) for key in batches.STATES]
        locations += [(('rows', 0, 'result'), key) for key in ('state', 'edition', 'details')]
        locations += [(('rows', 0, 'result', 'details'), key) for key in ('page', 'quality', 'labels')]
        if version == 2:
            locations += [((), 'scan')] + [(('scan',), key) for key in SCAN]
        for path, key in locations:
            for identical in (False, True):
                yield pytest.param(version, path, key, identical,
                    id=f'v{version}-{".".join(map(str, path + (key,)))}-'
                       f'{"same" if identical else "conflict"}')


@pytest.mark.parametrize('version,path,key,identical', list(duplicate_cases()))
def test_ambiguous_journal_rejected(tmp_path, version, path, key, identical):
    store = store_for(tmp_path)
    record = make_record(store, version)
    target = store._path(record['batch_id'])
    raw = raw_with_duplicate(record, path, key, identical).encode('utf-8')
    assert json.loads(raw) == record  # Last-wins would admit it as valid.
    target.write_bytes(raw)
    with pytest.raises(ValueError):
        store._load(record['batch_id'])
    assert target.read_bytes() == raw


@pytest.mark.parametrize('version', (1, 2))
@pytest.mark.parametrize('encoding', ('utf-8-sig', 'utf-16', 'utf-16-le', 'utf-16-be',
                                      'utf-32', 'utf-32-le', 'utf-32-be'))
def test_noncanonical_encoding_rejected(tmp_path, version, encoding):
    store = store_for(tmp_path)
    record = make_record(store, version)
    path = store._path(record['batch_id'])
    raw = json.dumps(record, ensure_ascii=False).encode(encoding)
    assert json.loads(raw) == record
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        store._load(record['batch_id'])
    assert path.read_bytes() == raw


@pytest.mark.parametrize('version', (1, 2))
@pytest.mark.parametrize('value', ('NaN', 'Infinity', '-Infinity', '1e309', '-1e309'))
@pytest.mark.parametrize('in_list', (False, True))
def test_nonfinite_result_rejected(tmp_path, version, value, in_list):
    store = store_for(tmp_path)
    record = make_record(store, version)
    record['rows'][0]['result']['details']['quality'] = 'BADFLOAT'
    raw = json.dumps(record, ensure_ascii=False).replace('"BADFLOAT"',
            '[' + value + ']' if in_list else value).encode('utf-8')
    store._path(record['batch_id']).write_bytes(raw)
    with pytest.raises(ValueError):
        store._load(record['batch_id'])


@pytest.mark.parametrize('version', (1, 2))
@pytest.mark.parametrize('value', (float('nan'), float('inf'), float('-inf')))
def test_store_rejects_nonfinite_without_replacing_valid_record(tmp_path, version, value):
    store = store_for(tmp_path)
    record = make_record(store, version)
    store._store(record, create=True, paused=True)
    path = store._path(record['batch_id'])
    before = path.read_bytes()
    record['rows'][0]['result']['details']['quality'] = [value]
    with pytest.raises(ValueError):
        store._store(record, paused=True)
    assert path.read_bytes() == before
    assert not list(path.parent.glob('*.tmp'))


@pytest.mark.parametrize('version', (1, 2))
@pytest.mark.parametrize('included', (False, True))
def test_edit_preserves_paused_queue(tmp_path, monkeypatch, version, included):
    store = store_for(tmp_path)
    record = make_record(store, version)
    store._store(record, create=True, paused=True)
    monkeypatch.setattr(store, '_authorize', lambda *args: None)
    monkeypatch.setattr(store, 'get', lambda workspace, batch_id: store._load(batch_id))
    def missing(*args):
        raise FileNotFoundError
    monkeypatch.setattr(batches, 'load_request', missing)
    row = record['rows'][3 if included else 1]
    out = store.set_row(record['workspace'], record['batch_id'], row['row_id'], included=included)
    assert out['state'] == 'paused'
    assert store._load(record['batch_id']) == out
    assert next(r for r in out['rows'] if r['row_id'] == row['row_id'])['state'] == (
        'queued' if included else 'excluded')


@pytest.mark.parametrize('version', (1, 2))
def test_valid_unicode_record_roundtrip(tmp_path, version):
    store = store_for(tmp_path)
    record = make_record(store, version)
    store._store(record, create=True, paused=True)
    assert store._load(record['batch_id']) == record
    assert all(sha256(Path(row['source']).read_bytes()).hexdigest() == row['manifest']['sha256']
               for row in record['rows'])


@pytest.mark.parametrize('version', (1, 2))
def test_mutated_same_size_journal_rejected(tmp_path, monkeypatch, version):
    store = store_for(tmp_path)
    record = make_record(store, version)
    store._store(record, create=True, paused=True)
    path = store._path(record['batch_id'])
    before = path.read_bytes()
    after = before.replace('книга-0'.encode(), 'книга-9'.encode(), 1)
    assert before != after and len(before) == len(after)
    old_open, old_json_open = Path.open, jobs._open_json_file
    changed = False

    class MutatingRead:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return self.stream.__exit__(*args)
        def close(self):
            self.stream.close()
        def fileno(self):
            return self.stream.fileno()
        def read(self, *args):
            nonlocal changed
            data = self.stream.read(*args)
            if not changed:
                changed = True
                stamp = path.stat()
                with old_open(path, 'r+b') as out:
                    out.write(after)
                    out.flush()
                    os.fsync(out.fileno())
                os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000_000))
            return data

    def path_open(self, mode='r', *args, **kwargs):
        stream = old_open(self, mode, *args, **kwargs)
        return MutatingRead(stream) if self == path and mode == 'rb' else stream

    def json_open(self):
        stream = old_json_open(self)
        return (MutatingRead(stream) if self == path and not isinstance(stream, MutatingRead)
                else stream)

    monkeypatch.setattr(Path, 'open', path_open)
    monkeypatch.setattr(jobs, '_open_json_file', json_open)
    with pytest.raises(ValueError):
        store._load(record['batch_id'])
    assert changed
    with old_open(path, 'rb') as stream:
        assert stream.read() == after


@pytest.mark.parametrize('version', (1, 2))
def test_missing_journal_remains_missing(tmp_path, version):
    store = store_for(tmp_path)
    record = make_record(store, version)
    with pytest.raises(FileNotFoundError):
        store._load(record['batch_id'])


@pytest.mark.parametrize('version', (1, 2))
def test_hardlinked_journal_rejected(tmp_path, version):
    store = store_for(tmp_path)
    record = make_record(store, version)
    store._store(record, create=True, paused=True)
    path = store._path(record['batch_id'])
    alias = path.with_suffix('.alias')
    try:
        os.link(path, alias)
    except OSError:
        pytest.skip('hard links unavailable in test filesystem')
    with pytest.raises(ValueError):
        store._load(record['batch_id'])
    assert alias.read_bytes() == path.read_bytes()
