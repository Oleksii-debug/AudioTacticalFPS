"""ADTS/ASF extent settlement must not hide a primary Stop or read error."""
import errno
from hashlib import sha256
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker


@pytest.fixture(scope='module', params=['aac', 'wma'])
def encoded(request, tmp_path_factory):
    kind = request.param
    directory = tmp_path_factory.mktemp('restore')
    source = directory / ('Джерело Ω.' + kind)
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'Local FFmpeg is required for this qualification'
    codec = 'aac' if kind == 'aac' else 'wmav2'
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-f', 'lavfi',
        '-i', 'sine=frequency=444:sample_rate=44100:duration=1.3', '-ac', '1',
        '-c:a', codec, '-b:a', '64k', str(source)], check=True, timeout=30)
    return kind, source.read_bytes()


@pytest.mark.parametrize('fault', ['normal', 'late-stop', 'unknown-late-stop',
    'read-error', 'read-and-restore-error', 'read-late-stop', 'read-late-stop-restore-error', 'stop-and-restore-error', 'late-stop-restore-error', 'restore-error'])
def test_extent_restore_settlement(encoded, fault, tmp_path):
    kind, data = encoded
    if fault == 'unknown-late-stop':
        data = b'unknown framing, delegated to the decoder'
    path = tmp_path / ('Збережений Ω.' + kind)
    path.write_bytes(data)
    before = sha256(data).digest()
    position = 7
    stopped = fault == 'stop-and-restore-error'
    primary = OSError(errno.EIO, 'controlled primary read error')
    cleanup = OSError(errno.EIO, 'controlled reader restoration error')
    restore_attempts = 0
    reads_after_stop = 0

    with path.open('rb') as raw:
        raw.seek(position)

        class Reader:
            def tell(self):
                return raw.tell()

            def fileno(self):
                return raw.fileno()

            def read(self, size):
                nonlocal reads_after_stop
                if stopped:
                    reads_after_stop += 1
                if fault in ('read-error', 'read-and-restore-error', 'read-late-stop', 'read-late-stop-restore-error'):
                    raise primary
                return raw.read(size)

            def seek(self, offset, whence=0):
                nonlocal restore_attempts, stopped
                if offset == position and whence == 0:
                    restore_attempts += 1
                    if fault in ('late-stop', 'unknown-late-stop', 'late-stop-restore-error', 'read-late-stop', 'read-late-stop-restore-error'):
                        stopped = True
                    if fault in ('restore-error', 'read-and-restore-error', 'stop-and-restore-error', 'late-stop-restore-error', 'read-late-stop-restore-error'):
                        raise cleanup
                return raw.seek(offset, whence)

        check = worker.check_adts_extent if kind == 'aac' else worker.check_asf_extent
        if fault == 'normal':
            check(Reader(), cancelled=lambda: stopped)
        elif fault in ('late-stop', 'unknown-late-stop', 'stop-and-restore-error', 'late-stop-restore-error', 'read-late-stop', 'read-late-stop-restore-error'):
            with pytest.raises(InterruptedError) as caught:
                check(Reader(), cancelled=lambda: stopped)
            if fault in ('stop-and-restore-error', 'late-stop-restore-error', 'read-late-stop-restore-error'):
                assert 'Media reader position restoration also failed: OSError' in caught.value.__notes__
            if fault in ('read-late-stop', 'read-late-stop-restore-error'):
                assert 'Media reader operation also failed: OSError' in caught.value.__notes__
        else:
            with pytest.raises(OSError) as caught:
                check(Reader(), cancelled=lambda: stopped)
            assert caught.value is (cleanup if fault == 'restore-error' else primary)
            if fault == 'read-and-restore-error':
                assert 'Media reader position restoration also failed: OSError' in primary.__notes__
        assert restore_attempts == 1
        assert reads_after_stop == 0
        if fault not in ('restore-error', 'read-and-restore-error', 'stop-and-restore-error', 'late-stop-restore-error', 'read-late-stop-restore-error'):
            assert raw.tell() == position
        # A new attempt with a normal stream can still read the original material.
        raw.seek(position)
        check(raw, cancelled=lambda: False)
        assert raw.tell() == position
    assert sha256(path.read_bytes()).digest() == before


def test_extent_restore_does_not_swallow_keyboard_interrupt(encoded, tmp_path):
    kind, data = encoded
    path = tmp_path / ('process-control Ω.' + ('aac' if kind == 'aac' else 'wma'))
    path.write_bytes(data)
    position = 7
    primary = OSError(errno.EIO, 'controlled primary read error')
    interrupt = KeyboardInterrupt('user interrupted reader restoration')
    restore_attempts = 0

    with path.open('rb') as raw:
        raw.seek(position)

        class Reader:
            def tell(self):
                return raw.tell()

            def fileno(self):
                return raw.fileno()

            def read(self, size):
                raise primary

            def seek(self, offset, whence=0):
                nonlocal restore_attempts
                if offset == position and whence == 0 and raw.tell() != position:
                    restore_attempts += 1
                    raise interrupt
                return raw.seek(offset, whence)

        check = worker.check_adts_extent if kind == 'aac' else worker.check_asf_extent
        with pytest.raises(KeyboardInterrupt) as caught:
            check(Reader(), cancelled=lambda: False)
        assert caught.value is interrupt
        assert restore_attempts == 1

        # The caller can explicitly reset the cursor and retry after Ctrl-C.
        raw.seek(position)
        check(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data
