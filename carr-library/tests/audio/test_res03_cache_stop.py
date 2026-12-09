"""Stop must not turn cache reads into misses, mutations or new work."""
import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import ffmpeg, jobs

KEY = 'a' * 64


def wav(path, value=1):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', value) * 160)
    return path


def snapshot(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob('*') if p.is_file()}


@pytest.fixture
def project(tmp_path):
    state = SimpleNamespace(stop=False)
    cache = jobs.ChunkCache(tmp_path / 'cache', cancelled=lambda: state.stop)
    source = wav(tmp_path / 'source.wav')
    source.with_suffix('.mid').write_bytes(b'MThd synthetic')
    source.with_suffix('.music.json').write_text('{}', encoding='utf-8')
    return cache, source, state


def stop_after(monkeypatch, module, name, state, *, failure=None):
    original = getattr(module, name)

    def wrapper(*args, **kwargs):
        result = original(*args, **kwargs)
        state.stop = True
        if failure is not None:
            raise failure
        return result

    monkeypatch.setattr(module, name, wrapper)


def test_stopped_constructor_does_not_create_directory(tmp_path):
    root = tmp_path / 'new-cache'
    with pytest.raises(jobs.RenderCancelled):
        jobs.ChunkCache(root, cancelled=lambda: True)
    assert not root.exists()


def test_stopped_constructor_does_not_resolve_budget(tmp_path, monkeypatch):
    state = SimpleNamespace(stop=False)
    original = jobs.checked_directory
    calls = []

    def directory(path, **kwargs):
        calls.append(Path(path))
        result = original(path, **kwargs)
        state.stop = True
        return result

    monkeypatch.setattr(jobs, 'checked_directory', directory)
    with pytest.raises(jobs.RenderCancelled):
        jobs.ChunkCache(tmp_path / 'cache', budget_root=tmp_path, cancelled=lambda: state.stop)
    assert calls == [tmp_path / 'cache']


def test_stopped_empty_lookup_is_not_miss(project):
    cache, _, state = project
    state.stop = True
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert not list(cache.root.iterdir())


def test_stop_arrives_during_cache_miss(project, monkeypatch):
    cache, _, state = project
    # Cache admission now uses lstat to include dangling links and all
    # companion paths; Path.exists no longer observes an empty cache lookup.
    original = Path.lstat
    observed = []

    def lstat(path, *args, **kwargs):
        try:
            return original(path, *args, **kwargs)
        finally:
            if path == cache.root / (KEY + '.wav'):
                observed.append(path)
                state.stop = True

    monkeypatch.setattr(Path, 'lstat', lstat)
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert observed, 'The fixture must exercise the actual cache admission boundary.'
    assert not list(cache.root.iterdir())


def test_stop_after_json_does_not_inspect_audio(project, monkeypatch):
    cache, source, state = project
    cache.seal(KEY, source)
    before = snapshot(cache.root)
    stop_after(monkeypatch, jobs, 'read_json', state)
    original = jobs.regular_file

    def info(path):
        if state.stop:
            pytest.fail('Payload inspected after checkpoint read returned Stop')
        return original(path)

    monkeypatch.setattr(jobs, 'regular_file', info)
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert snapshot(cache.root) == before


def test_stop_during_corrupt_json_defers_quarantine_until_resume(project, monkeypatch):
    cache, source, state = project
    cache.seal(KEY, source)
    (cache.root / (KEY + '.json')).write_text('{', encoding='utf-8')
    before = snapshot(cache.root)
    original = jobs.read_json

    def read(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        finally:
            state.stop = True

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'read_json', read)
        with pytest.raises(jobs.RenderCancelled):
            cache.get(KEY)
    assert snapshot(cache.root) == before
    assert not (cache.root / 'quarantine').exists()
    state.stop = False
    assert cache.get(KEY) is None
    assert len(list((cache.root / 'quarantine').iterdir())) == 2


@pytest.mark.parametrize('point', ['json', 'wav', 'companion', 'invalid-json', 'invalid-wav'])
def test_stop_at_cache_read_boundary_keeps_payload(project, monkeypatch, point):
    cache, source, state = project
    cache.seal(KEY, source, companions=('.mid', '.music.json') if point == 'companion' else ())
    before = snapshot(cache.root)
    if point in ('json', 'invalid-json'):
        stop_after(monkeypatch, jobs, 'read_json', state,
                   failure=ValueError('bad checkpoint') if point == 'invalid-json' else None)
    elif point in ('wav', 'invalid-wav'):
        stop_after(monkeypatch, ffmpeg, 'wav_info', state,
                   failure=ValueError('bad WAV') if point == 'invalid-wav' else None)
    else:
        original = jobs.sha256_file

        def sha(path, **kwargs):
            value = original(path, **kwargs)
            if str(path).endswith('.music.json'):
                state.stop = True
            return value

        monkeypatch.setattr(jobs, 'sha256_file', sha)
    with pytest.raises(jobs.RenderCancelled):
        cache.get(KEY)
    assert snapshot(cache.root) == before
    assert not (cache.root / 'quarantine').exists()


def test_stopped_seal_never_opens_source(project, monkeypatch):
    cache, source, state = project
    state.stop = True

    def unexpected(*args, **kwargs):
        pytest.fail('A stopped seal inspected the source')

    monkeypatch.setattr(jobs, 'regular_file', unexpected)
    with pytest.raises(jobs.RenderCancelled):
        cache.seal(KEY, source)


@pytest.mark.parametrize('point', ['source-stat', 'wav', 'first-companion', 'metadata'])
def test_stop_during_seal_preflight(project, monkeypatch, point):
    cache, source, state = project
    companions = ('.mid', '.music.json')
    if point == 'source-stat':
        stop_after(monkeypatch, jobs, 'regular_file', state)
        monkeypatch.setattr(ffmpeg, 'wav_info', lambda *a, **k: pytest.fail('WAV read after Stop'))
    elif point == 'wav':
        stop_after(monkeypatch, ffmpeg, 'wav_info', state)
        companions = ('.missing',)
    elif point == 'first-companion':
        original = jobs.regular_file

        def info(path):
            if str(path).endswith('.music.json'):
                pytest.fail('Second companion read after Stop')
            result = original(path)
            if str(path).endswith('.mid'):
                state.stop = True
            return result

        monkeypatch.setattr(jobs, 'regular_file', info)
    else:
        original = jobs._json_bytes

        def encode(value):
            original(value)
            state.stop = True
            return b'x' * 65537

        monkeypatch.setattr(jobs, '_json_bytes', encode)
    before = snapshot(source.parent)
    with pytest.raises(jobs.RenderCancelled):
        cache.seal(KEY, source, companions=companions)
    assert snapshot(source.parent) == before
    assert not list(cache.root.iterdir())


@pytest.mark.parametrize('point', ['storage', 'disk-ample', 'disk-full'])
def test_stop_after_resource_measurement(project, monkeypatch, point):
    cache, _, state = project
    if point == 'storage':
        stop_after(monkeypatch, cache, '_retained_bytes', state)
        monkeypatch.setattr(jobs.shutil, 'disk_usage', lambda *a: pytest.fail('Disk query after Stop'))
    else:
        def disk(path):
            state.stop = True
            return SimpleNamespace(free=2**40 if point == 'disk-ample' else 0)
        monkeypatch.setattr(jobs.shutil, 'disk_usage', disk)
    with pytest.raises(jobs.RenderCancelled):
        cache.reserve(1)


def test_stop_after_payload_publication_rolls_back_uncommitted_chunk(project, monkeypatch):
    cache, source, state = project
    before = snapshot(source.parent)
    stop_after(monkeypatch, jobs, 'publish_new', state)
    with pytest.raises(jobs.RenderCancelled):
        cache.seal(KEY, source, companions=('.mid', '.music.json'))
    assert snapshot(source.parent) == before
    assert cache.used == 0


def test_late_stop_does_not_undo_committed_checkpoint(project, monkeypatch):
    cache, source, state = project
    stop_after(monkeypatch, jobs, 'atomic_json', state)
    path, info = cache.seal(KEY, source, companions=('.mid', '.music.json'))
    assert path.is_file() and (cache.root / (KEY + '.json')).is_file()
    before = snapshot(cache.root)
    state.stop = False
    assert cache.get(KEY) == (path, info)
    assert snapshot(cache.root) == before


def test_corruption_without_stop_is_quarantined(project):
    cache, source, _ = project
    path, _ = cache.seal(KEY, source, companions=('.mid', '.music.json'))
    path.write_bytes(b'broken')
    assert cache.get(KEY) is None
    assert not path.exists()
    assert len(list((cache.root / 'quarantine').iterdir())) == 4
    assert cache.used == jobs.storage_bytes(cache.root)


def test_24_chunks_resume_selective_edits_and_repair(tmp_path):
    root = tmp_path / 'cache'
    source = tmp_path / 'generated.wav'
    keys = [hashlib.sha256(f'chapter:{i}:text:original:take:1'.encode()).hexdigest() for i in range(24)]
    generated = []

    state = SimpleNamespace(stop=False)

    def render(cache, identities, stop_after_count=None):
        for n, key in enumerate(identities):
            if n == stop_after_count:
                state.stop = True
            if cache.get(key) is None:
                generated.append(key)
                cache.seal(key, wav(source, len(generated)))

    with pytest.raises(jobs.RenderCancelled):
        render(jobs.ChunkCache(root, cancelled=lambda: state.stop), keys, 6)
    assert len(generated) == 6
    state.stop = False
    first = snapshot(root)
    render(jobs.ChunkCache(root), keys)
    assert len(generated) == 24
    original = snapshot(root)
    assert all(original[name] == value for name, value in first.items())
    render(jobs.ChunkCache(root), keys)
    assert len(generated) == 24
    assert snapshot(root) == original
    edited = keys.copy()
    edited[4] = hashlib.sha256(b'chapter:4:text:edited:take:1').hexdigest()
    render(jobs.ChunkCache(root), edited)
    assert len(generated) == 25
    edited[12] = hashlib.sha256(b'chapter:12:text:original:take:2').hexdigest()
    render(jobs.ChunkCache(root), edited)
    assert len(generated) == 26
    after = snapshot(root)
    assert all(after[name] == value for name, value in original.items())
    (root / (edited[20] + '.wav')).write_bytes(b'corrupted')
    render(jobs.ChunkCache(root), edited)
    assert len(generated) == 27 and generated[-1] == edited[20]
    assert all(snapshot(root)[name] == value for name, value in after.items()
               if not name.startswith(edited[20]))
    assert len(list((root / 'quarantine').iterdir())) == 2
