"""Import journal admission: ambiguous bytes and failed descriptor ownership."""
from copy import deepcopy
from pathlib import Path
import json
import os
from types import SimpleNamespace

import pytest
from carr_library.ingest import batches, worker
from carr_library.extract.page_ocr import Config, config_dict


@pytest.fixture
def journal(tmp_path):
    root = tmp_path / 'сховище'
    root.mkdir()
    store = batches.ImportBatchStore(SimpleNamespace(root=root))
    row = dict(row_id='a'*32, work_id='b'*32, edition_id='c'*32, request_id='d'*32,
               source=str(tmp_path/'документ.txt'), file='документ.txt', title='Ґ, ї, č',
               state='queued', message='', manifest=dict(sha256='e'*64,mime='text/plain',size=1),
               duplicate_of=None, result={'elapsed': 0.25, 'nested': {'status': 'ok'}})
    record = dict(version=1, batch_id='f'*32, data_dir=str(root), workspace='бібліотека',
                  created='2026-12-01', updated='2026-12-01', state='queued', collections=[],
                  recursive=True, config=config_dict(Config()), rows=[row], counts={}, total=1)
    store._store(record, create=True)
    return store, record, store._path(record['batch_id'])


@pytest.mark.parametrize('bad', ['duplicate-root','duplicate-nested','NaN','Infinity','-Infinity','1e999','utf16','deep'])
def test_journal_rejects_ambiguous_snapshot(journal, bad):
    store, record, path = journal
    raw = path.read_text(encoding='utf-8')
    if bad == 'duplicate-root':
        raw = raw.replace('"version":1', '"version":2,"version":1')
    elif bad == 'duplicate-nested':
        raw = raw.replace('"status":"ok"', '"status":"bad","status":"ok"')
    elif bad == 'deep':
        raw = raw.replace('"elapsed":0.25', '"elapsed":' + '['*70 + '0' + ']'*70)
    elif bad != 'utf16':
        raw = raw.replace('"elapsed":0.25', '"elapsed":'+bad)
    data = raw.encode('utf-16' if bad == 'utf16' else 'utf-8')
    assert data != path.read_bytes()
    path.write_bytes(data)
    with pytest.raises(ValueError):
        store._load(record['batch_id'])
    assert path.read_bytes() == data


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -float('inf'), 'deep'])
def test_invalid_result_cannot_replace_valid_journal(journal, bad):
    store, record, path = journal
    original = path.read_bytes()
    candidate = deepcopy(record)
    if bad == 'deep':
        bad = 0
        for _ in range(70):
            bad = [bad]
    candidate['rows'][0]['result']['elapsed'] = bad
    with pytest.raises(ValueError):
        store._store(candidate)
    assert path.read_bytes() == original
    assert store._load(record['batch_id']) == record
    assert not list(path.parent.glob('*.tmp'))


def test_unicode_roundtrip_preserves_bytes(journal):
    store, record, path = journal
    assert store._load(record['batch_id']) == record
    assert json.loads(path.read_bytes())['rows'][0]['title'] == 'Ґ, ї, č'


@pytest.mark.parametrize('create', [False, True])
def test_worker_closes_descriptor_on_stream_adoption_failure(tmp_path, monkeypatch, create):
    request = 'a'*32
    path = worker._path(tmp_path, request)
    if not create:
        worker._store(tmp_path, request, {'old': True}, create=True)
    previous = path.read_bytes() if path.exists() else None
    real_fdopen = os.fdopen
    descriptors = []

    def fail(fd, *args, **kwargs):
        descriptors.append(fd)
        raise OSError('injected stream adoption failure')

    monkeypatch.setattr(os, 'fdopen', fail)
    try:
        with pytest.raises(OSError, match='injected stream adoption'):
            worker._store(tmp_path, request, {'new': True}, create=create)
        assert len(descriptors) == 1
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
        assert not list(path.parent.glob('*.tmp'))
        assert (path.read_bytes() if path.exists() else None) == previous
    finally:
        # Clean leaked baseline fd so the negative test cannot exhaust pytest.
        monkeypatch.setattr(os, 'fdopen', real_fdopen)
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass
