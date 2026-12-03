"""Nested pending records fail with their domain error before touching sources."""
from types import SimpleNamespace

import pytest

from carr_library import pending_backup as pending


_BAD = ([], {}, [0], {'bad': 1}, None, 123, 'unknown')


@pytest.mark.parametrize('bad', _BAD)
@pytest.mark.parametrize('profiled', [False, True])
def test_nested_manifest_bad_mime(bad, profiled):
    profile = SimpleNamespace(maximum_bytes=1024, mime='text/plain') if profiled else None
    manifest = dict(sha256='a' * 64, mime=bad, size=1)
    with pytest.raises(ValueError, match='Invalid pending source manifest'):
        pending._manifest(manifest, profile)


@pytest.mark.parametrize('profiled', [False, True])
def test_nested_manifest_valid_mime(profiled):
    profile = SimpleNamespace(maximum_bytes=1024, mime='text/plain') if profiled else None
    manifest = dict(sha256='a' * 64, mime='text/plain', size=1)
    assert pending._manifest(manifest, profile) is manifest


def _request(version, state, root):
    record = dict(version=version, request_id='b' * 32, data_dir=str(root), workspace='w',
                  source=str(root / 'source.txt'), metadata={}, config={}, state=state)
    if version >= 2:
        record['source_profile'] = {}
    return record


@pytest.mark.parametrize('bad', _BAD)
@pytest.mark.parametrize('version', [1, 2, 3])
def test_invalid_request_state_stops_before_source(tmp_path, monkeypatch, version, bad):
    record = _request(version, bad, tmp_path)

    def unexpected(*args):
        pytest.fail('A malformed request reached source validation')

    monkeypatch.setattr(pending, '_source', unexpected)
    with pytest.raises(ValueError, match='Invalid pending request schema'):
        pending._request(record, record['request_id'], str(tmp_path), None)


@pytest.mark.parametrize('version', [1, 2, 3])
@pytest.mark.parametrize('state', sorted(pending._REQUEST_STATES))
def test_valid_state_advances_to_source(tmp_path, monkeypatch, version, state):
    record = _request(version, state, tmp_path)

    class ReachedSource(Exception):
        pass

    def reached(value):
        assert value == record['source']
        raise ReachedSource

    monkeypatch.setattr(pending, '_source', reached)
    with pytest.raises(ReachedSource):
        pending._request(record, record['request_id'], str(tmp_path), None)
