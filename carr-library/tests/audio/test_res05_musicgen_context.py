"""Canonical bounded continuation context; no AudioCraft weights required."""
import struct
import wave
from pathlib import Path

import pytest
from carr_library.audio.music import _musicgen_context


def _pcm(path, rate, frames, kind, channels=1):
    pattern = bytes(range(256))
    length = frames * channels * 2
    data = (pattern * ((length + 255) // 256))[:length]
    fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * channels * 2, channels * 2, 16)
    if kind == 'extensible':
        fmt = struct.pack('<H', 65534) + fmt[2:] + struct.pack('<HHI', 22, 16, 4 if channels == 1 else 3) + bytes.fromhex('0100000000001000800000aa00389b71')
    fmt_chunk = b'fmt ' + struct.pack('<I', len(fmt)) + fmt
    if kind == 'rf64':
        total = 12 + 36 + len(fmt_chunk) + 8 + length
        head = b'RF64\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, total - 8, length, frames, 0)
        payload = head + fmt_chunk + b'data\xff\xff\xff\xff' + data
    else:
        body = b'WAVE' + fmt_chunk + b'data' + struct.pack('<I', length) + data
        payload = b'RIFF' + struct.pack('<I', len(body)) + body
    path.write_bytes(payload)
    return data


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('length', ['one', 'five', 'long'])
@pytest.mark.parametrize('kind', ['pcm', 'extensible', 'rf64'])
def test_context_is_bounded_canonical_and_bit_exact(tmp_path, rate, length, kind):
    frames = {'one': 1, 'five': rate * 5, 'long': rate * 5 + 17}[length]
    previous = tmp_path / 'previous.wav'
    data = _pcm(previous, rate, frames, kind)
    original = previous.read_bytes()
    with _musicgen_context(previous, tmp_path, lambda: False) as staged:
        assert staged != previous and staged.parent != tmp_path
        head = staged.read_bytes()[:44]
        # WAVE_FORMAT_PCM (1), not EXTENSIBLE (65534); legacy wave can open it.
        assert head[:4] == b'RIFF' and struct.unpack_from('<H', head, 20)[0] == 1
        with wave.open(str(staged), 'rb') as audio:
            count = min(frames, rate * 5)
            assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getnframes()) == (1, 2, rate, count)
            assert audio.readframes(count) == data[-count * 2:]
    assert not staged.exists() and not staged.parent.exists()
    assert previous.read_bytes() == original


def test_no_context_for_initial_chunk(tmp_path):
    with _musicgen_context(None, tmp_path, lambda: False) as staged:
        assert staged is None
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('stop_at', [1, 2, 3, 5])
def test_cancelled_context_does_not_leave_scratch(tmp_path, stop_at):
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 96000, 96000 * 6, 'extensible')
    original = previous.read_bytes()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(InterruptedError):
        with _musicgen_context(previous, tmp_path, cancelled):
            pytest.fail('Cancelled context reached the worker')
    assert previous.read_bytes() == original
    assert list(tmp_path.iterdir()) == [previous]


def test_reject_stereo_and_cleanup(tmp_path):
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 48000, 64, 'pcm', channels=2)
    with pytest.raises(ValueError, match='mono'):
        with _musicgen_context(previous, tmp_path, lambda: False):
            pytest.fail('Stereo context reached the worker')
    assert list(tmp_path.iterdir()) == [previous]


def test_reject_truncated_and_cleanup(tmp_path):
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 48000, 64, 'extensible')
    previous.write_bytes(previous.read_bytes()[:-2])
    with pytest.raises(ValueError):
        with _musicgen_context(previous, tmp_path, lambda: False):
            pytest.fail('Truncated context reached the worker')
    assert list(tmp_path.iterdir()) == [previous]


def test_worker_exception_cleans_staged_context(tmp_path):
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 48000, 64, 'pcm')
    with pytest.raises(RuntimeError, match='worker'):
        with _musicgen_context(previous, tmp_path, lambda: False):
            raise RuntimeError('worker failed')
    assert list(tmp_path.iterdir()) == [previous]


@pytest.mark.parametrize('kind', ['pcm', 'extensible', 'rf64', None])
def test_musicgen_worker_receives_staged_context(tmp_path, monkeypatch, kind):
    import json
    from types import SimpleNamespace
    from carr_library.audio import music

    previous = None
    if kind is not None:
        previous = tmp_path / 'prior.wav'
        data = _pcm(previous, 96000, 96000 * 5 + 17, kind)
    root = tmp_path / 'model'
    (root / 'hf-cache').mkdir(parents=True)
    manifest = SimpleNamespace(root=root, files=(), settings={
        'source_revision': music.MUSICGEN_SOURCE, 'python': 'python', 'device': 'cpu'},
        asset=lambda name: root / name)
    monkeypatch.setattr(music, '_binary', str)
    observed = []
    target = tmp_path / 'chunk.partial.wav'

    def fake_run(arguments, **kwargs):
        if 'data' in kwargs:
            request = json.loads(kwargs['data'])
            value = request['previous']
            if kind is None:
                assert value is None
            else:
                context = Path(value)
                observed.append(context)
                assert context != previous
                assert struct.unpack_from('<H', context.read_bytes(), 20)[0] == 1
                with wave.open(str(context), 'rb') as audio:
                    assert audio.getnframes() == 96000 * 5
                    assert audio.readframes(audio.getnframes()) == data[-96000 * 5 * 2:]
            output = Path(request['output'])
            from tests.audio.musicgen_float_fixture import float_wave
            float_wave(output, [.125] * 8000, 1)
            return json.dumps({'engine': 'musicgen', 'frames': 8000, 'sample_rate': 8000, 'channels': 1}).encode()
        assert Path(arguments[-1]) == target
        _pcm(target, 8000, 8000, 'pcm')
        return b''

    monkeypatch.setattr(music, '_run', fake_run)
    # This test isolates context staging; native metering is covered by the
    # float parent tests and is not simulated as a successful real execution.
    monkeypatch.setattr(music, '_measure_music_true_peak', lambda *args, **kwargs: -20.0)
    music._render_musicgen_chunk(target, frame_count=8000, sample_rate=8000, mood='calm', tempo=90,
        seed=3, gain=.18, ffmpeg='/local/ffmpeg', manifest=manifest, previous=previous, cancelled=lambda: False)
    assert target.exists()
    assert all(not context.exists() for context in observed)
    if previous is not None:
        assert previous.exists()


def test_header_to_copy_replacement_fails_closed(tmp_path, monkeypatch):
    from carr_library.audio import ffmpeg
    previous = tmp_path / 'previous.wav'
    replacement = tmp_path / 'replacement.wav'
    _pcm(previous, 8000, 100, 'pcm')
    _pcm(replacement, 8000, 100, 'pcm')
    old = ffmpeg.wav_info
    def changed(path, **kwargs):
        info = old(path, **kwargs)
        replacement.replace(previous)
        return info
    monkeypatch.setattr(ffmpeg, 'wav_info', changed)
    with pytest.raises(RuntimeError, match='changed'):
        with _musicgen_context(previous, tmp_path, lambda: False):
            pytest.fail('A replaced continuation source reached the worker.')
    assert list(tmp_path.iterdir()) == [previous]


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('rf64', ['auto', 'always'])
def test_native_ffmpeg_context_is_portable_and_exact(tmp_path, rate, rf64):
    import subprocess
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.audio.ffmpeg import wav_info

    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Native FFmpeg fixture unavailable.')
    source = tmp_path / 'native.wav'
    frames = rate * 5 + 17
    subprocess.run([executable, '-hide_banner', '-loglevel', 'error', '-nostdin',
        '-protocol_whitelist', 'file', '-f', 'lavfi', '-i', f'sine=f=337:r={rate}',
        '-af', f'atrim=end_sample={frames}', '-ac', '1', '-c:a', 'pcm_s16le',
        '-rf64', rf64, '-n', str(source)], check=True, timeout=30)
    info = wav_info(source)
    original = source.read_bytes()
    assert info.frames == frames
    with _musicgen_context(source, tmp_path, lambda: False) as staged:
        assert struct.unpack_from('<H', staged.read_bytes(), 20)[0] == 1
        with wave.open(str(staged), 'rb') as audio:
            assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getnframes()) == (1, 2, rate, rate * 5)
            assert audio.readframes(rate * 5) == original[info.data_offset + 34:info.data_offset + info.data_size]
    assert source.read_bytes() == original and not staged.exists()


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_context_bound_to_exact_parent_bytes(tmp_path, rate):
    import hashlib
    previous = tmp_path / 'previous.wav'
    data = _pcm(previous, rate, rate * 6, 'pcm')
    expected = hashlib.sha256(previous.read_bytes()).hexdigest()
    with _musicgen_context(previous, tmp_path, lambda: False, expected_sha256=expected) as staged:
        with wave.open(str(staged), 'rb') as audio:
            assert audio.getnframes() == rate * 5
            assert audio.readframes(rate * 5) == data[-rate * 10:]
        assert list(staged.parent.iterdir()) == [staged]
    assert list(tmp_path.iterdir()) == [previous]


@pytest.mark.parametrize('where', ['before_tail', 'tail'])
def test_context_rejects_changed_parent_even_with_valid_geometry(tmp_path, where):
    import hashlib
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 8000, 48000, 'pcm')
    expected = hashlib.sha256(previous.read_bytes()).hexdigest()
    with previous.open('r+b') as stream:
        if where == 'before_tail':
            stream.seek(44)
        else:
            stream.seek(-2, 2)
        stream.write(b'\x08\x00')
    with pytest.raises(ValueError, match='parent hash'):
        with _musicgen_context(previous, tmp_path, lambda: False, expected_sha256=expected):
            pytest.fail('A substituted checkpoint reached the worker.')
    assert list(tmp_path.iterdir()) == [previous]


@pytest.mark.parametrize('stop_at', [1, 2, 5, 10])
def test_bound_context_cancellation_removes_snapshot(tmp_path, stop_at):
    import hashlib
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 96000, 96000 * 6, 'pcm')
    original = previous.read_bytes()
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at

    with pytest.raises(InterruptedError):
        with _musicgen_context(previous, tmp_path, cancelled,
                               expected_sha256=hashlib.sha256(original).hexdigest()):
            pytest.fail('Cancelled snapshot reached the worker.')
    assert previous.read_bytes() == original
    assert list(tmp_path.iterdir()) == [previous]


def test_bound_context_byte_budget(tmp_path):
    import hashlib
    previous = tmp_path / 'previous.wav'
    _pcm(previous, 96000, 5 * 1024**2, 'pcm')
    expected = hashlib.sha256(previous.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='byte budget'):
        with _musicgen_context(previous, tmp_path, lambda: False, expected_sha256=expected):
            pytest.fail('Oversized checkpoint reached the worker.')
    assert list(tmp_path.iterdir()) == [previous]


def test_musicgen_worker_not_launched_for_wrong_parent(tmp_path, monkeypatch):
    import hashlib
    from types import SimpleNamespace
    from carr_library.audio import music
    previous = tmp_path / 'prior.wav'
    _pcm(previous, 8000, 48000, 'pcm')
    expected = hashlib.sha256(previous.read_bytes()).hexdigest()
    with previous.open('r+b') as stream:
        stream.seek(-2, 2)
        stream.write(b'\x08\x00')
    root = tmp_path / 'model'
    (root / 'hf-cache').mkdir(parents=True)
    manifest = SimpleNamespace(root=root, files=(), settings={
        'source_revision': music.MUSICGEN_SOURCE, 'python': 'python', 'device': 'cpu'},
        asset=lambda name: root / name)
    monkeypatch.setattr(music, '_binary', str)
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: pytest.fail('Worker must not launch.'))
    target = tmp_path / 'chunk.partial.wav'
    with pytest.raises(ValueError, match='parent hash'):
        music._render_musicgen_chunk(target, frame_count=8000, sample_rate=8000,
            mood='calm', tempo=90, seed=3, gain=.18, ffmpeg='/local/ffmpeg',
            manifest=manifest, previous=previous, cancelled=lambda: False,
            previous_sha256=expected)
    assert not target.exists()
    assert set(tmp_path.iterdir()) == {previous, root}
