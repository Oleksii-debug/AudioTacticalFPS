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


@pytest.mark.parametrize('relative', ['import-requests', 'import-requests/reviews', 'import-batches'])
@pytest.mark.parametrize('failure', ['read', 'stop', 'foreign', 'budget', 'close-only', 'normal'])
def test_live_pending_inventory_settles_scanner(tmp_path, monkeypatch, relative, failure):
    """Live discovery must preserve the first error and close exactly once."""
    import errno
    from pathlib import Path
    from carr_library import pending_backup as pending

    root = tmp_path.resolve()
    directory = root / relative
    directory.mkdir(parents=True)
    original = directory / ('unexpected.txt' if failure == 'foreign' else 'a' * 32 + '.json')
    original.write_bytes(b'unchanged journal')
    real_scan = pending.os.scandir
    entered, closed = [], []

    class Scanner:
        def __init__(self, path):
            self.inner = real_scan(path)

        def __iter__(self):
            return self

        def __next__(self):
            value = next(self.inner)
            entered.append(True)
            if failure == 'read':
                raise OSError(errno.ENOSPC, 'synthetic directory read failure')
            return value

        def close(self):
            closed.append(True)
            self.inner.close()
            if failure != 'normal':
                raise OSError(errno.EIO, 'synthetic scanner close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scan(path):
        return Scanner(path) if Path(path) == directory else real_scan(path)

    if failure == 'budget':
        monkeypatch.setattr(pending, 'MAX_SCAN_ENTRIES', int(relative.endswith('/reviews')))
    with monkeypatch.context() as patch:
        patch.setattr(pending.os, 'scandir', scan)
        cancelled = lambda: failure == 'stop' and bool(entered)
        if failure == 'normal':
            found = pending._inventory(root, cancelled=cancelled)
            assert set(found) == {original.relative_to(root).as_posix()}
            assert closed == [True, True]  # discovery and callback-free settlement
        else:
            expected = {'read': OSError, 'stop': InterruptedError, 'foreign': ValueError,
                        'budget': ValueError, 'close-only': OSError}[failure]
            with pytest.raises(expected) as caught:
                pending._inventory(root, cancelled=cancelled)
            error = caught.value
            if failure == 'read':
                assert error.errno == errno.ENOSPC
            elif failure == 'close-only':
                assert error.errno == errno.EIO
            elif failure == 'foreign':
                assert 'Unrecognized pending' in str(error)
            elif failure == 'budget':
                assert 'Too many pending import directory entries' in str(error)
            else:
                assert 'cancelled' in str(error)
            if failure != 'close-only':
                assert any('Pending live inventory close also failed' in note
                           for note in getattr(error, '__notes__', ()))
            assert closed == [True]
    assert original.read_bytes() == b'unchanged journal'


@pytest.mark.parametrize('failure', ['read', 'stop', 'budget', 'close-only', 'normal', 'empty', 'zero'])
def test_library_children_stream_and_settle(tmp_path, monkeypatch, failure):
    """Bound enumeration, retain sorted paths, and preserve primary failures."""
    import errno
    from pathlib import Path

    directory = tmp_path / 'sidecars'
    directory.mkdir()
    names = [] if failure == 'empty' else ['c.json', 'a.json', 'b.json']
    for name in names:
        (directory / name).write_bytes(b'unchanged')
    real_scan = backup.os.scandir
    entered, closed = [], []

    class Scanner:
        def __init__(self, path):
            self.inner = real_scan(path)

        def __iter__(self):
            return self

        def __next__(self):
            value = next(self.inner)
            entered.append(value.name)
            if failure == 'read':
                raise OSError(errno.ENOSPC, 'synthetic directory read failure')
            return value

        def close(self):
            closed.append(True)
            self.inner.close()
            if failure in ('read', 'stop', 'budget', 'close-only'):
                raise OSError(errno.EIO, 'synthetic scanner close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scan(path):
        return Scanner(path) if Path(path) == directory else real_scan(path)

    with monkeypatch.context() as patch:
        patch.setattr(backup.os, 'scandir', scan)
        limit = 0 if failure in ('empty', 'zero') else 1 if failure == 'budget' else 3
        cancelled = lambda: failure == 'stop' and bool(entered)
        if failure in ('normal', 'empty'):
            assert backup._children(directory, limit, cancelled=cancelled) == tuple(
                directory / n for n in sorted(names))
        else:
            expected = {'read': OSError, 'stop': InterruptedError, 'budget': backup.RestoreError,
                        'close-only': OSError, 'zero': backup.RestoreError}[failure]
            with pytest.raises(expected) as caught:
                backup._children(directory, limit, cancelled=cancelled)
            if failure == 'read':
                assert caught.value.errno == errno.ENOSPC
            elif failure == 'close-only':
                assert caught.value.errno == errno.EIO
            elif failure in ('budget', 'zero'):
                assert 'entry limit' in str(caught.value)
            if failure in ('read', 'stop', 'budget'):
                assert any('Library sidecar directory close also failed' in note
                           for note in getattr(caught.value, '__notes__', ()))
        assert closed == [True]
        expected_count = {'read': 1, 'stop': 1, 'budget': 2, 'close-only': 3,
                          'normal': 3, 'empty': 0, 'zero': 1}[failure]
        assert len(entered) == expected_count
    assert sorted(p.name for p in directory.iterdir()) == sorted(names)
    assert all((directory / name).read_bytes() == b'unchanged' for name in names)
