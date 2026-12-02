"""An inaccessible cache is not a corrupt cache; retry without regeneration."""
import errno
import hashlib
import json
import wave

import pytest
from carr_library.audio import ffmpeg, jobs

KEY = 'e' * 64
POINTS = ('receipt', 'audio_hash', 'audio_format', 'midi_hash', 'music_hash')


def make_cache(tmp_path):
    state = {'stop': False}
    cache = jobs.ChunkCache(tmp_path / 'черга', cancelled=lambda: state['stop'])
    audio = cache.root / (KEY + '.wav')
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 32)
    def record(path):
        raw = path.read_bytes()
        return dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    meta = cache.root / (KEY + '.json')
    info = dict(schema_version=1, key=KEY, frames=32, sample_rate=16000,
                channels=1, companions=[], **record(audio))
    for suffix, payload in (('.mid', b'MThd'), ('.music.json', b'{"cue":1}')):
        path = cache.root / (KEY + suffix)
        path.write_bytes(payload)
        info['companions'].append(dict(name=path.name, **record(path)))
    meta.write_text(json.dumps(info), encoding='utf-8')
    return cache, state, audio, info


def snapshot(cache):
    return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
            for p in cache.root.iterdir() if p.is_file()}


def inject(patch, point, failure):
    if point == 'receipt':
        patch.setattr(jobs, 'read_json', failure)
    elif point == 'audio_format':
        patch.setattr(ffmpeg, 'wav_info', failure)
    else:
        real = jobs.sha256_file
        suffix = {'audio_hash': '.wav', 'midi_hash': '.mid', 'music_hash': '.music.json'}[point]
        def hashing(path, **kwargs):
            if path.name == KEY + suffix:
                return failure(path, **kwargs)
            return real(path, **kwargs)
        patch.setattr(jobs, 'sha256_file', hashing)


@pytest.mark.parametrize('point', POINTS)
@pytest.mark.parametrize('code', [errno.EACCES, errno.EBUSY, errno.EIO])
def test_uncertain_io_keeps_cache_reusable(tmp_path, monkeypatch, point, code):
    cache, _, audio, info = make_cache(tmp_path)
    before = snapshot(cache)
    def failure(*args, **kwargs):
        raise OSError(code, 'controlled inaccessible component')
    with monkeypatch.context() as patch:
        inject(patch, point, failure)
        with pytest.raises(OSError) as exc:
            cache.get(KEY)
        assert exc.value.errno == code
    assert snapshot(cache) == before
    assert not (cache.root / 'quarantine').exists()
    reopened = jobs.ChunkCache(cache.root)
    assert reopened.get(KEY) == (audio, info)
    assert snapshot(reopened) == before
    assert reopened.used == sum(len(value[2]) for value in before.values())


@pytest.mark.parametrize('point', POINTS)
def test_stop_precedes_uncertain_io(tmp_path, monkeypatch, point):
    cache, state, audio, info = make_cache(tmp_path)
    before = snapshot(cache)
    def failure(*args, **kwargs):
        state['stop'] = True
        raise OSError(errno.EACCES, 'controlled inaccessible component')
    with monkeypatch.context() as patch:
        inject(patch, point, failure)
        with pytest.raises(jobs.RenderCancelled):
            cache.get(KEY)
    assert not (cache.root / 'quarantine').exists()
    assert snapshot(cache) == before
    state['stop'] = False
    assert cache.get(KEY) == (audio, info)


@pytest.mark.parametrize('fault', ['missing_receipt', 'missing_companion', 'corrupt_payload'])
def test_proven_incomplete_or_corrupt_cache_still_quarantined(tmp_path, fault):
    cache, _, audio, _ = make_cache(tmp_path)
    if fault == 'missing_receipt':
        (cache.root / (KEY + '.json')).unlink()
    elif fault == 'missing_companion':
        (cache.root / (KEY + '.mid')).unlink()
    else:
        data = audio.read_bytes()
        audio.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    before = snapshot(cache)
    assert cache.get(KEY) is None
    assert not snapshot(cache)
    retained = list((cache.root / 'quarantine').iterdir())
    assert sorted(p.read_bytes() for p in retained) == sorted(v[2] for v in before.values())
    assert cache.used == sum(len(v[2]) for v in before.values())



@pytest.mark.skipif(__import__('sys').platform != 'win32', reason='Native Windows file sharing contract')
@pytest.mark.parametrize('suffix', ['.json', '.wav', '.mid', '.music.json'])
def test_native_writer_conflict_preserves_cache(tmp_path, suffix):
    """Hold an actual Win32 writer handle; no monkeypatched I/O or fake lock."""
    import ctypes
    from ctypes import wintypes

    cache, _, audio, info = make_cache(tmp_path)
    before = snapshot(cache)
    target = cache.root / (KEY + suffix)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
    # The receipt reader permits shared writers, so deny its read access
    # explicitly. Immutable payload readers themselves deny shared writers.
    # Allow deletion to exercise the old erroneous quarantine path as well.
    share = 0x6 if suffix == '.json' else 0x7
    handle = create(str(target), 0x40000000, share, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        with pytest.raises(OSError) as exc:
            cache.get(KEY)
        assert getattr(exc.value, 'winerror', None) == 32
        assert not (cache.root / 'quarantine').exists()
    finally:
        if not close(handle):
            raise ctypes.WinError(ctypes.get_last_error())
    assert snapshot(cache) == before
    restarted = jobs.ChunkCache(cache.root)
    assert restarted.get(KEY) == (audio, info)
    assert snapshot(restarted) == before
    assert restarted.used == sum(len(value[2]) for value in before.values())
