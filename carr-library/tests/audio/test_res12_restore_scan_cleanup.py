"""Fault injection at both exact Audio Studio restore inventory boundaries."""
import errno
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio import backup
from carr_library.audio.jobs import RenderCancelled


@pytest.mark.parametrize('scan_number,label', [
    (1, 'Audio restore inventory'),
    (2, 'Audio restore settlement'),
])
@pytest.mark.parametrize('failure', ['read', 'foreign', 'close-only'])
def test_restore_scan_preserves_primary_error(tmp_path, monkeypatch, scan_number, label, failure):
    root = tmp_path / 'stage'
    (root / 'project' / 'audio').mkdir(parents=True)
    real_scan = backup.os.scandir
    calls = []
    root_scans = 0

    class FaultyScan:
        def __init__(self, path):
            self.inner = real_scan(path)
            self.injected = False

        def __iter__(self):
            return self

        def __next__(self):
            if not self.injected:
                self.injected = True
                if failure == 'read':
                    raise OSError(errno.ENOSPC, 'synthetic iteration failure')
                if failure == 'foreign':
                    return SimpleNamespace(name='foreign', path=str(root / 'foreign'))
            return next(self.inner)

        def close(self):
            calls.append('close')
            self.inner.close()
            raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scan(path):
        nonlocal root_scans
        if Path(path) == root:
            root_scans += 1
            if root_scans == scan_number:
                return FaultyScan(path)
        return real_scan(path)

    monkeypatch.setattr(backup.os, 'scandir', scan)
    if failure == 'foreign':
        with pytest.raises(ValueError, match='undeclared staging entry|tree changed') as caught:
            backup._verify_restore_tree(root, {}, cancelled=lambda: False)
    else:
        with pytest.raises(OSError) as caught:
            backup._verify_restore_tree(root, {}, cancelled=lambda: False)
        assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
    assert calls == ['close']
    if failure != 'close-only':
        assert any(label + ' close also failed' in note for note in caught.value.__notes__)
    assert (root / 'project' / 'audio').is_dir()
    assert not (root / 'foreign').exists()


def test_restore_scan_keeps_stop_even_when_close_fails(tmp_path, monkeypatch):
    root = tmp_path / 'stage'
    (root / 'project' / 'audio').mkdir(parents=True)
    real_scan = backup.os.scandir
    entered = False
    closed = []

    class Scan:
        def __init__(self):
            self.inner = real_scan(root)

        def __iter__(self):
            return self

        def __next__(self):
            nonlocal entered
            entry = next(self.inner)
            entered = True
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(backup.os, 'scandir',
                        lambda path: Scan() if Path(path) == root else real_scan(path))
    with pytest.raises(RenderCancelled) as caught:
        backup._verify_restore_tree(root, {}, cancelled=lambda: entered)
    assert closed == [True]
    assert any('Audio restore inventory close also failed' in note for note in caught.value.__notes__)
    assert (root / 'project' / 'audio').is_dir()


@pytest.mark.parametrize('failure', ['read', 'cancel', 'limit', 'foreign', 'close-only', 'normal', 'empty'])
def test_audio_input_scan_keeps_primary_and_bounds_entries(tmp_path, monkeypatch, failure):
    root = tmp_path / 'assets'
    root.mkdir()
    if failure != 'empty':
        for name in ('Голос.WAV', 'second.wav', 'foreign.txt'):
            (root / name).write_bytes(b'unchanged')
    real_scan = backup.os.scandir
    seen, closed = [], []

    class Scan:
        def __init__(self):
            self.inner = real_scan(root)

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'read' and not seen:
                seen.append('read')
                raise OSError(errno.ENOSPC, 'synthetic iteration failure')
            entry = next(self.inner)
            seen.append(entry.name)
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            if failure not in ('normal', 'empty'):
                raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    before = {p.name: p.read_bytes() for p in root.iterdir()}
    monkeypatch.setattr(backup.os, 'scandir', lambda path: Scan() if Path(path) == root else real_scan(path))
    def run():
        return backup._scan_asset_names(root, set(), strict=failure == 'foreign',
                                       file_budget=1 if failure == 'limit' else 10,
                                       cancelled=lambda: failure == 'cancel' and bool(seen))
    if failure in ('normal', 'empty'):
        assert run() == ({'Голос.WAV', 'second.wav'} if failure == 'normal' else set())
    else:
        expected = RenderCancelled if failure == 'cancel' else ValueError if failure in ('limit', 'foreign') else OSError
        with pytest.raises(expected) as caught:
            run()
        if failure in ('read', 'close-only'):
            assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
        if failure != 'close-only':
            assert any('Audio input inventory close also failed' in note for note in caught.value.__notes__)
    assert closed == [True]
    if failure in ('read', 'cancel', 'limit'):
        assert len(seen) == (2 if failure == 'limit' else 1)
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in root.iterdir()} == before


def test_audio_input_pre_cancel_does_not_open_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(backup.os, 'scandir', lambda _: pytest.fail('opened after Stop'))
    with pytest.raises(RenderCancelled):
        backup._scan_asset_names(tmp_path, set(), strict=False, file_budget=1, cancelled=lambda: True)


def test_audio_input_required_non_wav_and_combined_budget(tmp_path):
    (tmp_path / 'retained.pcm').write_bytes(b'retained')
    (tmp_path / 'new.wav').write_bytes(b'new')
    assert backup._scan_asset_names(tmp_path, {'retained.pcm'}, strict=True, file_budget=2,
                                   cancelled=lambda: False) == {'retained.pcm', 'new.wav'}
    with pytest.raises(ValueError, match='budget'):
        backup._scan_asset_names(tmp_path, {'missing.wav', 'missing2.wav'}, strict=False, file_budget=2,
                                 cancelled=lambda: False)


@pytest.mark.parametrize('location', ['root', 'cache', 'render'])
@pytest.mark.parametrize('failure', ['read', 'cancel', 'limit', 'close-only', 'normal'])
def test_project_inventory_streams_and_preserves_primary(tmp_path, monkeypatch, location, failure):
    root = tmp_path / 'audio'
    root.mkdir()
    project = tmp_path / 'project.json'
    project.write_bytes(b'project')
    if location == 'root':
        target = root
        names = ['render-journal.json', 'playback-queue.json', 'legacy-playback-queue.json']
    elif location == 'cache':
        target = root / 'cache'
        names = [str(i) * 64 + '.wav' for i in range(3)]
    else:
        target = root / 'renders' / ('a' * 64)
        names = ['one.wav', 'two.mp3', 'three.json']
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        (target / name).write_bytes(b'unchanged')
    monkeypatch.setattr(backup, 'input_assets', lambda *args, **kwargs: {})
    real_scan = backup.os.scandir
    seen, closed = [], []

    class Scan:
        def __init__(self):
            self.inner = real_scan(target)

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'read' and not seen:
                seen.append('read')
                raise OSError(errno.ENOSPC, 'synthetic read failure')
            entry = next(self.inner)
            seen.append(entry.name)
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            if failure != 'normal':
                raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(backup.os, 'scandir', lambda path: Scan() if Path(path) == target else real_scan(path))

    def run():
        return backup._inventory(project, root, include_cache=True, include_audio=True,
                                 file_budget=1 if failure == 'limit' else 10,
                                 cancelled=lambda: failure == 'cancel' and bool(seen))

    if failure == 'normal':
        expected = {'studio/project.json': project}
        expected.update({'audio/' + (target / name).relative_to(root).as_posix(): target / name for name in names})
        assert run() == expected
    else:
        expected = RenderCancelled if failure == 'cancel' else ValueError if failure == 'limit' else OSError
        with pytest.raises(expected) as caught:
            run()
        if failure in ('read', 'close-only'):
            assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
        if failure != 'close-only':
            assert any('Audio project inventory close also failed' in note for note in caught.value.__notes__)
    assert closed == [True]
    if failure in ('read', 'cancel', 'limit'):
        assert len(seen) == 1
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in target.iterdir()} == {name: b'unchanged' for name in names}
    assert project.read_bytes() == b'project'


@pytest.mark.parametrize('include_cache,include_audio', [(False, False), (True, False), (False, True), (True, True)])
def test_project_inventory_keeps_exact_allowed_tree(tmp_path, monkeypatch, include_cache, include_audio):
    root = tmp_path / 'audio'
    project = tmp_path / 'project.json'
    project.write_bytes(b'project')
    cache = 'cache/' + 'a' * 64 + '.wav'
    render = 'renders/' + 'b' * 64 + '/master.mp3'
    for name in ('render-journal.json', cache, render, 'assets/ignored.wav',
                 'cache/quarantine/' + 'a' * 64 + '.wav', 'renders/not-a-hash/master.wav',
                 'renders/' + 'b' * 64 + '/nested/master.wav', 'foreign.txt'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'unchanged')
    monkeypatch.setattr(backup, 'input_assets', lambda *args, **kwargs: {})
    expected = {'studio/project.json', 'audio/render-journal.json'}
    if include_cache:
        expected.add('audio/' + cache)
    if include_audio:
        expected.add('audio/' + render)
    assert set(backup._inventory(project, root, include_cache=include_cache, include_audio=include_audio)) == expected


@pytest.mark.parametrize('location,failure', [
    (location, failure)
    for location in ('assistant', 'asr', 'leases')
    for failure in ('read', 'cancel', 'limit', 'close-only', 'normal')
] + [('leases', 'foreign')])
def test_operation_inventory_preserves_primary_error(tmp_path, monkeypatch, location, failure):
    from carr_library.operations import broker, facade
    from carr_library.operations.models import ResourceCancelled, ResourceStateError

    if location == 'leases':
        owner = broker.ResourceBroker(tmp_path / 'coordinator')
        target = owner.leases_root
        # The V2 retained slot leaves have a separate allowance; the legacy
        # record bound is exercised by two distinct V1 UUID4 lock leaves.
        names = (['00000000000040008000000000000001.lock',
                  '00000000000040008000000000000002.lock'] if failure == 'limit'
                 else ['slot-000.lock', 'slot-001.lock'] if failure == 'cancel'
                 else ['foreign.txt'] if failure == 'foreign' else [])
        if failure == 'limit':
            monkeypatch.setattr(broker, '_MAX_RECORDS', 1)
        label = 'Resource lease inventory'
        stop_error = ResourceCancelled
    else:
        owner = facade.OperationFacade(SimpleNamespace(root=tmp_path))
        target = tmp_path / ('state/assistant' if location == 'assistant' else 'transcription-jobs')
        target.mkdir(parents=True)
        names = ['Голос.tmp', 'foreign.txt']
        if failure == 'limit':
            monkeypatch.setattr(facade, '_MAX_DISCOVERY', 1)
        label = 'Operation dashboard inventory'
        stop_error = InterruptedError

    for name in names:
        (target / name).write_bytes(b'' if location == 'leases' else b'unchanged')
    before = {p.name: p.read_bytes() for p in target.iterdir()}
    real_scan = broker.os.scandir
    seen, closed = [], []

    class Scan:
        def __init__(self):
            self.inner = real_scan(target)

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'read' and not seen:
                seen.append('read')
                raise OSError(errno.ENOSPC, 'synthetic iteration failure')
            entry = next(self.inner)
            seen.append(entry.name)
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            if failure != 'normal':
                raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(broker.os, 'scandir',
                        lambda path: Scan() if Path(path) == target else real_scan(path))

    def run():
        cancelled = lambda: failure == 'cancel' and bool(seen)
        if location == 'leases':
            return owner.snapshot(cancelled=cancelled)['leases']
        return owner.list(limit=1, cancelled=cancelled)

    if failure == 'normal':
        assert not run()
    else:
        expected = (stop_error if failure == 'cancel' else
                    ResourceStateError if failure in ('limit', 'foreign') else OSError)
        with pytest.raises(expected) as caught:
            run()
        if failure in ('read', 'close-only'):
            assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
        if failure != 'close-only':
            assert any(label + ' close also failed' in note for note in caught.value.__notes__)
    assert closed == [True]
    if failure in ('read', 'cancel', 'limit', 'foreign'):
        assert len(seen) == (2 if failure == 'limit' else 1)
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in target.iterdir()} == before


@pytest.mark.parametrize('location', ['dashboard', 'leases'])
def test_operation_inventory_pre_cancel_does_not_open_directory(tmp_path, monkeypatch, location):
    from carr_library.operations import broker, facade
    from carr_library.operations.models import ResourceCancelled

    if location == 'leases':
        owner = broker.ResourceBroker(tmp_path / 'coordinator')
        target = owner.leases_root
        run = lambda: owner.snapshot(cancelled=lambda: True)
        expected = ResourceCancelled
    else:
        owner = facade.OperationFacade(SimpleNamespace(root=tmp_path))
        target = tmp_path / 'state' / 'assistant'
        target.mkdir(parents=True)
        run = lambda: owner.list(cancelled=lambda: True)
        expected = InterruptedError
    real_scan = broker.os.scandir
    monkeypatch.setattr(broker.os, 'scandir',
                        lambda path: pytest.fail('opened after Stop') if Path(path) == target
                        else real_scan(path))
    with pytest.raises(expected):
        run()


@pytest.mark.parametrize('failure', ['read', 'cancel', 'foreign', 'missing', 'duplicate',
                                     'close-only', 'normal', 'empty', 'pre-cancel'])
def test_exact_backup_namespace_is_bounded_and_preserves_primary(tmp_path, monkeypatch, failure):
    from carr_library import library_backup as library

    root = tmp_path / 'backup'
    root.mkdir()
    expected = set() if failure == 'empty' else {'Голос.txt', 'second.txt'}
    for name in sorted(expected):
        (root / name).write_bytes(b'unchanged')
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    real_scan = library.os.scandir
    seen, closed = [], []

    class Scan:
        def __init__(self):
            self.inner = real_scan(root)

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'read' and not seen:
                seen.append('read')
                raise OSError(errno.ENOSPC, 'synthetic iteration failure')
            if failure == 'foreign' and not seen:
                seen.append('foreign')
                return SimpleNamespace(name='foreign')
            if failure == 'missing':
                raise StopIteration
            if failure == 'duplicate' and len(seen) == 1:
                seen.append(seen[0])
                return SimpleNamespace(name=seen[0])
            entry = next(self.inner)
            seen.append(entry.name)
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            if failure not in ('normal', 'empty'):
                raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scan(path):
        if Path(path) != root:
            return real_scan(path)
        if failure == 'pre-cancel':
            pytest.fail('opened after Stop')
        return Scan()

    monkeypatch.setattr(library.os, 'scandir', scan)
    def run():
        return library._require_directory_names(root, expected, 'namespace mismatch',
            cancelled=lambda: failure == 'pre-cancel' or (failure == 'cancel' and bool(seen)))

    if failure in ('normal', 'empty'):
        assert run() is None
    else:
        error = (InterruptedError if failure in ('cancel', 'pre-cancel') else
                 library.RestoreError if failure in ('foreign', 'missing', 'duplicate') else OSError)
        with pytest.raises(error) as caught:
            run()
        if failure in ('read', 'close-only'):
            assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
        if failure in ('foreign', 'missing', 'duplicate'):
            assert str(caught.value) == 'namespace mismatch'
        if failure not in ('close-only', 'pre-cancel'):
            assert any('Library exact namespace close also failed' in note
                       for note in caught.value.__notes__)
    assert closed == ([] if failure == 'pre-cancel' else [True])
    if failure in ('read', 'cancel', 'foreign', 'duplicate'):
        assert len(seen) == (2 if failure == 'duplicate' else 1)
    assert expected == (set() if failure == 'empty' else {'Голос.txt', 'second.txt'})
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in root.iterdir()} == before


@pytest.mark.parametrize('version', [1, 6])
@pytest.mark.parametrize('failure', ['cancel', 'foreign', 'normal'])
def test_manifest_root_scan_checks_stop_before_admitting_payload(tmp_path, monkeypatch, version, failure):
    import json
    from hashlib import sha256
    from carr_library import library_backup as library

    root = tmp_path / 'backup'
    root.mkdir()
    (root / library.DATABASE).write_bytes(b'placeholder')
    (root / library.ORIGINALS).mkdir()
    manifest = dict(version=version, kind='carr-library', schema_version=5, assets=[],
                    database=dict(filename=library.DATABASE, size_bytes=11,
                                  sha256=sha256(b'placeholder').hexdigest()))
    if version == 6:
        manifest.update(capacity_profile=library.LARGE_SOURCE_PROFILE,
                        schema_fingerprint=library.expected_schema_fingerprint(5),
                        sidecars=[], pending=None)
        (root / library.SIDECARS).mkdir()
    raw = json.dumps(manifest).encode('utf-8')
    (root / library.MANIFEST).write_bytes(raw)
    digest = sha256(raw).hexdigest()
    if failure == 'normal':
        assert library._read_manifest(root, digest) == manifest
        return

    real_scan = library.os.scandir
    seen, closed = [], []

    class Scan:
        def __init__(self):
            self.inner = real_scan(root)

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'foreign' and not seen:
                seen.append('foreign')
                return SimpleNamespace(name='foreign', path=str(root / 'foreign'))
            item = next(self.inner)
            seen.append(item.name)
            return item

        def close(self):
            closed.append(True)
            self.inner.close()
            raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(library.os, 'scandir',
                        lambda path: Scan() if Path(path) == root else real_scan(path))
    error = InterruptedError if failure == 'cancel' else library.RestoreError
    with pytest.raises(error) as caught:
        library._read_manifest(root, digest,
            cancelled=lambda: failure == 'cancel' and bool(seen))
    assert seen and len(seen) == 1
    assert closed == [True]
    assert any('Library exact namespace close also failed' in note
               for note in caught.value.__notes__)
    assert (root / library.MANIFEST).read_bytes() == raw
