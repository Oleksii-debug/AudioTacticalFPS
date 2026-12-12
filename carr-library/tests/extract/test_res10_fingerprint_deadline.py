"""Deterministic deadline regressions; no OCR subprocess or private data."""
from hashlib import sha256
from types import SimpleNamespace

import pytest
from carr_library.extract import runtime_identity as ri
from carr_library.extract.page_ocr import Config


@pytest.mark.parametrize('size', [0, 1, 1024 * 1024, 1024 * 1024 + 1])
def test_hash_honors_initial_control_signal(tmp_path, size):
    path = tmp_path / 'ґанок.traineddata'
    path.write_bytes(b'a' * size)
    signal = InterruptedError('stop')
    def stop():
        raise signal
    with pytest.raises(InterruptedError) as caught:
        ri._hash(path, remaining=stop)
    assert caught.value is signal
    assert ri._hash(path) == sha256(b'a' * size).hexdigest()


@pytest.fixture
def clock(monkeypatch):
    state = SimpleNamespace(now=0)
    monkeypatch.setattr(ri, 'time', SimpleNamespace(monotonic=lambda: state.now))
    monkeypatch.setattr(ri, 'metadata', SimpleNamespace(version=lambda name: 'fixture'))
    monkeypatch.setattr(ri.ocr_runtime, 'discover_ocr_runtime', lambda *a, **k: None)
    monkeypatch.setattr(ri.ocr_runtime, 'bind_model_pack', lambda runtime, *a, **k: runtime)
    return state


@pytest.mark.parametrize('phase', ['source', 'metadata', 'discovery', 'binding'])
def test_one_deadline_covers_missing_engine_path(monkeypatch, clock, phase):
    if phase == 'source':
        original = ri._hash
        def slow_hash(*args, **kwargs):
            value = original(*args, **kwargs)
            clock.now = 2
            return value
        monkeypatch.setattr(ri, '_hash', slow_hash)
    elif phase == 'metadata':
        def version(name):
            clock.now = 2
            return 'fixture'
        monkeypatch.setattr(ri.metadata, 'version', version)
    elif phase == 'discovery':
        def discover(*args, **kwargs):
            clock.now = 2
            return None
        monkeypatch.setattr(ri.ocr_runtime, 'discover_ocr_runtime', discover)
    else:
        def bind(*args, **kwargs):
            clock.now = 2
            return None
        monkeypatch.setattr(ri.ocr_runtime, 'bind_model_pack', bind)
    with pytest.raises(ri.IdentityError):
        ri.runtime_identity(Config(timeout=1))


def test_missing_engine_stays_explicit_within_deadline(clock):
    result = ri.runtime_identity(Config(timeout=1))
    assert result['ocr'] == {'state': 'missing'}
    assert 'runtime_identity.py' in result['source_sha256']
    assert result == ri.runtime_identity(Config(timeout=1))
