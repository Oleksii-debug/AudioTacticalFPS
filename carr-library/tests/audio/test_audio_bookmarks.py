"""Named audio coordinates retain exact queue/source authority and durable state."""
from dataclasses import replace
import json
import os

import pytest

from carr_library.audio import playlist as module
from carr_library.audio.backup import backup_project, restore_project
from carr_library.audio.playback_processing import PlaybackControls
from tests.audio.test_managed_playback_queue import project


def test_old_queue_and_named_coordinates_survive_restart_without_source_changes(project):
    app, controller, store, paths = project
    original = tuple(path.read_bytes() for path in paths)
    first = store.append(paths)
    assert 'bookmarks' not in first.state.payload()
    assert module.parse_queue(first.state.payload(), store.project_id).bookmarks == ()
    controls = PlaybackControls(1.25, 2, .5, -.25)
    cursor = store.checkpoint(first, index=1, frame=4000,
                              accuracy='completed_buffers', controls=controls)
    named = store.add_bookmark(cursor, label='Повернутися до прикладу', index=0, frame=2000)
    named = store.add_bookmark(named, label='End of second recording', index=1, frame=8000)
    assert (named.state.index, named.state.frame, named.state.accuracy, named.state.controls) == (
        cursor.state.index, cursor.state.frame, cursor.state.accuracy, controls)
    assert tuple(path.read_bytes() for path in paths) == original
    paths[0].unlink()
    paths[1].write_bytes(b'The external source changed after it was retained.')
    reopened = module.PlaylistStore(app.root, controller.project_id)
    review = reopened.review()
    assert review.state == named.state
    assert tuple(path.read_bytes() for path in reopened.paths(review)) == original
    assert [reopened.bookmark_position(review, bookmark) for bookmark in review.state.bookmarks] == [
        (0, 2000), (1, 8000)]


def test_append_and_cursor_checkpoint_preserve_bookmarks_clear_removes_them(project):
    _, _, store, paths = project
    first = store.add_bookmark(store.append([paths[0]]), label='Beginning', index=0, frame=0)
    bookmark = first.state.bookmarks[0]
    appended = store.append([paths[1]], review=first)
    checkpoint = store.checkpoint(appended, index=1, frame=6000, accuracy='driver_reported')
    assert checkpoint.state.bookmarks == (bookmark,)
    assert store.bookmark_position(checkpoint, bookmark) == (0, 0)
    retained = store.paths(checkpoint)
    cleared = store.checkpoint(checkpoint, clear=True)
    assert cleared.state.bookmarks == () and cleared.state.items == ()
    assert 'bookmarks' not in cleared.state.payload()
    assert all(path.exists() for path in retained)


def test_delete_preserves_cursor_settings_and_refuses_a_stale_bookmark_selection(project):
    _, _, store, paths = project
    first = store.checkpoint(store.append(paths), index=1, frame=4000,
                            accuracy='completed_buffers', controls=PlaybackControls(.75, -1, .6, .2))
    first = store.add_bookmark(first, label='First', index=0, frame=1000)
    second = store.add_bookmark(first, label='Second', index=1, frame=3000)
    bookmark = second.state.bookmarks[0]
    before = store.path.read_bytes()
    with pytest.raises(ValueError):
        store.delete_bookmark(first, first.state.bookmarks[0])
    with pytest.raises(ValueError):
        store.bookmark_position(second, replace(bookmark, frame=2000))
    with pytest.raises(ValueError):
        store.delete_bookmark(second, replace(bookmark, label='Replaced selection'))
    assert store.path.read_bytes() == before
    deleted = store.delete_bookmark(second, bookmark)
    assert deleted.state.bookmarks == (second.state.bookmarks[1],)
    assert (deleted.state.index, deleted.state.frame, deleted.state.accuracy, deleted.state.controls) == (
        second.state.index, second.state.frame, second.state.accuracy, second.state.controls)
    with pytest.raises(ValueError):
        store.bookmark_position(deleted, bookmark)


@pytest.mark.parametrize('changes', [
    {'index': True}, {'index': -1}, {'index': 2},
    {'frame': True}, {'frame': -1}, {'frame': 8001},
    {'label': ''}, {'label': 'hidden\nline'}, {'label': 'a' * 257},
])
def test_invalid_coordinates_or_labels_never_change_queue(project, changes):
    _, _, store, paths = project
    review = store.append(paths)
    before = store.path.read_bytes()
    request = dict(label='Valid name', index=0, frame=1000)
    request.update(changes)
    with pytest.raises(ValueError):
        store.add_bookmark(review, **request)
    assert store.path.read_bytes() == before


@pytest.mark.parametrize('change', ['asset', 'index', 'duplicate-id'])
def test_saved_bookmark_must_match_its_retained_recording(project, change):
    _, _, store, paths = project
    review = store.add_bookmark(store.append(paths), label='Bound source', index=0, frame=2000)
    value = review.state.payload()
    if change == 'asset':
        value['bookmarks'][0]['asset'] = value['items'][1]['asset']
    elif change == 'index':
        value['bookmarks'][0]['index'] = 1
    else:
        value['bookmarks'].append(dict(value['bookmarks'][0], label='Same identity'))
    with pytest.raises(ValueError):
        module.parse_queue(value, store.project_id)


def test_actual_same_size_pcm_change_refuses_all_bookmark_actions(project):
    _, _, store, paths = project
    review = store.add_bookmark(store.append(paths), label='Exact source', index=0, frame=2000)
    bookmark = review.state.bookmarks[0]
    selected = store.paths(review)[0]
    before_queue = store.path.read_bytes()
    before = selected.stat()
    with selected.open('r+b') as stream:
        stream.seek(-2, os.SEEK_END)
        stream.write(b'\x34\x12')
    os.utime(selected, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert selected.stat().st_size == before.st_size
    for action in (
        lambda: store.bookmark_position(review, bookmark),
        lambda: store.add_bookmark(review, label='Changed source', index=0, frame=1000),
        lambda: store.delete_bookmark(review, bookmark),
        store.review,
    ):
        with pytest.raises(ValueError):
            action()
    assert store.path.read_bytes() == before_queue


def test_cancelled_bookmark_write_retains_previous_state(project):
    _, _, store, paths = project
    review = store.add_bookmark(store.append(paths), label='Keep', index=0, frame=2000)
    before = store.path.read_bytes()
    for action in (
        lambda: store.add_bookmark(review, label='Cancelled', index=1, frame=3000, cancelled=lambda: True),
        lambda: store.delete_bookmark(review, review.state.bookmarks[0], cancelled=lambda: True),
    ):
        with pytest.raises(RuntimeError):
            action()
    assert store.path.read_bytes() == before
    assert not tuple(store.audio.glob('.queue-*'))


def test_late_durability_failure_exposes_exact_committed_bookmark_receipt(project, monkeypatch):
    _, _, store, paths = project
    review = store.checkpoint(store.append(paths), index=1, frame=4000, accuracy='completed_buffers')
    def fail_sync(path):
        raise OSError('Synthetic directory flush failure after bookmark publication')
    monkeypatch.setattr(module, '_sync_directory', fail_sync)
    with pytest.raises(module.QueueChangeCommittedError) as caught:
        store.add_bookmark(review, label='Published', index=0, frame=2000)
    committed = caught.value.review
    assert committed.state.bookmarks[0].label == 'Published'
    assert (committed.state.index, committed.state.frame) == (1, 4000)
    assert module.parse_queue(json.loads(store.path.read_text('utf-8')), store.project_id) == committed.state


def test_audio_project_snapshot_restores_named_bookmarks_and_exact_recordings(project, tmp_path):
    _, controller, store, paths = project
    review = store.add_bookmark(store.append(paths), label='Розділ для повернення', index=1, frame=2400)
    snapshot = tmp_path / 'bookmarked-project.zip'
    backup_project(controller.project_path, snapshot, project_dir=store.audio,
                   include_cache=False, include_audio=False)
    restored = restore_project(snapshot, tmp_path / 'restored-project')
    state = module.inspect_queue(restored['project_dir'], controller.project_id)
    assert state == review.state and state.bookmarks[0].frame == 2400


def test_complete_library_backup_preserves_named_audio_bookmark_authority(project, tmp_path):
    from carr_library.application import open_existing_library
    from carr_library.library_backup import create_backup, restore_backup, verify_backup

    app, controller, store, paths = project
    controls = PlaybackControls(.75, -1, .8, .2)
    saved = store.checkpoint(store.append(paths), index=1, frame=6000,
                             accuracy='completed_buffers', controls=controls)
    saved = store.add_bookmark(saved, label='Повернення до першого запису', index=0, frame=2345)
    saved = store.add_bookmark(saved, label='End of second recording', index=1, frame=8000)
    queue_bytes = store.path.read_bytes()
    source_bytes = tuple(path.read_bytes() for path in store.paths(saved))
    paths[0].unlink()
    paths[1].write_bytes(b'External source changed after retaining the exact recording.')

    backup = tmp_path / 'bookmarked-library-backup'
    digest = create_backup(app, backup)
    verify_backup(backup, digest)
    target = restore_backup(backup, tmp_path / 'restored-bookmarked-library', digest)
    restored = open_existing_library(target)
    other = module.PlaylistStore(restored.root, controller.project_id)
    recovered = other.review()
    assert recovered.state == saved.state
    assert other.path.read_bytes() == queue_bytes == store.path.read_bytes()
    assert tuple(path.read_bytes() for path in other.paths(recovered)) == source_bytes
    assert all(path.is_relative_to(restored.root) for path in other.paths(recovered))
    assert [other.bookmark_position(recovered, bookmark)
            for bookmark in recovered.state.bookmarks] == [(0, 2345), (1, 8000)]
    with pytest.raises(ValueError):
        other.delete_bookmark(saved, saved.state.bookmarks[0])
    assert other.path.read_bytes() == queue_bytes
    # A second detached snapshot remains valid, without a historical device grant.
    assert 'device' not in recovered.state.payload()
    assert 'sleep' not in recovered.state.payload()
    again = tmp_path / 'bookmarked-library-rebackup'
    verify_backup(again, create_backup(restored, again))
