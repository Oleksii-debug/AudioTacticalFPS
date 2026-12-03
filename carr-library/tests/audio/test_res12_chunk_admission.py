"""Regression: cached audio admission must bind every accepted component."""
import hashlib
import json
import os
import wave
from pathlib import Path

import pytest
from carr_library.audio import ffmpeg, jobs

KEY = 'b' * 64


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def replace_bytes(path, raw):
    stage = path.with_name(path.name + '.swap')
    stage.write_bytes(raw)
    try:
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def changed_bytes(path):
    raw = path.read_bytes()
    return raw[:-1] + bytes([raw[-1] ^ 1])


def fixture_cache(tmp_path, *, companions=True):
    root = tmp_path / 'черга'
    state = {'stop': False}
    cache = jobs.ChunkCache(root, cancelled=lambda: state['stop'])
    audio = root / (KEY + '.wav')
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x00' * 32)
    raw = audio.read_bytes()
    meta = root / (KEY + '.json')
    info = dict(schema_version=1, key=KEY, size=len(raw), sha256=digest(raw),
                sample_rate=16000, channels=1, frames=32, companions=[])
    paths = [audio, meta]
    if companions:
        for suffix, payload in (('.mid', b'MThd'), ('.music.json', b'{"a":1}')):
            path = root / (KEY + suffix)
            path.write_bytes(payload)
            info['companions'].append(dict(name=path.name, size=len(payload), sha256=digest(payload)))
            paths.append(path)
    meta.write_text(json.dumps(info), encoding='utf-8')
    return cache, state, paths, info


@pytest.mark.parametrize('point', ['audio_hash', 'audio_format', 'receipt', 'first_companion', 'last_companion', 'removed_companion'])
def test_changed_component_is_not_admitted(tmp_path, monkeypatch, point):
    cache, _, paths, info = fixture_cache(tmp_path)
    audio, meta, midi, music = paths
    old_hash, old_wav, old_json = jobs.sha256_file, ffmpeg.wav_info, jobs.read_json
    target = {'audio_hash': audio, 'audio_format': audio, 'receipt': meta,
              'first_companion': midi, 'last_companion': music,
              'removed_companion': midi}[point]
    before = {path: (path.stat().st_ino, path.stat().st_mtime_ns, path.read_bytes())
              for path in paths}
    attempts = []

    def mutate():
        if point == 'removed_companion':
            midi.unlink()
        elif point == 'receipt':
            replace_bytes(meta, meta.read_bytes() + b' ')
        else:
            replace_bytes(target, changed_bytes(target))

    def attempt_mutation():
        try:
            mutate()
        except PermissionError as exc:
            if os.name != 'nt' or getattr(exc, 'winerror', None) not in (5, 32):
                raise
            attempts.append(exc.winerror)
        else:
            attempts.append(None)

    def hashing(path, **kwargs):
        result = old_hash(path, **kwargs)
        if ((point == 'audio_hash' and path == audio)
                or (point in ('first_companion', 'last_companion', 'removed_companion')
                    and path == music)):
            attempt_mutation()
        return result

    def format_check(path, **kwargs):
        result = old_wav(path, **kwargs)
        if point == 'audio_format':
            attempt_mutation()
        return result

    def receipt(path, **kwargs):
        result = old_json(path, **kwargs)
        if point == 'receipt':
            attempt_mutation()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'sha256_file', hashing)
        patch.setattr(ffmpeg, 'wav_info', format_check)
        patch.setattr(jobs, 'read_json', receipt)
        if os.name == 'nt':
            assert cache.get(KEY) == (audio, info)
            assert len(attempts) == 1 and attempts[0] in (5, 32)
            assert {path: (path.stat().st_ino, path.stat().st_mtime_ns, path.read_bytes())
                    for path in paths} == before
        else:
            with pytest.raises(RuntimeError, match='changed'):
                cache.get(KEY)
            assert attempts == [None]
    assert meta.exists() and audio.exists()
    assert not (cache.root / 'quarantine').exists()
    if os.name == 'nt':
        # The same operation must succeed after every admitted reader closes.
        mutate()
    if point == 'removed_companion':
        assert not target.exists()
    else:
        assert target.read_bytes() != before[target][2]
    for path in paths:
        path.write_bytes(before[path][2])
    assert cache.get(KEY) == (audio, info)


def test_stop_after_format_preserves_accepted_bytes(tmp_path, monkeypatch):
    cache, state, paths, info = fixture_cache(tmp_path, companions=False)
    old_wav = ffmpeg.wav_info
    before = [p.read_bytes() for p in paths]

    def format_check(path, **kwargs):
        result = old_wav(path, **kwargs)
        state['stop'] = True
        return result

    monkeypatch.setattr(ffmpeg, 'wav_info', format_check)
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert [p.read_bytes() for p in paths] == before
    state['stop'] = False
    monkeypatch.setattr(ffmpeg, 'wav_info', old_wav)
    assert cache.get(KEY) == (paths[0], info)


def test_stop_during_corruption_detection_preserves_bytes(tmp_path, monkeypatch):
    cache, state, paths, _ = fixture_cache(tmp_path, companions=False)
    old_wav = ffmpeg.wav_info
    before = [p.read_bytes() for p in paths]

    def failed_format(path, **kwargs):
        old_wav(path, **kwargs)
        state['stop'] = True
        raise ValueError('controlled late format error')

    monkeypatch.setattr(ffmpeg, 'wav_info', failed_format)
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert [p.read_bytes() for p in paths] == before
    assert not (cache.root / 'quarantine').exists()


def test_valid_receipt_reused_without_rewrite(tmp_path):
    cache, _, paths, info = fixture_cache(tmp_path)
    before = [(p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in paths]
    assert cache.get(KEY) == (paths[0], info)
    assert cache.get(KEY) == (paths[0], info)
    assert [(p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in paths] == before


def test_stable_corruption_remains_quarantined(tmp_path):
    cache, _, paths, _ = fixture_cache(tmp_path)
    paths[0].write_bytes(changed_bytes(paths[0]))
    payloads = sorted(p.read_bytes() for p in paths)
    assert cache.get(KEY) is None
    assert all(not p.exists() for p in paths)
    assert sorted(p.read_bytes() for p in (cache.root / 'quarantine').iterdir()) == payloads
    assert cache.get(KEY) is None


@pytest.mark.parametrize('point', ['receipt', 'audio', 'midi', 'music'])
@pytest.mark.parametrize('error', [False, True])
def test_stop_during_final_component_identity_preserves_cache(tmp_path, monkeypatch, point, error):
    cache, state, paths, info = fixture_cache(tmp_path)
    audio, meta, midi, music = paths
    target = dict(receipt=meta, audio=audio, midi=midi, music=music)[point]
    before = [(p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in paths]
    real_hash, real_regular = jobs.sha256_file, jobs.regular_file
    final_admission = False

    def hashing(path, **kwargs):
        nonlocal final_admission
        result = real_hash(path, **kwargs)
        if path == music:
            final_admission = True
        return result

    def inspect(path):
        result = real_regular(path)
        if final_admission and path == target:
            state['stop'] = True
            if error:
                raise OSError('controlled Stop during final identity read')
        return result

    monkeypatch.setattr(jobs, 'sha256_file', hashing)
    monkeypatch.setattr(jobs, 'regular_file', inspect)
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert state['stop']
    assert [(p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in paths] == before
    assert not (cache.root / 'quarantine').exists()
    state['stop'] = False
    monkeypatch.setattr(jobs, 'sha256_file', real_hash)
    monkeypatch.setattr(jobs, 'regular_file', real_regular)
    assert cache.get(KEY) == (audio, info)
    assert [(p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in paths] == before
