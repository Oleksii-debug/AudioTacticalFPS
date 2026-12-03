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
