from pathlib import Path
from dataclasses import replace
from uuid import uuid4
import pytest
from carr_library.audio import book_store as m
from carr_library.audio.book_audio import BookAudioService
from carr_library.application import LibraryApp, open_existing_library
from carr_library.audio.book_plan import capture_plan, SplitOptions
from carr_library.audio.models import Role

@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Books')
    first = app.add_text(workspace, 'Книжка ü', 'First. Second!\n\nОстанній абзац.', authors=('Автор',), language='uk')
    return app, workspace, first


def make_plan(library):
    app, workspace, first = library
    return capture_plan(app, workspace, first['edition'], options=SplitOptions(),
                        role=Role('Narrator', voice='fixture:uk', language='uk'), sample_rate=8000)


@pytest.mark.parametrize('kind', [OSError, InterruptedError, KeyboardInterrupt])
@pytest.mark.parametrize('cleanup_fails', [False, True])
def test_save_preserves_primary_error_and_retained_plan(library, monkeypatch, kind, cleanup_fails):
    app, workspace, _ = library
    service = BookAudioService(app, workspace)
    prior = make_plan(library)
    service.save(prior)
    old_path = service.store.path(prior.id, 'plans')
    old_bytes = old_path.read_bytes()
    plan = replace(prior, id=uuid4().hex)
    target = service.store.path(plan.id, 'plans')
    error = kind('Primary plan publication failure')
    real_unlink = Path.unlink
    staged, cleanup_calls = [], []

    def fail_publish(source, destination, **kwargs):
        assert Path(destination) == target
        staged.append(Path(source))
        assert source.read_bytes()
        raise error

    def unlink(path, *args, **kwargs):
        if staged and path == staged[0]:
            cleanup_calls.append(path)
            if cleanup_fails:
                raise OSError(13, 'Stage cleanup failed')
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(m, 'publish_noreplace', fail_publish)
        faults.setattr(Path, 'unlink', unlink)
        with pytest.raises(kind) as caught:
            service.save(plan)
        assert caught.value is error
    assert len(staged) == 1 and cleanup_calls == staged
    assert staged[0].exists() is cleanup_fails
    if cleanup_fails:
        assert any('cleanup' in note.lower() for note in getattr(error, '__notes__', []))
    assert not target.exists()
    assert service.load(prior.id).fingerprint == prior.fingerprint
    assert old_path.read_bytes() == old_bytes
    fresh = BookAudioService(open_existing_library(app.root), workspace)
    assert fresh.save(plan).fingerprint == plan.fingerprint
    assert fresh.load(plan.id).fingerprint == plan.fingerprint
    assert old_path.read_bytes() == old_bytes
    assert fresh.save(plan).fingerprint == plan.fingerprint
    assert staged[0].exists() is cleanup_fails


@pytest.mark.parametrize('after_move', [False, True])
def test_save_does_not_remove_unowned_stage_name(library, monkeypatch, after_move):
    app, workspace, _ = library
    service = BookAudioService(app, workspace)
    prior = make_plan(library)
    service.save(prior)
    old_path = service.store.path(prior.id, 'plans')
    old_bytes = old_path.read_bytes()
    plan = replace(prior, id=uuid4().hex)
    target = service.store.path(plan.id, 'plans')
    original_publish = m.publish_noreplace
    stage_paths = []
    retained = b'Unrelated retained temporary bytes'
    error = OSError('Original publication failure')

    def publish(source, destination, **kwargs):
        stage_paths.append(source)
        if after_move:
            original_publish(source, destination, **kwargs)
        else:
            # Keep the actual original inode alive so the replacement cannot
            # accidentally receive the same inode from the filesystem.
            source.rename(source.with_name('separate-owned-stage'))
        source.write_bytes(retained)
        if not after_move:
            raise error

    with monkeypatch.context() as faults:
        faults.setattr(m, 'publish_noreplace', publish)
        if after_move:
            assert service.save(plan).fingerprint == plan.fingerprint
        else:
            with pytest.raises(OSError) as caught:
                service.save(plan)
            assert caught.value is error
    stage, = stage_paths
    assert stage.read_bytes() == retained
    assert target.exists() is after_move
    assert old_path.read_bytes() == old_bytes
    if not after_move:
        # The test created this unrelated named file to keep the original inode;
        # remove it explicitly, never grant the application cleanup authority.
        stage.with_name('separate-owned-stage').unlink()
    fresh = BookAudioService(open_existing_library(app.root), workspace)
    assert fresh.save(plan).fingerprint == plan.fingerprint
    assert fresh.load(plan.id).fingerprint == plan.fingerprint
    assert stage.read_bytes() == retained
    assert old_path.read_bytes() == old_bytes
