"""Failed capture-reader acquisition must close or retain the owned handle."""
import os
from types import SimpleNamespace

import pytest
from carr_library.audio import recording_monitor as monitor


@pytest.mark.parametrize('fault', ['fileno', 'fstat', 'identity', 'links', 'cancel'])
@pytest.mark.parametrize('close_fails', [False, True])
def test_failed_capture_reader_acquisition(tmp_path, monkeypatch, fault, close_fails):
    import wave
    path = tmp_path / 'Запис.wav'
    payload = b'\x11\x22' * 100
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        writer.writeframes(payload)
    original = path.read_bytes()
    opened, blocks = [], []
    primary = OSError(f'{fault} failed')
    cleanup = OSError('close failed')
    failed = True

    class Reader:
        def __init__(self):
            self.raw = path.open('rb')
            self.attempts = 0

        def fileno(self):
            if failed and fault == 'fileno':
                raise primary
            return self.raw.fileno()

        def close(self):
            self.attempts += 1
            if failed and close_fails and self.attempts == 1:
                raise cleanup
            self.raw.close()

        def seek(self, *args):
            return self.raw.seek(*args)

        def read(self, *args):
            return self.raw.read(*args)

    def acquire(_path):
        reader = Reader()
        opened.append(reader)
        return reader

    def fstat(fd):
        if failed and fault == 'fstat':
            raise primary
        stat = os.fstat(fd)
        if not failed:
            return stat
        return SimpleNamespace(st_dev=stat.st_dev, st_ino=stat.st_ino + (fault == 'identity'),
                               st_nlink=2 if fault == 'links' else stat.st_nlink, st_size=stat.st_size)

    def submit(data):
        blocks.append(data)
        return True

    monkeypatch.setattr(monitor, '_open_json_file', acquire)
    monkeypatch.setattr(monitor, 'os', SimpleNamespace(fstat=fstat))
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 100, SimpleNamespace(submit=submit))
    expected = (OSError if fault in ('fileno', 'fstat') else
                monitor.AudioCancelled if fault == 'cancel' else monitor.AudioError)
    try:
        with pytest.raises(expected) as caught:
            tap.poll(cancelled=lambda: failed and fault == 'cancel' and bool(opened))
        if fault in ('fileno', 'fstat'):
            assert caught.value is primary
        elif fault == 'cancel':
            assert str(caught.value) == 'Monitoring cancelled.'
        else:
            assert str(caught.value) == 'The private recording changed while monitoring opened it.'
        if close_fails:
            assert caught.value.__cause__ is cleanup
        assert len(opened) == 1 and not blocks
        assert tap.identity is None
        assert tap.position == tap.submitted_frames == tap.dropped_frames == 0
        assert opened[0].attempts == 1
        if close_fails:
            assert tap.stream is opened[0] and not opened[0].raw.closed
        else:
            assert tap.stream is None and opened[0].raw.closed
        failed = False
        tap.close()
        assert opened[0].raw.closed and tap.stream is None
        assert opened[0].attempts == (2 if close_fails else 1)
        tap.poll()
        tap.poll()
        assert len(opened) == 2 and blocks == [payload]
        assert tap.submitted_frames == tap.position == 100 and tap.dropped_frames == 0
        assert path.read_bytes() == original
        tap.close()
        assert tap.stream is None and all(reader.raw.closed for reader in opened)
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
