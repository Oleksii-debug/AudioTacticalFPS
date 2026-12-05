"""Publication review must not settle cancelled or differently typed receipts."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest
from carr_library.audio import publishing as pub


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    root.mkdir()
    book = tmp_path / 'book.epub'
    book.write_bytes(b'synthetic publication payload')
    identity = 'a' * 32
    source = {'job_id': 'b' * 64, 'project_sha256': 'c' * 64,
              'artifacts': [{'name': 'master.wav', 'size': 1, 'sha256': 'd' * 64}]}
    record = {'schema': 'resonance-publication/2', 'id': identity,
              'status': 'prepared', 'format': 'epub', 'project_root': str(root),
              'output': str(book), 'artifact': {'size': book.stat().st_size,
              'sha256': sha256(book.read_bytes()).hexdigest()}, 'source': source,
              'created': '2026-12-03T00:00:00Z', 'notice': 'Synthetic review'}
    path = root / ('publication-' + identity + '.json')
    path.write_text(json.dumps(record), encoding='utf-8')
    state = {'stop': False, 'at': None, 'calls': [], 'source': deepcopy(source)}
    def mark(name):
        state['calls'].append(name)
        if state['at'] == name:
            state['stop'] = True
    @contextmanager
    def lock(_root):
        mark('lock')
        yield
    def read(*args, **kwargs):
        mark('read')
        return json.loads(Path(args[0]).read_text(encoding='utf-8'))
    def inspect(*args, **kwargs):
        mark('inspect')
        return {'publication_id': identity, 'source': deepcopy(state['source'])}
    def sync(_path):
        mark('sync')
    def settle(path, record):
        mark('settle')
        path.write_text(json.dumps(record), encoding='utf-8')
    monkeypatch.setattr(pub, 'project_lock', lock)
    monkeypatch.setattr(pub, 'read_json', read)
    monkeypatch.setattr(pub, 'inspect_epub', inspect)
    monkeypatch.setattr(pub, '_sync_directory', sync)
    monkeypatch.setattr(pub, 'atomic_json', settle)
    service = pub.PublicationService.__new__(pub.PublicationService)
    service.root, service.max_bytes, service.timeout = root, 1024**2, 60
    return service, identity, path, record, state


@pytest.mark.parametrize('status', ['prepared', 'complete'])
@pytest.mark.parametrize('boundary,forbidden', [('before', 'lock'), ('lock', 'read'),
    ('read', 'inspect'), ('inspect', 'sync'), ('sync', 'settle')])
def test_stop_preserves_receipt(scenario, status, boundary, forbidden):
    service, identity, path, record, state = scenario
    record['status'] = status
    path.write_text(json.dumps(record), encoding='utf-8')
    before = path.read_bytes()
    state['at'] = boundary
    state['stop'] = boundary == 'before'
    with pytest.raises(pub.PublicationCancelled):
        service.verify(identity, cancelled=lambda: state['stop'])
    assert forbidden not in state['calls']
    assert path.read_bytes() == before


@pytest.mark.parametrize('status', ['prepared', 'complete'])
@pytest.mark.parametrize('wrong', [True, 1.0, False, 0.0])
def test_source_receipt_requires_exact_json_type(scenario, status, wrong):
    service, identity, path, record, state = scenario
    record['status'] = status
    record['source']['artifacts'][0]['size'] = wrong
    state['source']['artifacts'][0]['size'] = int(wrong)
    path.write_text(json.dumps(record), encoding='utf-8')
    before = path.read_bytes()
    with pytest.raises(ValueError, match='provenance'):
        service.verify(identity)
    assert 'settle' not in state['calls']
    assert path.read_bytes() == before


@pytest.mark.parametrize('status', ['prepared', 'complete'])
def test_healthy_verification_preserves_source(scenario, status):
    service, identity, path, record, state = scenario
    record['status'] = status
    path.write_text(json.dumps(record), encoding='utf-8')
    result = service.verify(identity)
    assert result['status'] == 'complete'
    assert result['source'] == state['source']
    assert json.loads(path.read_text(encoding='utf-8')) == result
    assert state['calls'] == ['lock', 'read', 'inspect', 'sync', 'settle']


@pytest.mark.parametrize('status', ['prepared', 'complete'])
@pytest.mark.parametrize('boundary', ['inspect', 'sync'])
@pytest.mark.parametrize('mode', ['overwrite', 'replace'])
def test_same_size_publication_change_preserves_receipt(scenario, monkeypatch, status, boundary, mode):
    service, identity, path, record, state = scenario
    record['status'] = status
    path.write_text(json.dumps(record), encoding='utf-8')
    before = path.read_bytes()
    book = Path(record['output'])
    changed = b'x' * book.stat().st_size
    name = 'inspect_epub' if boundary == 'inspect' else '_sync_directory'
    original = getattr(pub, name)

    def mutate(*args, **kwargs):
        result = original(*args, **kwargs)
        if mode == 'overwrite':
            book.write_bytes(changed)
        else:
            replacement = book.with_suffix('.replacement')
            replacement.write_bytes(changed)
            replacement.replace(book)
        return result

    monkeypatch.setattr(pub, name, mutate)
    with pytest.raises(ValueError, match='publication changed'):
        service.verify(identity)
    assert 'settle' not in state['calls']
    assert path.read_bytes() == before
    assert book.read_bytes() == changed
