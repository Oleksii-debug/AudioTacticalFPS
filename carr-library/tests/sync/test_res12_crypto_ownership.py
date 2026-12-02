"""Protected envelope I/O ownership; real filesystem and PyCA operations."""
import errno
from hashlib import sha256
import os
from pathlib import Path
from threading import Event

import pytest

from carr_library.sync import crypto

PASSWORD = 'Synthetic RES-12 only Ω 2026'


def assert_closed(fd):
    try:
        os.fstat(fd)
    except OSError as exc:
        assert exc.errno == errno.EBADF
    else:
        os.close(fd)  # do not leak even on the intentionally failing baseline
        pytest.fail('A rejected native descriptor was left open')


@pytest.mark.parametrize('route', ['encrypt', 'decrypt'])
def test_input_fdopen_failure_closes_descriptor(tmp_path, monkeypatch, route):
    source = tmp_path / 'source'
    source.write_bytes(b'opaque input')
    dest = tmp_path / 'target'
    descriptors = []
    def fail(fd, mode):
        descriptors.append(fd)
        raise OSError(errno.ENOMEM, 'injected stream allocation failure')
    with monkeypatch.context() as patch:
        patch.setattr(crypto.os, 'fdopen', fail)
        with pytest.raises(OSError, match='allocation'):
            (crypto.encrypt_file if route == 'encrypt' else crypto.decrypt_file)(source, dest, PASSWORD)
    assert len(descriptors) == 1
    assert_closed(descriptors[0])
    assert not dest.exists() and source.read_bytes() == b'opaque input'


@pytest.mark.skipif(os.name != 'posix', reason='POSIX native directory handle admission')
@pytest.mark.parametrize('replacement', ['directory', 'regular', 'fifo'])
def test_replaced_source_rejects_and_closes_before_stream(tmp_path, monkeypatch, replacement):
    source = tmp_path / 'source'
    source.write_bytes(b'original')
    moved = tmp_path / 'moved'
    actual_open, actual_fdopen = os.open, os.fdopen
    descriptors, wraps = [], []
    def opened(path, flags, *args, **kwargs):
        if Path(path) == source and not descriptors:
            source.rename(moved)
            if replacement == 'directory':
                source.mkdir()
            elif replacement == 'regular':
                source.write_bytes(b'foreign!')
            else:
                os.mkfifo(source)
            fd = actual_open(path, flags, *args, **kwargs)
            descriptors.append(fd)
            return fd
        return actual_open(path, flags, *args, **kwargs)
    def wrapped(fd, mode):
        wraps.append(fd)
        return actual_fdopen(fd, mode)
    with monkeypatch.context() as patch:
        patch.setattr(crypto.os, 'open', opened)
        patch.setattr(crypto.os, 'fdopen', wrapped)
        with pytest.raises((crypto.CryptoError, IsADirectoryError)):
            with crypto._input(source, 64):
                pytest.fail('Substituted object was admitted')
    assert len(descriptors) == 1
    assert_closed(descriptors[0])
    assert not wraps, 'Rejected objects must not reach stream construction'
    assert moved.read_bytes() == b'original'


@pytest.fixture(scope='module')
def real_envelope(tmp_path_factory):
    folder = tmp_path_factory.mktemp('res12-crypto-fixture')
    original, sealed = folder / 'original', folder / 'sealed'
    data = ('Синтетичний запис. Test data.\n'.encode() * 40000)[:crypto.CHUNK_SIZE + 13]
    original.write_bytes(data)
    receipt = crypto.encrypt_file(original, sealed, PASSWORD)
    assert receipt.sha256 == sha256(sealed.read_bytes()).hexdigest()
    return data, sealed.read_bytes()


@pytest.mark.skipif(os.name != 'posix', reason='POSIX permits rename of an open stage')
@pytest.mark.parametrize('route', ['encrypt', 'decrypt'])
@pytest.mark.parametrize('stop', [False, True])
def test_observed_foreign_stage_is_preserved(tmp_path, real_envelope, route, stop):
    data, sealed = real_envelope
    source, dest = tmp_path / 'source', tmp_path / 'dest'
    source.write_bytes(data if route == 'encrypt' else sealed)
    moved = tmp_path / 'displaced-stage'
    foreign = b'FOREIGN user-owned bytes'
    event, replacement = Event(), []
    def progress(done, total):
        if done and not replacement:
            stage, = tmp_path.glob('.carr-crypto-*')
            stage.rename(moved)
            stage.write_bytes(foreign)
            replacement.append(stage)
            if stop:
                event.set()
    operation = crypto.encrypt_file if route == 'encrypt' else crypto.decrypt_file
    with pytest.raises(InterruptedError if stop else crypto.CryptoError):
        operation(source, dest, PASSWORD, cancelled=event.is_set, on_progress=progress)
    assert len(replacement) == 1
    assert replacement[0].read_bytes() == foreign
    assert not dest.exists() and moved.exists()
    assert source.read_bytes() == (data if route == 'encrypt' else sealed)


def test_output_fdopen_failure_removes_owned_stage(tmp_path, monkeypatch):
    descriptors = []
    def fail(fd, mode):
        descriptors.append(fd)
        raise OSError(errno.ENOMEM, 'injected output allocation failure')
    with monkeypatch.context() as patch:
        patch.setattr(crypto.os, 'fdopen', fail)
        with pytest.raises(OSError, match='allocation'):
            with crypto._Output(tmp_path / 'dest'):
                pytest.fail('Stage creation should fail')
    assert len(descriptors) == 1
    assert_closed(descriptors[0])
    assert not list(tmp_path.iterdir())


def test_close_enospc_still_cleans_own_stage(tmp_path):
    class FailingClose:
        def __init__(self, stream):
            self.stream = stream
        @property
        def closed(self):
            return self.stream.closed
        def close(self):
            self.stream.close()
            raise OSError(errno.ENOSPC, 'injected close failure')
    with pytest.raises(OSError, match='close failure'):
        with crypto._Output(tmp_path / 'dest') as output:
            output.write(b'private staging bytes')
            output.stream = FailingClose(output.stream)
    assert not list(tmp_path.iterdir())


def test_real_envelope_roundtrip_after_rejections(tmp_path, real_envelope):
    data, sealed = real_envelope
    source, dest = tmp_path / 'source', tmp_path / 'restored'
    source.write_bytes(sealed)
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_file(source, dest, PASSWORD + ' wrong')
    assert not dest.exists()
    result = crypto.decrypt_file(source, dest, PASSWORD)
    assert result.sha256 == sha256(data).hexdigest()
    assert dest.read_bytes() == data
    assert not list(tmp_path.glob('.carr-crypto-*'))


@pytest.mark.parametrize('route', ['encrypt', 'decrypt'])
def test_enospc_before_publication_preserves_input(tmp_path, monkeypatch, real_envelope, route):
    data, sealed = real_envelope
    source, dest = tmp_path / 'source', tmp_path / 'dest'
    original = data if route == 'encrypt' else sealed
    source.write_bytes(original)
    operation = crypto.encrypt_file if route == 'encrypt' else crypto.decrypt_file
    def fail(fd):
        raise OSError(errno.ENOSPC, 'injected fsync failure')
    with monkeypatch.context() as patch:
        patch.setattr(crypto.os, 'fsync', fail)
        with pytest.raises(OSError, match='fsync failure'):
            operation(source, dest, PASSWORD)
    assert source.read_bytes() == original and not dest.exists()
    assert not list(tmp_path.glob('.carr-crypto-*'))
    result = operation(source, dest, PASSWORD)
    assert result.sha256 == sha256(dest.read_bytes()).hexdigest()
