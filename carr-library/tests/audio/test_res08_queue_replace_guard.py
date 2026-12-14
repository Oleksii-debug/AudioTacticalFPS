"""Exercise the durable queue replacement at the actual shared publisher boundary."""
from dataclasses import replace
from hashlib import sha256
from threading import Event
import wave

import pytest
from carr_library.audio import playlist as p, jobs

PROJECT = 'a' * 32


@pytest.fixture
def queue(tmp_path, monkeypatch):
    audio = tmp_path / 'Аудіо'
    assets = audio / 'assets'
    assets.mkdir(parents=True)
    source = assets / 'test.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 100, 'NONE', 'PCM'))
        stream.writeframes(b'\x11\x00' * 100)
    original = source.read_bytes()
    digest = sha256(original).hexdigest()
    asset = assets / (digest + '.wav')
    source.rename(asset)
    item = p.QueueItem(asset.name, 'Розділ', digest, len(original), 100, 8000, 1)
    store = object.__new__(p.PlaylistStore)
    store.project_id, store.audio = PROJECT, audio
    store.path = audio / p.NAME
    # The managed writer/root lease is outside this focused _write test.
    monkeypatch.setattr(store, '_bound', lambda: None)
    old = p.QueueState(PROJECT, (item,), 0, 10, 'driver_reported')
    empty = p.QueueReview(store, p.QueueState(PROJECT), None, ())
    saved = store._write(empty, old, lambda: False)
    next_state = replace(old, frame=20)
    return store, saved, next_state, asset, original


def assert_previous(store, saved):
    value, digest = p._read(store.path)
    assert digest == saved.digest
    assert p.parse_queue(value, PROJECT) == saved.state
    assert not list(store.audio.glob('.queue-*'))


@pytest.mark.parametrize('phase', ['entry', 'target_identity', 'final_target_identity'])
def test_stop_during_shared_replacement_admission(queue, monkeypatch, phase):
    store, saved, state, asset, original = queue
    stop = Event()
    real_replace = p.replace_json_file
    real_target = jobs._json_target_identity
    inside, count = False, 0

    def target_identity(path):
        nonlocal count
        result = real_target(path)
        if inside and path == store.path:
            count += 1
            if (phase == 'target_identity' and count == 1 or
                    phase == 'final_target_identity' and count == 2):
                stop.set()
        return result

    def publisher(source, destination, **kwargs):
        nonlocal inside
        inside = True
        if phase == 'entry':
            stop.set()
        return real_replace(source, destination, **kwargs)

    monkeypatch.setattr(jobs, '_json_target_identity', target_identity)
    monkeypatch.setattr(p, 'replace_json_file', publisher)
    with pytest.raises(jobs.RenderCancelled):
        store._write(saved, state, stop.is_set)
    assert stop.is_set()
    assert_previous(store, saved)
    assert asset.read_bytes() == original


@pytest.mark.parametrize('phase', ['entry', 'target_identity', 'final_target_identity'])
def test_changed_retained_asset_during_shared_replacement_admission(queue, monkeypatch, phase):
    store, saved, state, asset, original = queue
    real_replace = p.replace_json_file
    real_target = jobs._json_target_identity
    inside, count, changed = False, 0, False

    def rewrite():
        nonlocal changed
        if not changed:
            # Keep WAV geometry and size, but change the original PCM receipt.
            asset.write_bytes(original[:-2] + b'\x22\x00')
            changed = True

    def target_identity(path):
        nonlocal count
        result = real_target(path)
        if inside and path == store.path:
            count += 1
            if (phase == 'target_identity' and count == 1 or
                    phase == 'final_target_identity' and count == 2):
                rewrite()
        return result

    def publisher(source, destination, **kwargs):
        nonlocal inside
        inside = True
        if phase == 'entry':
            rewrite()
        return real_replace(source, destination, **kwargs)

    monkeypatch.setattr(jobs, '_json_target_identity', target_identity)
    monkeypatch.setattr(p, 'replace_json_file', publisher)
    with pytest.raises(ValueError, match='reviewed playlist recording changed'):
        store._write(saved, state, lambda: False)
    assert changed
    assert_previous(store, saved)
    assert asset.read_bytes() == original[:-2] + b'\x22\x00'


def test_stop_after_actual_replace_is_not_reclassified_as_precommit(queue, monkeypatch):
    store, saved, state, asset, original = queue
    stop = Event()
    real_replace = p.replace_json_file

    def publisher(source, destination, **kwargs):
        real_replace(source, destination, **kwargs)
        stop.set()

    monkeypatch.setattr(p, 'replace_json_file', publisher)
    committed = store._write(saved, state, stop.is_set)
    assert stop.is_set()
    assert committed.state == state
    assert_previous(store, committed)
    assert asset.read_bytes() == original


def test_normal_checkpoint_preserves_pcm_and_pins(queue):
    store, saved, state, asset, original = queue
    committed = store._write(saved, state, lambda: False)
    assert committed.state == state and committed.pins == saved.pins
    assert_previous(store, committed)
    assert asset.read_bytes() == original


def test_replacement_guard_uses_shared_json_stage_reader(queue, monkeypatch):
    store, saved, state, asset, original = queue
    real_replace = p.replace_json_file
    real_stamp = p._stamp
    inside = False
    checked = []

    def stamp(path):
        if inside and path.name.startswith('.queue-'):
            raise AssertionError('Strict payload reader conflicts with native DELETE handle.')
        return real_stamp(path)

    def publisher(source, destination, **kwargs):
        nonlocal inside
        inside = True
        try:
            assert callable(kwargs.get('guard'))
            checked.append(source)
            return real_replace(source, destination, **kwargs)
        finally:
            inside = False

    monkeypatch.setattr(p, '_stamp', stamp)
    monkeypatch.setattr(p, 'replace_json_file', publisher)
    committed = store._write(saved, state, lambda: False)
    assert checked and committed.state == state
    assert_previous(store, committed)


@pytest.mark.parametrize('phase', ['entry', 'final_target_identity'])
def test_replacement_guard_rejects_changed_stage_bytes(queue, monkeypatch, phase):
    store, saved, state, asset, original = queue
    real_replace = p.replace_json_file
    real_target = jobs._json_target_identity
    source_path = None
    count = 0

    def rewrite():
        data = source_path.read_bytes()
        assert b'"frame":20' in data
        source_path.write_bytes(data.replace(b'"frame":20', b'"frame":30'))

    def target_identity(path):
        nonlocal count
        result = real_target(path)
        if source_path is not None and path == store.path:
            count += 1
            if phase == 'final_target_identity' and count == 2:
                rewrite()
        return result

    def publisher(source, destination, **kwargs):
        nonlocal source_path
        source_path = source
        if phase == 'entry':
            rewrite()
        return real_replace(source, destination, **kwargs)

    monkeypatch.setattr(jobs, '_json_target_identity', target_identity)
    monkeypatch.setattr(p, 'replace_json_file', publisher)
    with pytest.raises(ValueError):
        store._write(saved, state, lambda: False)
    assert_previous(store, saved)
    assert asset.read_bytes() == original


@pytest.mark.parametrize('raw', [b'null', b'\n null \t\r\n'], ids=['null', 'whitespace-null'])
def test_present_null_queue_refused_on_reopen_and_snapshot(tmp_path, raw):
    from pathlib import Path
    from carr_library.application import LibraryApp
    from carr_library.audio.backup import backup_project, restore_project
    from carr_library.ui.audio_studio import StudioController

    app = LibraryApp(tmp_path / 'library')
    controller = StudioController(private_root=app.root)
    controller.new('Immutable narration', title='Retained playlist')
    controller.save_in_library()
    store = p.PlaylistStore(app.root, controller.project_id)
    assert p.inspect_queue(store.audio, store.project_id) is None
    initial = store.review()
    assert initial.digest is None and not initial.state.items
    source = tmp_path / 'Розділ.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 100, 'NONE', 'PCM'))
        stream.writeframes(b'\x11\x00' * 100)
    saved = store.checkpoint(store.append([source], review=initial), index=0,
                             frame=50, accuracy='driver_reported')
    saved = store.add_bookmark(saved, label='Закладка', index=0, frame=20)
    valid = store.path.read_bytes()
    assert sha256(valid).hexdigest() == saved.digest
    asset, = store.paths(saved)
    original = asset.read_bytes()
    store.path.write_bytes(raw)
    reopened = p.PlaylistStore(app.root, controller.project_id)
    with pytest.raises(ValueError, match='queue is invalid'):
        reopened.review()
    with pytest.raises(ValueError, match='queue is invalid'):
        p.inspect_queue(store.audio, store.project_id)
    rejected = tmp_path / 'invalid.zip'
    with pytest.raises(ValueError, match='queue is invalid'):
        backup_project(controller.project_path, rejected, project_dir=store.audio,
                       include_cache=False, include_audio=False)
    assert not rejected.exists()
    assert store.path.read_bytes() == raw and asset.read_bytes() == original

    # Restore the known-good state explicitly; ordinary reopening must recover
    # the original selection, measured cursor, bookmark and owned PCM bytes.
    store.path.write_bytes(valid)
    restored = p.PlaylistStore(app.root, controller.project_id)
    review = restored.review()
    assert review.state == saved.state and review.digest == saved.digest
    assert restored.paths(review)[0].read_bytes() == original
    snapshot = tmp_path / 'valid.zip'
    backup_project(controller.project_path, snapshot, project_dir=store.audio,
                   include_cache=False, include_audio=False)
    result = restore_project(snapshot, tmp_path / 'restored-project')
    state = p.inspect_queue(result['project_dir'], store.project_id)
    assert state == saved.state
    assert (Path(result['project_dir']) / 'assets' / state.items[0].asset).read_bytes() == original


@pytest.mark.parametrize('raw', [b'null', b'\n null \t\r\n'], ids=['null', 'whitespace-null'])
@pytest.mark.parametrize('operation', ['append', 'library-backup'])
def test_present_null_queue_refuses_implicit_append_and_full_library_backup(tmp_path, raw, operation):
    from carr_library.application import LibraryApp, open_existing_library
    from carr_library.library_backup import restore_backup
    from carr_library.ui.audio_studio import StudioController

    app = LibraryApp(tmp_path / 'library')
    controller = StudioController(private_root=app.root)
    controller.new('Immutable source — розділ', title='Existing project')
    project = controller.save_in_library()
    project_bytes = project.read_bytes()
    store = p.PlaylistStore(app.root, controller.project_id)
    source = tmp_path / 'Розділ.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 100, 'NONE', 'PCM'))
        stream.writeframes(b'\x11\x00' * 100)
    saved = store.checkpoint(store.append([source]), index=0, frame=50,
                             accuracy='driver_reported')
    saved = store.add_bookmark(saved, label='Закладка {literal}', index=0, frame=20)
    valid = store.path.read_bytes()
    asset, = store.paths(saved)
    pcm = asset.read_bytes()
    store.path.write_bytes(raw)
    invalid = tmp_path / 'invalid-library'
    reopened = p.PlaylistStore(app.root, controller.project_id)
    with pytest.raises(ValueError, match='queue is invalid'):
        if operation == 'append':
            # No retained review: the ordinary append must not mistake null for
            # an empty queue and publish new metadata over the damaged file.
            reopened.append([source])
        else:
            app.backup(invalid)
    assert not (invalid / 'manifest.json').exists()
    assert store.path.read_bytes() == raw and asset.read_bytes() == pcm
    assert project.read_bytes() == project_bytes
    with pytest.raises(ValueError, match='saved queue changed'):
        store.checkpoint(saved, index=0, frame=70, accuracy='driver_reported')
    assert store.path.read_bytes() == raw

    # Explicitly restore the known-good state, then exercise the complete
    # library backup/restore rather than only the standalone project ZIP.
    store.path.write_bytes(valid)
    with pytest.raises(jobs.RenderCancelled):
        reopened.review(cancelled=lambda: True)
    assert store.path.read_bytes() == valid and asset.read_bytes() == pcm
    assert reopened.review().state == saved.state
    backup = tmp_path / 'valid-library'
    digest = app.backup(backup)
    restored_root = restore_backup(backup, tmp_path / 'restored-library', digest)
    restored = open_existing_library(restored_root)
    restored_store = p.PlaylistStore(restored.root, controller.project_id)
    review = restored_store.review()
    assert review.state == saved.state and review.digest == saved.digest
    assert restored_store.path.read_bytes() == valid
    assert restored_store.paths(review)[0].read_bytes() == pcm
    assert project.read_bytes() == project_bytes and store.path.read_bytes() == valid


@pytest.fixture
def cleanup_project(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.ui.audio_studio import StudioController

    app = LibraryApp(tmp_path / 'library')
    controller = StudioController(private_root=app.root)
    controller.new('Immutable narration — розділ', title='Queue cleanup')
    controller.save_in_library()
    store = p.PlaylistStore(app.root, controller.project_id)
    paths = (tmp_path / 'Розділ.wav', tmp_path / 'Другий.wav')
    for index, path in enumerate(paths):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 8000, 100, 'NONE', 'PCM'))
            stream.writeframes(bytes((17 + index, 0)) * 100)
    return store, paths


@pytest.mark.parametrize('operation', ['create', 'replace', 'append'])
@pytest.mark.parametrize('failure', ['stop', 'io'])
def test_owned_queue_stage_cleanup_preserves_primary_and_explicit_retry(
        cleanup_project, monkeypatch, operation, failure):
    store, paths = cleanup_project
    originals = tuple(path.read_bytes() for path in paths)
    review = store.review()
    if operation != 'create':
        review = store.checkpoint(store.append([paths[0]], review=review), index=0,
                                  frame=10, accuracy='driver_reported')
        review = store.add_bookmark(review, label='Закладка', index=0, frame=5)
    before = store.path.read_bytes() if store.path.exists() else None
    retained = tuple(path.read_bytes() for path in store.paths(review))
    primary = (jobs.RenderCancelled('Synthetic primary Stop') if failure == 'stop'
               else OSError('Synthetic primary staging failure'))
    secondary = OSError('Synthetic owned-stage unlink failure')
    seal, cleanup = p._seal_stage, p._remove_owned_stage
    residual = []

    def fail_seal(*args, **kwargs):
        seal(*args, **kwargs)
        raise primary

    def fail_cleanup(*args):
        residual.append(args)
        raise secondary

    def invoke():
        if operation == 'append':
            return store.append([paths[1]], review=review)
        if operation == 'replace':
            return store.checkpoint(review, index=0, frame=20, accuracy='driver_reported')
        return store.checkpoint(review)

    with monkeypatch.context() as patch:
        patch.setattr(p, '_seal_stage', fail_seal)
        patch.setattr(p, '_remove_owned_stage', fail_cleanup)
        with pytest.raises(type(primary)) as caught:
            invoke()
        assert caught.value is primary
    assert len(residual) == 1 and residual[0][0].is_file()
    assert (store.path.read_bytes() if store.path.exists() else None) == before
    assert store.review().state == review.state
    assert tuple(path.read_bytes() for path in store.paths(review)) == retained
    assert tuple(path.read_bytes() for path in paths) == originals
    saved = invoke()
    reopened = p.PlaylistStore(store.managed.library, store.project_id)
    assert reopened.review().state == saved.state
    assert saved.digest == sha256(store.path.read_bytes()).hexdigest()
    if operation == 'append':
        assert len(saved.state.items) == 2 and saved.state.bookmarks == review.state.bookmarks
        assert tuple(path.read_bytes() for path in store.paths(saved)) == originals
    elif operation == 'replace':
        assert saved.state.frame == 20 and saved.state.bookmarks == review.state.bookmarks
        assert tuple(path.read_bytes() for path in store.paths(saved)) == retained
    else:
        assert not saved.state.items
    cleanup(*residual[0])
    assert not residual[0][0].exists()
    assert tuple(path.read_bytes() for path in paths) == originals


@pytest.mark.parametrize('operation', ['create', 'replace'])
@pytest.mark.parametrize('primary_fault', [False, True], ids=['cleanup-only', 'primary-and-cleanup'])
def test_queue_publication_receipt_preserves_exact_primary_cause(
        cleanup_project, monkeypatch, operation, primary_fault):
    store, paths = cleanup_project
    review = store.review()
    if operation == 'replace':
        review = store.append([paths[0]], review=review)
    originals = tuple(path.read_bytes() for path in paths)
    primary = OSError('Synthetic original publication or flush failure')
    secondary = OSError('Synthetic secondary cleanup failure')
    cleanup, publish = p._remove_owned_stage, p.publish_noreplace

    def fail_cleanup(*args):
        cleanup(*args)
        raise secondary

    def moved_then_failed(*args, **kwargs):
        publish(*args, **kwargs)
        raise primary

    def fail_sync(*args):
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(p, '_remove_owned_stage', fail_cleanup)
        if primary_fault:
            if operation == 'create':
                patch.setattr(p, 'publish_noreplace', moved_then_failed)
            else:
                patch.setattr(p, '_sync_directory', fail_sync)
        with pytest.raises(p.QueueChangeCommittedError) as caught:
            if operation == 'create':
                store.checkpoint(review)
            else:
                store.checkpoint(review, index=0, frame=20, accuracy='driver_reported')
    assert caught.value.__cause__ is (primary if primary_fault else secondary)
    assert caught.value.durability_confirmed is False
    receipt = caught.value.review
    reopened = p.PlaylistStore(store.managed.library, store.project_id)
    assert reopened.review().state == receipt.state
    assert receipt.digest == sha256(store.path.read_bytes()).hexdigest()
    assert receipt.state.frame == (20 if operation == 'replace' else None)
    assert tuple(path.read_bytes() for path in paths) == originals
    assert not list(store.audio.glob('.queue-*'))
