"""A dialogue derivative must bind its PCM range to the verified master bytes."""
from hashlib import sha256
from pathlib import Path
import random
import struct
import wave

import pytest
from carr_library.audio import publishing


def _chunk(name, data):
    return name + struct.pack('<I', len(data)) + data + (b'\0' if len(data) % 2 else b'')


def _master(path, *, channels, rate, frames, before=0, after=0):
    width = channels * 2
    # A periodic byte ramp silently accepts an offset error of 256 bytes.
    # Use reproducible nonperiodic PCM to distinguish exact source positions.
    pcm = random.Random(20261206).randbytes(frames * width)
    fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * width, width, 16)
    body = b'WAVE' + _chunk(b'fmt ', fmt)
    if before:
        body += _chunk(b'JUNK', b'\xf1' * before)
    body += _chunk(b'data', pcm)
    if after:
        body += _chunk(b'JUNK', b'\xf2' * after)
    path.write_bytes(b'RIFF' + struct.pack('<I', len(body)) + body)
    return pcm


def _setup(tmp_path, monkeypatch, *, channels, rate, frames, before, after, start, end, stale=False):
    root = tmp_path / 'project'
    root.mkdir()
    private = tmp_path / 'private'
    private.mkdir()
    master = root / 'master.wav'
    pcm = _master(master, channels=channels, rate=rate, frames=frames, before=before, after=after)
    info = publishing.audio.wav_info(master)
    if stale:
        # A different valid layout can have the same size, rate, duration and
        # channels, but a different data offset. Simulate stale review metadata.
        alternative = root / 'alternative.wav'
        _master(alternative, channels=channels, rate=rate, frames=frames, before=after, after=before)
        stale_info = publishing.audio.wav_info(alternative)
        assert (stale_info.rate, stale_info.channels, stale_info.frames, stale_info.data_size) == (
            info.rate, info.channels, info.frames, info.data_size)
        assert alternative.stat().st_size == master.stat().st_size
        assert stale_info.data_offset != info.data_offset
        info = stale_info
    receipt = {'name': 'master.wav', 'size': master.stat().st_size,
               'sha256': sha256(master.read_bytes()).hexdigest()}
    service = publishing.PublicationService.__new__(publishing.PublicationService)
    service.root, service.private_root = root, private
    monkeypatch.setattr(service, '_reviewed_dialogue_range',
                        lambda *_: (master, receipt, info, start, end))
    # Isolate export admission, not PCM reading/writing or WAV geometry.
    monkeypatch.setattr(publishing, 'capture_export_destination', lambda *a, **k: object())
    def publish(path, payload, **kwargs):
        assert kwargs['require_absent']
        with Path(path).open('xb') as stream:
            stream.write(payload)
    monkeypatch.setattr(publishing, 'write_binary_export', publish)
    return service, master, receipt, pcm, tmp_path / 'line.wav'


@pytest.mark.parametrize('channels,rate', [(1, 8000), (2, 24000), (2, 48000)])
@pytest.mark.parametrize('before,after', [(16, 48), (48, 16), (8, 24)])
def test_stale_equal_duration_geometry_never_exports(tmp_path, monkeypatch, channels, rate, before, after):
    service, master, receipt, _, out = _setup(tmp_path, monkeypatch, channels=channels, rate=rate,
        frames=4096, before=before, after=after, start=25, end=100, stale=True)
    with pytest.raises(ValueError, match='geometry changed'):
        service.export_dialogue_line('run', 'line', out)
    assert not out.exists()
    assert sha256(master.read_bytes()).hexdigest() == receipt['sha256']


@pytest.mark.parametrize('channels,rate', [(1, 8000), (2, 24000), (2, 48000)])
@pytest.mark.parametrize('start,end', [(0, 1), (250000, 280000), (599999, 600000)])
@pytest.mark.parametrize('padding', [(32, 64), (17, 33)])
def test_exact_frames_across_hash_blocks(tmp_path, monkeypatch, channels, rate, start, end, padding):
    service, master, receipt, pcm, out = _setup(tmp_path, monkeypatch, channels=channels, rate=rate,
        frames=600000, before=padding[0], after=padding[1], start=start, end=end)
    result = service.export_dialogue_line('run', 'line', out)
    assert result['frames'] == end - start
    assert result['source_sha256'] == receipt['sha256']
    with wave.open(str(out), 'rb') as stream:
        assert (stream.getnchannels(), stream.getframerate(), stream.getsampwidth(), stream.getnframes()) == (
            channels, rate, 2, end - start)
        assert stream.readframes(end - start) == pcm[start * channels * 2:end * channels * 2]
    assert sha256(master.read_bytes()).hexdigest() == receipt['sha256']


@pytest.mark.parametrize('mutation', ['hash', 'size'])
def test_bad_receipt_never_exports(tmp_path, monkeypatch, mutation):
    service, master, receipt, _, out = _setup(tmp_path, monkeypatch, channels=2, rate=24000,
        frames=4096, before=16, after=32, start=25, end=100)
    original = sha256(master.read_bytes()).hexdigest()
    if mutation == 'hash':
        receipt['sha256'] = '0' * 64
    else:
        receipt['size'] += 1
    with pytest.raises(ValueError):
        service.export_dialogue_line('run', 'line', out)
    assert not out.exists()
    assert sha256(master.read_bytes()).hexdigest() == original


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4, 5, 6, 7, 8])
def test_cancelled_verification_does_not_publish(tmp_path, monkeypatch, stop_at):
    service, master, receipt, _, out = _setup(tmp_path, monkeypatch, channels=2, rate=24000,
        frames=600000, before=17, after=33, start=25, end=100)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(InterruptedError, match='Dialogue WAV export stopped'):
        service.export_dialogue_line('run', 'line', out, cancelled=cancelled)
    assert not out.exists()
    assert sha256(master.read_bytes()).hexdigest() == receipt['sha256']


@pytest.mark.parametrize('region', ['metadata', 'before', 'inside', 'after'])
def test_physical_same_size_master_mutation_never_exports(tmp_path, monkeypatch, region):
    service, master, receipt, _, out = _setup(
        tmp_path, monkeypatch, channels=2, rate=24000, frames=4096,
        before=16, after=32, start=25, end=100)
    info = publishing.audio.wav_info(master)
    offsets = {
        'metadata': 44,  # payload of the leading JUNK chunk, not its header
        'before': info.data_offset + 4,
        'inside': info.data_offset + 25 * 4,
        'after': info.data_offset + 4000 * 4,
    }
    with master.open('r+b') as stream:
        stream.seek(offsets[region])
        original = stream.read(1)
        assert len(original) == 1
        stream.seek(offsets[region])
        stream.write(bytes([original[0] ^ 1]))
    changed = master.read_bytes()
    assert len(changed) == receipt['size']
    assert sha256(changed).hexdigest() != receipt['sha256']
    assert publishing.audio.wav_info(master) == info
    with pytest.raises(ValueError, match='changed before the line could be exported'):
        service.export_dialogue_line('run', 'line', out)
    assert not out.exists()
    assert master.read_bytes() == changed


@pytest.mark.parametrize('channels,rate', [(1, 8000), (2, 24000), (2, 48000)])
@pytest.mark.parametrize('block', [1, 2])
@pytest.mark.parametrize('padding', [(17, 33), (32, 64)])
def test_exact_pcm_at_each_stream_block_boundary(tmp_path, monkeypatch, channels, rate, block, padding):
    width = channels * 2
    frames = 1100000
    before, after = padding
    # RIFF header + fmt chunk + leading JUNK header and padded payload + data header.
    offset = 44 + 8 + before + before % 2
    boundary = block * 1024**2
    center = (boundary - offset) // width
    start, end = center - 3, center + 5
    service, master, receipt, pcm, out = _setup(
        tmp_path, monkeypatch, channels=channels, rate=rate, frames=frames,
        before=before, after=after, start=start, end=end)
    assert publishing.audio.wav_info(master).data_offset == offset
    assert offset + start * width < boundary < offset + end * width
    lo, hi = start * width, end * width
    expected = pcm[lo:hi]
    # Demonstrate the oracle rejects one-frame shifts and the old ramp period.
    assert expected != pcm[lo - width:hi - width]
    assert expected != pcm[lo + width:hi + width]
    assert expected != pcm[lo + 256:hi + 256]
    result = service.export_dialogue_line('run', 'line', out)
    assert result['frames'] == end - start
    assert result['source_sha256'] == receipt['sha256']
    with wave.open(str(out), 'rb') as stream:
        assert (stream.getnchannels(), stream.getframerate(), stream.getsampwidth(), stream.getnframes()) == (
            channels, rate, 2, end - start)
        assert stream.readframes(end - start) == expected
    assert sha256(master.read_bytes()).hexdigest() == receipt['sha256']
