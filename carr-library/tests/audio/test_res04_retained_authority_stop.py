"""Stop must not acknowledge retained bookmark or historical PCM results."""
from hashlib import sha256
from pathlib import Path
import wave

import pytest

from carr_library.audio import legacy_playlist_state as schema
from carr_library.reader.reading_state import ReadingLocation, ReadingState


def test_bookmarks_cancel_after_real_read_without_mutating_state(tmp_path, monkeypatch):
    state = ReadingState(tmp_path)
    location = ReadingLocation('library', 'edition', 'revision', 'logical_segment', 1,
        sha256(b'exact text').hexdigest(), sha256(b'exact asset').hexdigest())
    saved = state.add_bookmark(location, 'Retained')
    before = state.path.read_bytes()
    stopped = False
    original = state._read

    def stop_after_read(*, cancelled=lambda: False):
        nonlocal stopped
        result = original(cancelled=cancelled)
        stopped = True
        return result

    with monkeypatch.context() as patch:
        patch.setattr(state, '_read', stop_after_read)
        with pytest.raises(InterruptedError):
            state.bookmarks('library', 'edition', cancelled=lambda: stopped)
    assert state.path.read_bytes() == before
    assert state.bookmarks('library', 'edition') == (saved,)


def test_historical_pcm_stop_after_final_native_identity_never_acknowledges(tmp_path, monkeypatch):
    path = tmp_path / 'exact.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 64, 'NONE', 'PCM'))
        stream.writeframes(b'\x01\x00' * 64)
    before = path.read_bytes()
    item = {'size_bytes': len(before), 'sha256': sha256(before).hexdigest(),
            'channels': 1, 'sample_width': 2, 'sample_rate': 8000, 'frames': 64}
    original = schema.native_identity
    calls = []

    def final_identity(selected):
        pin = original(selected)
        calls.append(Path(selected))
        return pin

    with monkeypatch.context() as patch:
        patch.setattr(schema, 'native_identity', final_identity)
        with pytest.raises(InterruptedError):
            schema.verify_pcm(path, item, cancelled=lambda: len(calls) >= 2)
    assert calls == [path, path]
    assert path.read_bytes() == before
    assert schema.verify_pcm(path, item) == original(path)
