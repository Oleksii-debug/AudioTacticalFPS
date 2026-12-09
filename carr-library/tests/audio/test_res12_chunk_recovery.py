import hashlib
import json
import wave

import pytest

from carr_library.audio.jobs import ChunkCache, RenderCancelled

KEY = 'a' * 64


def _receipt(cache, suffixes=()):
    audio = cache.root / (KEY + '.wav')
    with wave.open(str(audio), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(b'\x01\x00' * 16)
    info = {'schema_version': 1, 'key': KEY, 'size': audio.stat().st_size,
            'sha256': hashlib.sha256(audio.read_bytes()).hexdigest(),
            'frames': 16, 'sample_rate': 8000, 'channels': 1,
            'provenance': {}, 'companions': []}
    for suffix in suffixes:
        path = cache.root / (KEY + suffix)
        path.write_bytes(b'x')
        info['companions'].append({'name': path.name, 'size': 1,
                                   'sha256': hashlib.sha256(b'x').hexdigest()})
    return info


def _write(cache, info):
    (cache.root / (KEY + '.json')).write_text(json.dumps(info), encoding='utf-8')


def _quarantined(cache, expected):
    for name, payload in expected.items():
        assert not (cache.root / name).exists()
        files = list((cache.root / 'quarantine').glob(name + '.*'))
        assert len(files) == 1
        assert files[0].read_bytes() == payload
    assert cache.used == sum(map(len, expected.values()))


@pytest.mark.parametrize('suffixes', [('.mid',), ('.music.json',), ('.mid', '.music.json')])
def test_crash_before_wav_publication(tmp_path, suffixes):
    cache = ChunkCache(tmp_path / 'cache')
    expected = {KEY + suffix: suffix.encode() for suffix in suffixes}
    for name, payload in expected.items():
        (cache.root / name).write_bytes(payload)
    assert cache.get(KEY) is None
    _quarantined(cache, expected)
    # The same content-addressed destination can now be published exclusively.
    for name in expected:
        with (cache.root / name).open('xb') as stream:
            stream.write(b'new')


@pytest.mark.parametrize('field,value', [('schema_version', True), ('schema_version', 1.0),
                                         ('channels', True), ('channels', 1.0),
                                         ('frames', 16.0), ('sample_rate', 8000.0),
                                         ('size', 76.0), ('companions', {}),
                                         ('companions', ''), ('companions', None)])
def test_malformed_receipt(tmp_path, field, value):
    cache = ChunkCache(tmp_path / 'cache')
    info = _receipt(cache)
    if field == 'size':
        value = float(info['size'])
    info[field] = value
    _write(cache, info)
    expected = {p.name: p.read_bytes() for p in cache.root.iterdir()}
    assert cache.get(KEY) is None
    _quarantined(cache, expected)


@pytest.mark.parametrize('fault', ['duplicate', 'boolean-size', 'undeclared', 'missing', 'changed'])
def test_companion_inventory(tmp_path, fault):
    cache = ChunkCache(tmp_path / 'cache')
    info = _receipt(cache, ('.mid',))
    if fault == 'duplicate':
        info['companions'].append(dict(info['companions'][0]))
    elif fault == 'boolean-size':
        info['companions'][0]['size'] = True
    elif fault == 'undeclared':
        (cache.root / (KEY + '.music.json')).write_bytes(b'extra')
    elif fault == 'missing':
        (cache.root / (KEY + '.mid')).unlink()
    else:
        (cache.root / (KEY + '.mid')).write_bytes(b'y')
    _write(cache, info)
    expected = {p.name: p.read_bytes() for p in cache.root.iterdir()}
    assert cache.get(KEY) is None
    _quarantined(cache, expected)


@pytest.mark.parametrize('suffixes', [(), ('.mid', '.music.json')])
def test_verified_receipt_reused_without_changes(tmp_path, suffixes):
    cache = ChunkCache(tmp_path / 'cache')
    info = _receipt(cache, suffixes)
    _write(cache, info)
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in cache.root.iterdir()}
    reopened = ChunkCache(cache.root)
    assert reopened.get(KEY) == (cache.root / (KEY + '.wav'), info)
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in cache.root.iterdir()} == before


def test_cancel_before_orphan_recovery(tmp_path):
    stopped = False
    cache = ChunkCache(tmp_path / 'cache', cancelled=lambda: stopped)
    path = cache.root / (KEY + '.mid')
    path.write_bytes(b'orphan')
    stopped = True
    with pytest.raises(RenderCancelled):
        cache.get(KEY)
    assert path.read_bytes() == b'orphan'
    assert not (cache.root / 'quarantine').exists()
