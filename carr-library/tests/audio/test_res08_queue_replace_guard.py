"""Exercise the durable queue replacement at the actual shared publisher boundary."""
from dataclasses import replace
from hashlib import sha256
from threading import Event
import wave

import pytest
from carr_library.audio import playlist as p, jobs

PROJECT = 'a' * 32


@pytest.fixture
def review_project(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.ui.audio_studio import StudioController

    app = LibraryApp(tmp_path / 'library')
    controller = StudioController(private_root=app.root)
    controller.new('Immutable narration — читання', title='Queue review')
    project = controller.save_in_library()
    store = p.PlaylistStore(app.root, controller.project_id)
    source = tmp_path / 'Розділ.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 100, 'NONE', 'PCM'))
        stream.writeframes(b'\x11\x00' * 100)
    saved = store.checkpoint(store.append([source]), index=0, frame=30,
                             accuracy='driver_reported')
    saved = store.add_bookmark(saved, label='Закладка', index=0, frame=10)
    asset, = store.paths(saved)
    return store, saved, source, asset, project


@pytest.mark.parametrize('guard', ['writer', 'project-lock'])
@pytest.mark.parametrize('outcome', ['normal', 'stop', 'deadline', 'primary-error'])
def test_queue_review_settles_after_real_read_guard_release(
        review_project, monkeypatch, guard, outcome):
    from contextlib import contextmanager
    from carr_library.application import open_existing_library

    store, saved, source, asset, project = review_project
    before = tuple(path.read_bytes() for path in (store.path, source, asset, project))
    stop = Event()
    clock = [100.0]
    primary = OSError('Synthetic original read-guard settlement failure')
    owner = store.managed if guard == 'writer' else p
    name = 'writer' if guard == 'writer' else 'project_lock'
    original = getattr(owner, name)
    released = []

    @contextmanager
    def observed(*args, **kwargs):
        with original(*args, **kwargs):
            yield
        released.append(True)
        if outcome == 'stop':
            stop.set()
        elif outcome == 'deadline':
            clock[0] += p.MAX_SECONDS
        elif outcome == 'primary-error':
            stop.set()
            raise primary

    with monkeypatch.context() as patch:
        patch.setattr(owner, name, observed)
        patch.setattr(p, 'monotonic', lambda: clock[0])
        if outcome == 'normal':
            assert store.review(cancelled=stop.is_set) == saved
        else:
            error = {'stop': jobs.RenderCancelled, 'deadline': TimeoutError,
                     'primary-error': OSError}[outcome]
            with pytest.raises(error) as caught:
                store.review(cancelled=stop.is_set)
            if outcome == 'primary-error':
                assert caught.value is primary
    assert released == [True]
    assert tuple(path.read_bytes() for path in (store.path, source, asset, project)) == before
    app = open_existing_library(store.managed.library)
    reopened = p.PlaylistStore(app.root, store.project_id)
    current = reopened.review()
    assert current.state == saved.state and current.digest == saved.digest
    assert reopened.paths(current)[0].read_bytes() == before[2]


@pytest.mark.parametrize('outcome', ['invalid-stop', 'valid-stop', 'primary-error', 'invalid-no-stop'])
def test_queue_review_checks_stop_before_metadata_classification(
        review_project, monkeypatch, outcome):
    store, saved, source, asset, project = review_project
    known = store.path.read_bytes()
    if outcome.startswith('invalid'):
        store.path.write_bytes(b'null')
    before = tuple(path.read_bytes() for path in (store.path, source, asset, project))
    stop = Event()
    primary = OSError('Synthetic original metadata read failure')
    read = p._read
    classified = []
    parse = p.parse_queue

    def observed(path):
        result = read(path)
        if outcome != 'invalid-no-stop':
            stop.set()
        if outcome == 'primary-error':
            raise primary
        return result

    def classify(*args):
        classified.append(True)
        return parse(*args)

    with monkeypatch.context() as patch:
        patch.setattr(p, '_read', observed)
        patch.setattr(p, 'parse_queue', classify)
        error = (OSError if outcome == 'primary-error' else ValueError
                 if outcome == 'invalid-no-stop' else jobs.RenderCancelled)
        with pytest.raises(error) as caught:
            store.review(cancelled=stop.is_set)
        if outcome == 'primary-error':
            assert caught.value is primary
    assert classified == ([True] if outcome == 'invalid-no-stop' else [])
    assert tuple(path.read_bytes() for path in (store.path, source, asset, project)) == before
    if outcome.startswith('invalid'):
        store.path.write_bytes(known)
    assert store.review() == saved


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
