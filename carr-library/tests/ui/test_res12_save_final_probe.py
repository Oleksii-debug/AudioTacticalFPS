"""A final cancellation probe may reenter the UI without changing registration."""
from types import SimpleNamespace

import pytest
from carr_library.ui.save_all import SaveCoordinator, defer_close


@pytest.mark.parametrize('mode', ['edit', 'error', 'replace'])
def test_final_probe_rechecks_current_draft(mode):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0, changed=False)
    summaries, writes, posted, reports, closed, focused = [], [], [], [], [], []
    owner = SimpleNamespace()

    def dirty():
        state.reads += 1
        if state.changed and mode == 'error':
            raise OSError('draft status unavailable')
        if state.changed and mode == 'replace':
            coordinator.register('draft', 'Replacement', dirty=lambda: True, save=writes.append)
            return False
        return state.changed

    def cancelled():
        if state.reads == 2 and not state.changed:
            assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                               report=reports.append, alive=lambda: True, post=posted.append)
            state.changed = True
        return False

    coordinator.register('draft', 'Draft', dirty=dirty, save=writes.append,
                         focus=lambda: focused.append(True))
    assert coordinator.save_all(summaries.append, cancelled=cancelled)
    assert state.changed and not coordinator.busy and not owner._save_close_pending
    assert len(summaries) == 1 and not summaries[0].complete and not summaries[0].cancelled
    assert not summaries[0].saved and not writes and not posted and not closed
    assert reports[-1].startswith('The window remains open.')
    if mode == 'edit':
        assert summaries[0].remaining == (('Draft', 'newer or unsaved edits are retained'),)
        assert focused == [True]
    elif mode == 'error':
        assert summaries[0].remaining == (('Draft', 'draft status unavailable'),)
        assert focused == [True]
    else:
        assert any('open documents changed' in reason for _, reason in summaries[0].remaining)
        assert not focused


def test_clean_final_probe_stays_complete():
    coordinator = SaveCoordinator()
    summaries, writes = [], []
    coordinator.register('draft', 'Draft', dirty=lambda: False, save=writes.append)
    assert coordinator.save_all(summaries.append)
    assert len(summaries) == 1 and summaries[0].complete
    assert not writes and not coordinator.busy


def test_final_probe_does_not_dispatch_new_edit(tmp_path):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0, dirty=False)
    destination = tmp_path / 'draft.txt'
    destination.write_text('old durable contents', encoding='utf-8')
    summaries = []

    def dirty():
        state.reads += 1
        return state.dirty

    def cancelled():
        if state.reads == 2:
            state.dirty = True
        return False

    def save(done):
        pytest.fail('A newer edit must not be written implicitly by final verification')

    coordinator.register('draft', 'Draft', dirty=dirty, save=save)
    assert coordinator.save_all(summaries.append, cancelled=cancelled)
    assert not summaries[0].complete and coordinator.has_unsaved()
    assert destination.read_text(encoding='utf-8') == 'old durable contents'
