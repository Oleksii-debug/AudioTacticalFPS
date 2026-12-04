"""Final Stop callback may change an existing draft without changing its registration."""
from types import SimpleNamespace

import pytest

from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


@pytest.mark.parametrize('stop', [False, True])
@pytest.mark.parametrize('failure', [False, True])
def test_final_stop_callback_preserves_existing_new_edit(tmp_path, stop, failure):
    c = SaveCoordinator()
    state = SimpleNamespace(reads=0, changed=False, dirty=False)
    owner = SimpleNamespace()
    target = tmp_path / 'чернетка.txt'
    target.write_bytes(b'original')
    summaries, posted, closed, writes, focused = [], [], [], [], []

    def dirty():
        state.reads += 1
        return state.dirty

    def cancelled():
        if state.reads == 2 and not state.changed:
            state.changed = True
            state.dirty = True
            assert defer_close(owner, c, close=lambda: closed.append(True),
                               report=lambda _: None, alive=lambda: True, post=posted.append)
            if failure:
                raise OSError('Stop unavailable after edit')
            return stop
        return False

    def save(done):
        writes.append(True)
        target.write_bytes(b'new')
        state.dirty = False
        done(SaveResult(True))

    c.register('draft', 'Draft', dirty=dirty, save=save, focus=lambda: focused.append(True))
    assert c.save_all(summaries.append, cancelled=cancelled)
    assert state.changed and len(summaries) == 1
    summary = summaries[0]
    assert not summary.complete and not summary.saved
    assert summary.cancelled == (stop or failure)
    assert ('Draft', 'newer or unsaved edits are retained') in summary.remaining
    assert not c.busy and not owner._save_close_pending
    assert not writes and not posted and not closed
    assert focused == [True] and target.read_bytes() == b'original'
    if failure:
        assert any('Stop unavailable after edit' in reason for _, reason in summary.remaining)
    # A subsequent explicit Save All can save the retained edit exactly once.
    again = []
    assert c.save_all(again.append)
    assert again[0].complete and writes == [True]
    assert target.read_bytes() == b'new'


def test_final_recheck_preserves_original_write_error():
    c = SaveCoordinator()
    state = SimpleNamespace(reads=0)
    summaries = []

    def dirty():
        state.reads += 1
        if state.reads >= 3:
            raise OSError('secondary dirty check')
        return True

    c.register('draft', 'Draft', dirty=dirty,
               save=lambda done: done(SaveResult(False, 'original write error')))
    assert c.save_all(summaries.append)
    assert summaries[0].remaining == (('Draft', 'original write error'),)
    assert not c.busy
