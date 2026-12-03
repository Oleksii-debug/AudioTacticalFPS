"""Private request writes must never produce a snapshot the reader rejects."""
import json
import os

import pytest
from carr_library.ingest import worker

REQUEST = 'a' * 32


def shape(value, placement):
    if placement == 'root-field':
        return {'payload': value}
    if placement == 'result-field':
        return {'result': {'details': value}}
    if placement == 'list-member':
        return {'result': {'warnings': ['first', value]}}
    if placement == 'tuple-member':
        return {'result': {'metadata': ('valid', value)}}
    raise AssertionError(placement)


def bad_value(case):
    if case == 'nan':
        return float('nan')
    if case == 'positive-infinity':
        return float('inf')
    if case == 'negative-infinity':
        return float('-inf')
    if case == 'integer-key':
        return {7: 'value'}
    if case == 'boolean-key':
        return {False: 'value'}
    if case == 'null-key':
        return {None: 'value'}
    if case == 'float-key':
        return {2.5: 'value'}
    if case == 'nan-key':
        return {float('nan'): 'value'}
    if case == 'surrogate-value':
        return '\ud800'
    if case == 'surrogate-key':
        return {'\udfff': 'value'}
    if case == 'deep-list':
        value = 0
        for _ in range(65):
            value = [value]
        return value
    if case == 'deep-dict':
        value = 'ґ'
        for _ in range(65):
            value = {'child': value}
        return value
    if case == 'deep-tuple':
        value = 'č'
        for _ in range(65):
            value = (value,)
        return value
    if case == 'cycle-list':
        value = []
        value.append(value)
        return value
    if case == 'cycle-dict':
        value = {}
        value['self'] = value
        return value
    raise AssertionError(case)


BAD_CASES = ['nan', 'positive-infinity', 'negative-infinity', 'integer-key',
             'boolean-key', 'null-key', 'float-key', 'nan-key', 'surrogate-value',
             'surrogate-key', 'deep-list', 'deep-dict', 'deep-tuple', 'cycle-list', 'cycle-dict']


@pytest.mark.parametrize('create', [False, True])
@pytest.mark.parametrize('placement', ['root-field', 'result-field', 'list-member', 'tuple-member'])
@pytest.mark.parametrize('case', BAD_CASES)
def test_invalid_request_write_preserves_previous_snapshot(tmp_path, create, placement, case):
    root = tmp_path / 'Бібліотека č'; root.mkdir()
    path = worker._path(root, REQUEST)
    old = {'state': 'paused', 'result': {'text': 'Ґанок і їжак; č é'}}
    if not create:
        worker._store(root, REQUEST, old, create=True)
    previous = path.read_bytes() if path.exists() else None
    record = shape(bad_value(case), placement)
    with pytest.raises(ValueError):
        worker._store(root, REQUEST, record, create=create)
    assert (path.read_bytes() if path.exists() else None) == previous
    assert not list(path.parent.glob('*.tmp'))


@pytest.mark.parametrize('create', [False, True])
@pytest.mark.parametrize('depth', [0, 1, 16, 32, 63, 64])
@pytest.mark.parametrize('kind', ['list', 'dict', 'tuple'])
def test_exact_depth_boundary(tmp_path, create, depth, kind):
    root = tmp_path / 'Бібліотека č'; root.mkdir()
    path = worker._path(root, REQUEST)
    if not create:
        worker._store(root, REQUEST, {'previous': True}, create=True)
    value = 'Ґанок і їжак; č é e\u0301'
    for _ in range(depth):
        value = [value] if kind == 'list' else ({'child': value} if kind == 'dict' else (value,))
    previous = path.read_bytes() if path.exists() else None
    if depth == 64:  # root dict adds one edge
        with pytest.raises(ValueError):
            worker._store(root, REQUEST, {'payload': value}, create=create)
        assert (path.read_bytes() if path.exists() else None) == previous
    else:
        worker._store(root, REQUEST, {'payload': value}, create=create)
        assert worker._read_sidecar(path, worker.MAX_REQUEST, 'request') == json.loads(worker.canonical({'payload': value}))
    assert not list(path.parent.glob('*.tmp'))


@pytest.mark.parametrize('create', [False, True])
@pytest.mark.parametrize('value', [None, False, 0, 1.5, -1.5, '', 'Ґїčé', {'a': []}, [1, 'ї'], ('ї', 3)])
def test_valid_snapshot_roundtrip(tmp_path, create, value):
    root = tmp_path / 'Бібліотека č'; root.mkdir()
    path = worker._path(root, REQUEST)
    if not create:
        worker._store(root, REQUEST, {'previous': True}, create=True)
    record = {'payload': value}
    worker._store(root, REQUEST, record, create=create)
    assert worker._read_sidecar(path, worker.MAX_REQUEST, 'request') == json.loads(worker.canonical(record))
    assert not list(path.parent.glob('*.tmp'))


@pytest.mark.parametrize('create', [False, True])
def test_stream_adoption_failure_does_not_leak(tmp_path, monkeypatch, create):
    path = worker._path(tmp_path, REQUEST)
    if not create:
        worker._store(tmp_path, REQUEST, {'old': True}, create=True)
    before = path.read_bytes() if path.exists() else None
    descriptors = []
    real = os.fdopen
    def fail(fd, *args, **kwargs):
        descriptors.append(fd)
        raise OSError('injected stream adoption failure')
    monkeypatch.setattr(os, 'fdopen', fail)
    try:
        with pytest.raises(OSError, match='injected stream adoption'):
            worker._store(tmp_path, REQUEST, {'new': True}, create=create)
        assert len(descriptors) == 1
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
        assert not list(path.parent.glob('*.tmp'))
        assert (path.read_bytes() if path.exists() else None) == before
    finally:
        monkeypatch.setattr(os, 'fdopen', real)
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass


@pytest.mark.parametrize('kind,limit', [('request', 64_000), ('review', 1_000_000), ('batch journal', 16 * 1024 * 1024)])
@pytest.mark.parametrize('raw', [b'{"a":1,"a":1}', b'{"a":{"b":1,"b":2}}',
                                 b'{"a":NaN}', b'{"a":Infinity}', b'{"a":-Infinity}',
                                 b'{"a":1e999}', b'{"a":-1e999}',
                                 b'{"a":"\\ud800"}', b'{"\\udfff":0}',
                                 b'{"a":' + b'['*65 + b'0' + b']'*65 + b'}',
                                 b'\xef\xbb\xbf{"a":0}', '{"a":0}'.encode('utf-16')])
def test_read_rejects_ambiguous_snapshot_without_mutating_it(tmp_path, kind, limit, raw):
    path = tmp_path / 'стан-ґ.json'
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        worker._read_sidecar(path, limit, kind)
    assert path.read_bytes() == raw
