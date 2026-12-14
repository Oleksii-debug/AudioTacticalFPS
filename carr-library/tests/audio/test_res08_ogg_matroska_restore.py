"""Retain the primary Ogg/Matroska extent result through reader settlement."""
from hashlib import sha256
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker


@pytest.fixture(scope='module', params=['ogg', 'mkv'])
def media(request, tmp_path_factory):
    kind = request.param
    path = tmp_path_factory.mktemp('restore') / ('Джерело Ω.' + kind)
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'Local FFmpeg is required for this qualification'
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-f', 'lavfi',
        '-i', 'sine=frequency=444:sample_rate=48000:duration=1.3', '-ac', '1',
        '-c:a', 'libopus' if kind == 'ogg' else 'pcm_s16le', str(path)],
        check=True, timeout=30)
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-xerror',
        '-i', str(path), '-f', 'null', '-'], check=True, timeout=30)
    return kind, path.read_bytes()


@pytest.mark.parametrize('fault', ['normal', 'late-stop', 'read-error',
    'read-and-restore-error', 'stop-and-restore-error', 'restore-error',
    'control-and-restore-error'])
def test_extent_reader_settlement(media, fault, tmp_path):
    kind, data = media
    path = tmp_path / ('Збережений Ω.' + kind)
    path.write_bytes(data)
    digest = sha256(data).digest()
    position = 7
    stopped = fault == 'stop-and-restore-error'
    primary = (KeyboardInterrupt('controlled interruption')
               if fault == 'control-and-restore-error'
               else OSError('controlled primary read error'))
    cleanup = OSError('controlled reader restoration error')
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
                if fault in ('read-error', 'read-and-restore-error',
                             'control-and-restore-error'):
                    raise primary
                return raw.read(size)

            def seek(self, offset, whence=0):
                nonlocal stopped, restore_attempts
                if offset == position and whence == 0:
                    restore_attempts += 1
                    if fault == 'late-stop':
                        stopped = True
                    if fault in ('restore-error', 'read-and-restore-error',
                                 'stop-and-restore-error', 'control-and-restore-error'):
                        raise cleanup
                return raw.seek(offset, whence)

        validate = worker.check_ogg_extent if kind == 'ogg' else worker.check_matroska_extent
        if fault == 'normal':
            validate(Reader(), cancelled=lambda: stopped)
        elif fault in ('late-stop', 'stop-and-restore-error'):
            with pytest.raises(InterruptedError) as caught:
                validate(Reader(), cancelled=lambda: stopped)
            if fault == 'stop-and-restore-error':
                assert 'Media reader position restoration also failed: OSError' in caught.value.__notes__
        else:
            with pytest.raises(type(primary) if fault != 'restore-error' else OSError) as caught:
                validate(Reader(), cancelled=lambda: stopped)
            assert caught.value is (cleanup if fault == 'restore-error' else primary)
            if fault in ('read-and-restore-error', 'control-and-restore-error'):
                assert 'Media reader position restoration also failed: OSError' in primary.__notes__
        assert restore_attempts == 1
        assert reads_after_stop == 0
        if fault in ('normal', 'late-stop', 'read-error'):
            assert raw.tell() == position
        raw.seek(position)
        validate(raw, cancelled=lambda: False)
        assert raw.tell() == position
    assert sha256(path.read_bytes()).digest() == digest
