"""Stop after final readback must not admit a restored library."""
import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp
from carr_library.reader.narration import NarrationStore, new_project


@pytest.mark.parametrize('with_original', [False, True])
@pytest.mark.parametrize('with_sidecar', [False, True])
@pytest.mark.parametrize('stop', [False, True])
def test_stop_after_final_verification(tmp_path, monkeypatch, with_original,
                                       with_sidecar, stop):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Synthetic final-stop')
    if with_original:
        app.add_text(workspace, 'Original', 'Exact source. Незмінний матеріал.')
    if with_sidecar:
        project = new_project('Незмінне джерело.', title='Original')
        NarrationStore(app.root).save(project)
    archive, target = tmp_path / 'archive', tmp_path / 'target'
    digest = backup.create_backup(app, archive)
    manifest = (archive / backup.MANIFEST).read_bytes()
    real = backup._verify_published_payloads
    verified = []

    def final_readback(*args, **kwargs):
        result = real(*args, **kwargs)
        verified.append(True)
        return result

    monkeypatch.setattr(backup, '_verify_published_payloads', final_readback)
    cancelled = lambda: stop and bool(verified)
    if stop:
        with pytest.raises(InterruptedError, match='cancelled'):
            backup.restore_backup(archive, target, digest, cancelled=cancelled)
        assert (target / backup.INCOMPLETE).is_file()
        # The trusted archive remains usable for a fresh restoration.
        backup.verify_backup(archive, digest)
        retry = tmp_path / 'retry'
        assert backup.restore_backup(archive, retry, digest) == retry
        assert not (retry / backup.INCOMPLETE).exists()
    else:
        assert backup.restore_backup(archive, target, digest, cancelled=cancelled) == target
        assert not (target / backup.INCOMPLETE).exists()
    assert verified
    assert (archive / backup.MANIFEST).read_bytes() == manifest



class _FaultyScanner:
    """A real directory iterator with independent primary/cleanup faults."""

    def __init__(self, path, real_scan, failure, entered, closed):
        self.inner = real_scan(path)
        self.failure = failure
        self.entered, self.closed = entered, closed

    def __iter__(self):
        return self

    def __next__(self):
        import errno
        from types import SimpleNamespace
        if not self.entered:
            self.entered.append(True)
            if self.failure == 'read':
                raise OSError(errno.ENOSPC, 'synthetic directory read failure')
            if self.failure == 'foreign':
                return SimpleNamespace(name='foreign.txt')
        return next(self.inner)

    def close(self):
        import errno
        self.closed.append(True)
        self.inner.close()
        raise OSError(errno.EIO, 'synthetic scanner close failure')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _assert_scan_failure(error, failure, label):
    import errno
    if failure in ('read', 'close-only'):
        assert error.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
    if failure != 'close-only':
        assert any(label + ' close also failed' in note
                   for note in getattr(error, '__notes__', ()))


@pytest.mark.parametrize('scan_number,failure', [
    (1, 'read'), (1, 'foreign'), (1, 'stop'), (1, 'close-only'),
    (2, 'read'), (2, 'foreign'), (2, 'close-only'),
])
def test_original_inventory_preserves_primary_error(tmp_path, monkeypatch, scan_number, failure):
    """Cover both original namespace admission and callback-free settlement."""
    from hashlib import sha256
    from pathlib import Path

    root = tmp_path.resolve() / 'stage'
    originals = root / backup.ORIGINALS
    originals.mkdir(parents=True)
    raw = b'exact retained bytes'
    original = originals / (sha256(raw).hexdigest() + '.txt')
    original.write_bytes(raw)
    database = root / backup.DATABASE
    database.write_bytes(b'synthetic database payload')

    def entry(path):
        value = path.read_bytes()
        return dict(filename=path.name, size_bytes=len(value), sha256=sha256(value).hexdigest())

    database_entry, original_entry = entry(database), entry(original)
    real_scan = backup.os.scandir
    scans = 0
    entered, closed = [], []

    def scan(path):
        nonlocal scans
        if Path(path) == originals:
            scans += 1
            if scans == scan_number:
                return _FaultyScanner(path, real_scan, failure, entered, closed)
        return real_scan(path)

    error_type = {'read': OSError, 'foreign': backup.RestoreError,
                  'stop': InterruptedError, 'close-only': OSError}[failure]
    with monkeypatch.context() as patch:
        patch.setattr(backup.os, 'scandir', scan)
        with pytest.raises(error_type) as caught:
            backup._verify_published_payloads(
                root, database_entry, [original_entry], [], root,
                cancelled=lambda: failure == 'stop' and bool(entered))
    if failure == 'foreign':
        assert 'original inventory mismatch' in str(caught.value)
    if failure == 'stop':
        assert 'verification cancelled' in str(caught.value)
    _assert_scan_failure(caught.value, failure, 'Library original inventory')
    assert closed == [True]
    assert original.read_bytes() == raw
    assert entry(database) == database_entry


@pytest.mark.parametrize('failure', ['read', 'stop', 'close-only'])
def test_audio_storage_inventory_preserves_primary_error(tmp_path, monkeypatch, failure):
    """Disk accounting must not replace Stop or ENOSPC with an EIO close fault."""
    from pathlib import Path
    from carr_library.audio import jobs

    root = tmp_path.resolve() / 'project'
    root.mkdir()
    original = root / 'retained.bin'
    original.write_bytes(b'unchanged')
    entered, closed = [], []
    real_scan = jobs.os.scandir

    def scan(path):
        if Path(path) == root:
            return _FaultyScanner(path, real_scan, failure, entered, closed)
        return real_scan(path)

    error_type = jobs.RenderCancelled if failure == 'stop' else OSError
    with monkeypatch.context() as patch:
        patch.setattr(jobs.os, 'scandir', scan)
        with pytest.raises(error_type) as caught:
            jobs.storage_bytes(root, cancelled=lambda: failure == 'stop' and bool(entered))
    _assert_scan_failure(caught.value, failure, 'Audio storage inventory')
    assert closed == [True]
    assert original.read_bytes() == b'unchanged'
