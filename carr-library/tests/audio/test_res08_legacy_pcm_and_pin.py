"""Historical queue PCM admission and idempotent derivative pin cancellation."""
from hashlib import sha256
import struct
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import legacy_playlist_state as legacy
from carr_library.audio import playback_processing as processing
from carr_library.audio.playback_processing import PreparedPlayback


def item_for(path):
    with wave.open(str(path), 'rb') as audio:
        frames, rate, channels, width = (audio.getnframes(), audio.getframerate(),
                                        audio.getnchannels(), audio.getsampwidth())
    raw = path.read_bytes()
    return dict(frames=frames, sample_rate=rate, channels=channels,
                sample_width=width, size_bytes=len(raw), sha256=sha256(raw).hexdigest())


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_exact_legacy_widths(tmp_path, width, channels):
    path = tmp_path / 'Запис.wav'
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((channels, width, 16000, 0, 'NONE', 'not compressed'))
        audio.writeframes(bytes(width * channels * 5))
    item = item_for(path)
    assert legacy.verify_pcm(path, item) == legacy.native_identity(path)
    assert sha256(path.read_bytes()).hexdigest() == item['sha256']


@pytest.mark.parametrize('missing_tail', [False, True])
@pytest.mark.parametrize('width,channels', [(1, 2), (2, 1), (2, 2), (3, 1), (3, 2), (4, 1), (4, 2)])
def test_partial_final_frame_is_not_valid_pcm(tmp_path, width, channels, missing_tail):
    path = tmp_path / 'partial.wav'
    align = width * channels
    data = bytes(5 * align + 1)
    fmt = struct.pack('<HHIIHH', 1, channels, 16000, 16000 * align, align, width * 8)
    body = b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt
    body += b'data' + struct.pack('<I', len(data)) + data + bytes(len(data) % 2)
    raw = b'RIFF' + struct.pack('<I', len(body)) + body
    if missing_tail:
        raw = raw[:-(1 + len(data) % 2)]
    path.write_bytes(raw)
    item = item_for(path)
    assert item['frames'] == 5
    with pytest.raises(ValueError, match='incomplete audio frame'):
        legacy.verify_pcm(path, item)


def test_cancelled_empty_historical_inventory():
    with pytest.raises(InterruptedError):
        legacy.validate_historical([], lambda name: pytest.fail(name), cancelled=lambda: True)


def test_cancelled_inventory_stops_before_later_rows():
    calls = []
    def cancelled():
        calls.append(None)
        return len(calls) == 3
    rows = [{'filename': 'first'}, {'filename': 'second'}, {}]
    with pytest.raises(InterruptedError):
        legacy.validate_historical(rows, lambda name: pytest.fail(name), cancelled=cancelled)
    assert len(calls) == 3


def test_duplicate_inventory_still_rejected():
    with pytest.raises(ValueError, match='Repeated historical inventory'):
        legacy.validate_historical([{'filename': 'x'}, {'filename': 'x'}], lambda name: pytest.fail(name))


def test_cancelled_absent_provenance(tmp_path):
    with pytest.raises(InterruptedError):
        legacy.provenance_assets(tmp_path, '0' * 32, cancelled=lambda: True)


@pytest.mark.parametrize('already_pinned', [False, True])
def test_pre_cancelled_pin_does_not_read_or_touch_existing_owner(already_pinned, monkeypatch):
    monkeypatch.setattr(processing, 'verified_reader',
                        lambda *a, **k: pytest.fail('cancelled input read'))
    owner = object() if already_pinned else None
    prepared = SimpleNamespace(invalid=False, _temporary=object(), _reader=owner,
                               audio=object(), audio_identity=(),
                               ready=lambda: pytest.fail('cancelled ready check'))
    with pytest.raises(InterruptedError):
        PreparedPlayback.pin(prepared, cancelled=lambda: True)
    assert prepared._reader is owner


def test_uncancelled_existing_pin_remains_idempotent():
    calls = []
    prepared = SimpleNamespace(invalid=False, _temporary=object(), _reader=object(),
                               ready=lambda: calls.append('ready'))
    assert PreparedPlayback.pin(prepared) is prepared
    assert calls == ['ready']
