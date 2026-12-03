"""Late Stop is observed at final draft verification, not only before writes."""
from types import SimpleNamespace

import pytest
from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


@pytest.mark.parametrize('stop_error', [False, True])
def test_clean_draft_final_verification_observes_stop(stop_error):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0, stop=False)
    summaries, writes, posted, closed, reports = [], [], [], [], []
    owner = SimpleNamespace()

    def dirty():
        state.reads += 1
        if state.reads == 2:
            assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                               report=reports.append, alive=lambda: True, post=posted.append)
            state.stop = True
        return False

    def cancelled():
        if state.stop and stop_error:
            raise OSError('final stop unavailable')
        return state.stop

    coordinator.register('draft', 'Draft', dirty=dirty, save=writes.append)
    assert coordinator.save_all(summaries.append, cancelled=cancelled)
    assert len(summaries) == 1 and summaries[0].cancelled and not summaries[0].complete
    assert not summaries[0].saved and not writes and not posted and not closed
    assert not coordinator.busy and not owner._save_close_pending
    if stop_error:
        assert any('final stop unavailable' in reason for _, reason in summaries[0].remaining)


@pytest.mark.parametrize('new_edit', [False, True])
def test_final_stop_retains_durable_write_and_newer_edit(tmp_path, new_edit):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0, stop=False, dirty=True)
    destination = tmp_path / 'чернетка.txt'
    summaries = []

    def dirty():
        state.reads += 1
        if state.reads == 2:
            state.stop = True
            state.dirty = new_edit
        return state.dirty

    def save(done):
        destination.write_text('saved revision', encoding='utf-8')
        state.dirty = False
        done(SaveResult(True))

    coordinator.register('draft', 'Draft', dirty=dirty, save=save)
    assert coordinator.save_all(summaries.append, cancelled=lambda: state.stop)
    assert destination.read_text(encoding='utf-8') == 'saved revision'
    assert summaries[0].saved == ('Draft',)
    assert summaries[0].cancelled is new_edit
    assert summaries[0].complete is not new_edit
    assert not coordinator.busy


def test_final_stop_probe_registration_change_cannot_authorize_close():
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0, changed=False)
    summaries, writes = [], []

    def dirty():
        state.reads += 1
        return False

    def cancelled():
        if state.reads == 2 and not state.changed:
            state.changed = True
            coordinator.register('new', 'New draft', dirty=lambda: True, save=writes.append)
        return False

    coordinator.register('clean', 'Clean draft', dirty=dirty, save=writes.append)
    assert coordinator.save_all(summaries.append, cancelled=cancelled)
    assert state.changed and not summaries[0].complete and coordinator.has_unsaved()
    assert not writes and not coordinator.busy


def test_stop_already_observed_is_not_polled_again():
    coordinator = SaveCoordinator()
    calls, summaries = [], []

    def cancelled():
        calls.append(True)
        return len(calls) == 1

    assert coordinator.save_all(summaries.append, cancelled=cancelled)
    assert len(calls) == 1 and summaries[0].cancelled and not summaries[0].complete


def test_final_stop_after_saved_draft_registers_new_document(tmp_path):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0, stop=False, dirty=True)
    summaries, new_writes = [], []
    destination = tmp_path / 'saved.txt'

    def dirty():
        state.reads += 1
        if state.reads == 2:
            coordinator.register('new', 'New draft', dirty=lambda: True, save=new_writes.append)
            state.stop = True
        return state.dirty

    def save(done):
        destination.write_text('saved', encoding='utf-8')
        state.dirty = False
        done(SaveResult(True))

    coordinator.register('old', 'Old draft', dirty=dirty, save=save)
    assert coordinator.save_all(summaries.append, cancelled=lambda: state.stop)
    assert destination.read_text(encoding='utf-8') == 'saved'
    assert summaries[0].saved == ('Old draft',) and summaries[0].cancelled
    assert not summaries[0].complete and coordinator.has_unsaved() and not new_writes
