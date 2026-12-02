"""Preserve the primary read/control failure when descriptor cleanup also fails."""
import errno
import os

import pytest

from carr_library.research import bibliography_file as files


@pytest.mark.parametrize('failure_point', ['wrapper', 'native_metadata'])
@pytest.mark.parametrize('primary_type', [OSError, MemoryError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('cleanup_type', [OSError, KeyboardInterrupt])
def test_primary_failure_survives_cleanup(tmp_path, monkeypatch, failure_point,
                                         primary_type, cleanup_type):
    path = tmp_path / 'Джерело.ris'
    path.write_bytes(b'original')
    primary = primary_type('first failure')
    secondary = cleanup_type('second failure')
    opened = []
    closed = []
    actual_open, actual_close = os.open, os.close

    def track_open(*args, **kwargs):
        descriptor = actual_open(*args, **kwargs)
        opened.append(descriptor)
        return descriptor

    def fail(*args, **kwargs):
        raise primary

    def close_then_fail(descriptor):
        closed.append(descriptor)
        actual_close(descriptor)
        raise secondary

    try:
        with monkeypatch.context() as patch:
            patch.setattr(files.os, 'open', track_open)
            patch.setattr(files.os, 'close', close_then_fail)
            if failure_point == 'wrapper':
                patch.setattr(files.os, 'fdopen', fail)
            else:
                patch.setattr(files, 'stream_change_time', fail)
            with pytest.raises(BaseException) as caught:
                files.read_bibliography_file(path)
        assert caught.value is primary
        assert opened == closed and len(closed) == 1
        assert 'cleanup also failed' in ' '.join(getattr(primary, '__notes__', ()))
        with pytest.raises(OSError) as released:
            os.fstat(closed[0])
        assert released.value.errno == errno.EBADF
        assert path.read_bytes() == b'original'
        assert files.read_bibliography_file(path) == b'original'
    finally:
        for descriptor in opened:
            if descriptor not in closed:
                try:
                    actual_close(descriptor)
                except OSError as exc:
                    if exc.errno != errno.EBADF:
                        raise


@pytest.mark.parametrize('cleanup_type', [OSError, KeyboardInterrupt])
def test_cleanup_failure_after_success_is_not_reported_as_success(tmp_path, monkeypatch,
                                                         cleanup_type):
    path = tmp_path / 'style.csl'
    path.write_bytes(b'<style/>')
    error = cleanup_type('close failed')
    actual_close = os.close
    closed = []

    def close_then_fail(descriptor):
        closed.append(descriptor)
        actual_close(descriptor)
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'close', close_then_fail)
        with pytest.raises(cleanup_type) as caught:
            files.read_local_metadata_file(path, max_bytes=1024, label='CSL style',
                                           size_message='too large')
    assert caught.value is error
    assert len(closed) == 1
    assert path.read_bytes() == b'<style/>'
