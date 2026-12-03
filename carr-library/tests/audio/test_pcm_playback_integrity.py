"""Real source mutation at a PCM read boundary; synthetic native output only."""
from contextlib import contextmanager
import os
import threading
import time

import pytest

from carr_library.audio import playback
from tests.audio.test_playback import SyntheticDevice
from tests.audio.test_res08_playback_source import make_pcm


@pytest.mark.skipif(os.name == 'nt', reason='Windows payload readers exclude these writers; separately tested')
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('changed_read', [1, 2])
def test_source_changed_inside_read_is_never_submitted_or_started(tmp_path, monkeypatch, rf64, changed_read):
    path = make_pcm(tmp_path / 'Поточне.wav', 8000, 2, rf64)
    reader = playback.verified_reader
    reads, changed, devices = [], [], []

    class ReadBoundary:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, count):
            reads.append(count)
            if len(reads) == changed_read:
                # The outer loop has already admitted this source. Change real
                # bytes at the subsequent read, retaining its size and mtime.
                # POSIX ctime still identifies the replacement; Windows would
                # refuse the writer while the existing payload reader is held.
                before = path.stat()
                with path.open('r+b') as output:
                    output.seek(self.stream.tell())
                    output.write(b'\x11\x22\x33\x44' * (count // 4))
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                after = path.stat()
                assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)
                changed.append(True)
            return self.stream.read(count)

    @contextmanager
    def at_read_boundary(*args, **kwargs):
        with reader(*args, **kwargs) as stream:
            if threading.current_thread().name == 'CARR native PCM playback':
                yield ReadBoundary(stream)
            else:
                yield stream

    class ObservedDevice(SyntheticDevice):
        def __init__(self, info, device_id):
            super().__init__(info, device_id)
            self.submitted, self.resumes = [], 0

        def submit(self, data):
            self.submitted.append(data)
            return super().submit(data)

        def resume(self):
            self.resumes += 1
            super().resume()

    def factory(info, device_id):
        device = ObservedDevice(info, device_id)
        devices.append(device)
        return device

    monkeypatch.setattr(playback, 'verified_reader', at_read_boundary)
    with playback.PCMPlayer(buffer_ms=10, buffer_count=2, _backend_factory=factory) as player:
        player.play(path)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and player.status().state not in ('error', 'completed'):
            time.sleep(.002)
        status = player.status()
        assert changed and status.state == 'error' and 'changed' in status.error
        device, = devices
        assert len(device.submitted) == changed_read - 1
        assert not any(b'\x11\x22\x33\x44' in data for data in device.submitted)
        assert device.resumes == 0
        assert device.closed and not device.active
        assert status.buffered_bytes == 0
