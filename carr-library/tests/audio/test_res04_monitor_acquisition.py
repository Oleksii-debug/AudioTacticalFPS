"""Failed capture-reader acquisition must close or retain the owned handle."""
import os
from types import SimpleNamespace

import pytest
from carr_library.audio import recording_monitor as monitor


@pytest.mark.parametrize('fault', ['fileno', 'fstat', 'identity', 'links', 'cancel'])
@pytest.mark.parametrize('close_fails', [False, True])
def test_failed_capture_reader_acquisition(tmp_path, monkeypatch, fault, close_fails):
    path = tmp_path / 'capture.wav'
    path.write_bytes(b'RIFF')
    opened = []
    class Reader:
        def __init__(self):
            self.raw = path.open('rb')
            self.attempts = 0
        def fileno(self):
            if fault == 'fileno':
                raise OSError('fileno failed')
            return self.raw.fileno()
        def close(self):
            self.attempts += 1
            if close_fails and self.attempts == 1:
                raise OSError('close failed')
            self.raw.close()
    def acquire(_path):
        reader = Reader()
        opened.append(reader)
        return reader
    def fstat(fd):
        if fault == 'fstat':
            raise OSError('fstat failed')
        stat = os.fstat(fd)
        return SimpleNamespace(st_dev=stat.st_dev, st_ino=stat.st_ino + (fault == 'identity'),
                               st_nlink=2 if fault == 'links' else stat.st_nlink)
    def submit(_data):
        pytest.fail('A failed acquisition must not submit audio.')
    monkeypatch.setattr(monitor, '_open_json_file', acquire)
    monkeypatch.setattr(monitor, 'os', SimpleNamespace(fstat=fstat))
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, SimpleNamespace(submit=submit))
    expected = (OSError if close_fails or fault in ('fileno', 'fstat') else
                monitor.AudioCancelled if fault == 'cancel' else monitor.AudioError)
    try:
        with pytest.raises(expected):
            tap.poll(cancelled=lambda: fault == 'cancel' and bool(opened))
        assert len(opened) == 1
        reader = opened[0]
        assert reader.attempts == 1
        assert tap.identity is None
        assert tap.position == tap.submitted_frames == tap.dropped_frames == 0
        if close_fails:
            assert tap.stream is reader and not reader.raw.closed
            tap.close()
            assert reader.attempts == 2
        assert tap.stream is None and reader.raw.closed
        assert path.read_bytes() == b'RIFF'
    finally:
        for reader in opened:
            reader.raw.close()


@pytest.mark.parametrize('rate', [16000, 48000])
@pytest.mark.parametrize('channels', [1, 2])
def test_capture_reader_reopens_after_failed_validation_without_losing_pcm(tmp_path, monkeypatch, rate, channels):
    import struct
    import wave
    path = tmp_path / 'capture.wav'
    frames = 100
    payload = struct.pack('<h', -1234) * frames * channels
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        writer.writeframes(payload)
    original = path.read_bytes()
    readers, blocks = [], []
    def acquire(_path):
        reader = path.open('rb')
        readers.append(reader)
        return reader
    def fstat(fd):
        if len(readers) == 1:
            raise OSError('first identity inspection failed')
        return os.fstat(fd)
    def submit(data):
        blocks.append(data)
        return True
    monkeypatch.setattr(monitor, '_open_json_file', acquire)
    monkeypatch.setattr(monitor, 'os', SimpleNamespace(fstat=fstat))
    tap = monitor.RecordingMonitorTap(path, rate, channels, frames, SimpleNamespace(submit=submit))
    try:
        with pytest.raises(OSError, match='first identity inspection failed'):
            tap.poll()
        assert readers[0].closed and tap.stream is None and not blocks
        tap.poll()
        tap.poll()  # A repeated poll must not replay old frames.
        assert len(readers) == 2 and b''.join(blocks) == payload
        assert tap.position == tap.submitted_frames == frames and tap.dropped_frames == 0
        tap.close()
        assert all(reader.closed for reader in readers)
        assert path.read_bytes() == original
    finally:
        for reader in readers:
            reader.close()
