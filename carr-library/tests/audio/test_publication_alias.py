"""An existing name never becomes owned through native same-file rename success."""
import errno
import os
from types import SimpleNamespace

import pytest

from carr_library import file_publication
from carr_library.audio import jobs, music


def native_rename(monkeypatch, operation):
    # Select only jobs' native branch. Real paths, fsync, file identities and
    # publication/rollback code still run on the host filesystem.
    proxy = SimpleNamespace(**(vars(os) | {'name': 'nt', 'rename': operation}))
    monkeypatch.setattr(jobs, 'os', proxy)
    monkeypatch.setattr(file_publication, 'os', proxy)
    if os.name != 'nt':
        monkeypatch.setattr(jobs, '_open_payload_file', jobs._open_posix_regular)


@pytest.mark.parametrize('remove_stage', [False, True], ids=['native-noop', 'native-removes-stage'])
@pytest.mark.parametrize('separate_parent', [False, True], ids=['same-directory', 'other-directory'])
def test_preexisting_alias_never_reaches_native_same_file_success(
        tmp_path, monkeypatch, remove_stage, separate_parent):
    parent = tmp_path / 'stage'
    parent.mkdir()
    source = parent / 'payload'
    target = (tmp_path if separate_parent else parent) / 'existing'
    source.write_bytes(b'Already has a separately owned output name.')
    os.link(source, target)
    before = source.stat()
    calls = []

    def same_file_success(src, dst):
        calls.append((src, dst))
        assert os.path.samestat(src.stat(), dst.stat())
        if remove_stage:
            src.unlink()

    native_rename(monkeypatch, same_file_success)
    with pytest.raises(FileExistsError):
        jobs.publish_noreplace(source, target)
    assert not calls
    assert os.path.samestat(source.stat(), before)
    assert os.path.samestat(target.stat(), before)
    assert source.read_bytes() == target.read_bytes() == b'Already has a separately owned output name.'


@pytest.mark.parametrize('directory', [False, True], ids=['file', 'directory'])
def test_same_path_is_not_a_new_publication(tmp_path, monkeypatch, directory):
    source = tmp_path / 'stage'
    if directory:
        source.mkdir()
        payload = source / 'payload'
    else:
        payload = source
    payload.write_bytes(b'Preserve the already existing name.')
    before = source.stat()
    calls = []
    native_rename(monkeypatch, lambda src, dst: calls.append((src, dst)))
    with pytest.raises(FileExistsError):
        jobs.publish_noreplace(source, source)
    assert not calls
    assert os.path.samestat(source.stat(), before)
    assert payload.read_bytes() == b'Preserve the already existing name.'


def test_alias_created_by_final_callback_is_refused_before_rename(tmp_path, monkeypatch):
    source, target = tmp_path / 'stage', tmp_path / 'output'
    source.write_bytes(b'Callback-visible alias must stay untouched.')
    callbacks, renames = [], []

    def cancelled():
        callbacks.append(source.exists())
        if len(callbacks) == 2:
            os.link(source, target)
        return False

    native_rename(monkeypatch, lambda src, dst: renames.append((src, dst)))
    with pytest.raises(FileExistsError):
        jobs.publish_noreplace(source, target, cancelled=cancelled)
    assert len(callbacks) == 2 and not renames
    assert source.read_bytes() == target.read_bytes() == b'Callback-visible alias must stay untouched.'
    assert os.path.samestat(source.stat(), target.stat())


def test_late_native_noop_is_not_reported_as_a_completed_move(tmp_path, monkeypatch):
    source, target = tmp_path / 'stage', tmp_path / 'output'
    source.write_bytes(b'No-op success grants no cleanup ownership.')
    calls = []

    def late_same_file_success(src, dst):
        calls.append((src, dst))
        os.link(src, dst)
        # Model same-file success that retains both names.

    native_rename(monkeypatch, late_same_file_success)
    with pytest.raises(FileExistsError):
        jobs.publish_noreplace(source, target)
    assert calls == [(source, target)]
    assert source.read_bytes() == target.read_bytes() == b'No-op success grants no cleanup ownership.'
    assert os.path.samestat(source.stat(), target.stat())


def test_late_distinct_target_refusal_preserves_both_files(tmp_path, monkeypatch):
    source, target = tmp_path / 'stage', tmp_path / 'output'
    source.write_bytes(b'Unpublished stage.')
    calls = []

    def late_collision(src, dst):
        calls.append((src, dst))
        dst.write_bytes(b'Another publisher won.')
        raise FileExistsError(errno.EEXIST, 'Native no-replace collision', str(dst))

    native_rename(monkeypatch, late_collision)
    with pytest.raises(FileExistsError):
        jobs.publish_noreplace(source, target)
    assert calls == [(source, target)]
    assert source.read_bytes() == b'Unpublished stage.'
    assert target.read_bytes() == b'Another publisher won.'


def test_completed_move_preserves_a_new_unrelated_source_name(tmp_path, monkeypatch):
    source, target = tmp_path / 'stage', tmp_path / 'output'
    source.write_bytes(b'Actually committed output.')
    before = source.stat()
    actual_rename = os.rename

    def moved_then_recreated(src, dst):
        actual_rename(src, dst)
        src.write_bytes(b'New file outside publication ownership.')
        assert not os.path.samestat(src.stat(), before)

    native_rename(monkeypatch, moved_then_recreated)
    jobs.publish_noreplace(source, target)
    assert os.path.samestat(target.stat(), before)
    assert target.read_bytes() == b'Actually committed output.'
    assert source.read_bytes() == b'New file outside publication ownership.'


def test_known_alias_is_not_deleted_by_a_later_companion_collision(tmp_path, monkeypatch):
    stage = tmp_path / 'stage'
    stage.mkdir()
    source, target = stage / 'audio.wav', tmp_path / 'audio.wav'
    first, first_target = stage / 'audio.mid', tmp_path / 'audio.mid'
    second, second_target = stage / 'audio.json', tmp_path / 'audio.json'
    source.write_bytes(b'Unpublished audio.')
    first.write_bytes(b'Existing independently owned MIDI alias.')
    second.write_bytes(b'New receipt.')
    os.link(first, first_target)
    second_target.write_bytes(b'Another existing receipt.')
    calls = []

    def same_file_or_collision(src, dst):
        calls.append((src, dst))
        if dst.exists() and os.path.samestat(src.stat(), dst.stat()):
            # Native same-file success can remove the old source name without
            # creating the destination. That must never confer ownership.
            src.unlink()
            return
        raise FileExistsError(errno.EEXIST, 'Native no-replace collision', str(dst))

    native_rename(monkeypatch, same_file_or_collision)
    with pytest.raises(FileExistsError):
        music._publish_wave_and_receipts(source, target, [(first, first_target), (second, second_target)],
                                        cancelled=lambda: False)
    assert first_target.read_bytes() == first.read_bytes() == b'Existing independently owned MIDI alias.'
    assert second_target.read_bytes() == b'Another existing receipt.'
    assert second.read_bytes() == b'New receipt.'
    assert source.read_bytes() == b'Unpublished audio.' and not target.exists()
    assert not calls
