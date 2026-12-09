"""Save completion must not drive focus or closure for a superseded transaction."""
from types import SimpleNamespace

import pytest
from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


@pytest.mark.parametrize('new_result', ['success', 'failure', 'pending'])
@pytest.mark.parametrize('notification', ['primary', 'observer'])
def test_old_failed_focus_does_not_override_new_save(new_result, notification):
    c = SaveCoordinator()
    state = SimpleNamespace(dirty=True, calls=0)
    focus, receipts, pending = [], [], []

    def save(done):
        state.calls += 1
        if state.calls == 1:
            done(SaveResult(False, 'old failure'))
        elif new_result == 'pending':
            pending.append(done)
        elif new_result == 'failure':
            done(SaveResult(False, 'new failure'))
        else:
            state.dirty = False
            done(SaveResult(True))

    def start_new(summary):
        assert not summary.complete
        assert c.save_all(receipts.append)

    def first_save(done):
        if notification == 'observer' and state.calls == 0:
            assert c.after_current(start_new)
        save(done)

    c.register('draft', 'Draft', dirty=lambda: state.dirty, save=first_save,
               focus=lambda: focus.append(state.calls))
    assert c.save_all(start_new if notification == 'primary' else lambda _: None)
    assert state.calls == 2
    assert focus == ([2] if new_result == 'failure' else [])
    if new_result == 'pending':
        assert c.busy
        state.dirty = False
        pending[0](SaveResult(True))
    assert not c.busy
    assert len(receipts) == 1


@pytest.mark.parametrize('new_result', ['success', 'failure', 'cancelled'])
@pytest.mark.parametrize('timing', ['observer', 'before_dispatch', 'during_validation'])
def test_deferred_close_cannot_reuse_old_success(new_result, timing):
    c = SaveCoordinator()
    owner = SimpleNamespace()
    state = SimpleNamespace(dirty=True, checking=False, nested=False)
    callbacks, receipts, posted, closed, reports = [], [], [], [], []

    def newer():
        state.nested = True
        if new_result == 'cancelled':
            # Cancellation with no confirmed writes is incomplete even if clean.
            assert c.save_all(receipts.append, cancelled=lambda: True)
        else:
            state.dirty = True
            assert c.save_all(receipts.append)
        assert not c.busy
        assert receipts[-1].complete == (new_result == 'success')

    def dirty():
        if state.checking:
            state.checking = False
            newer()
        return state.dirty

    def save(done):
        if not state.nested:
            callbacks.append(done)
        else:
            state.dirty = False
            done(SaveResult(new_result == 'success', 'new write status'))

    c.register('draft', 'Draft', dirty=dirty, save=save)
    assert c.save_all(lambda _: None)
    if timing == 'observer':
        assert c.after_current(lambda _: newer())
    assert defer_close(owner, c, close=lambda: closed.append(True),
                       report=reports.append, alive=lambda: True, post=posted.append)
    state.dirty = False
    callbacks[0](SaveResult(True))
    if timing == 'before_dispatch':
        newer()
    elif timing == 'during_validation':
        state.checking = True
    for retry in posted:
        retry()
    assert not closed
    assert not c.busy
    assert not owner._save_close_pending
    assert any('remains open' in report for report in reports)


def test_ordinary_save_and_close_still_work():
    c = SaveCoordinator()
    owner = SimpleNamespace()
    state = SimpleNamespace(dirty=True)
    callbacks, posted, closed = [], [], []
    c.register('a', 'A', dirty=lambda: state.dirty, save=callbacks.append)
    assert c.save_all(lambda _: None)
    assert not c.save_all(lambda _: None)
    assert defer_close(owner, c, close=lambda: closed.append(True),
                       report=lambda _: None, alive=lambda: True, post=posted.append)
    state.dirty = False
    callbacks[0](SaveResult(True))
    assert len(posted) == 1
    posted[0]()
    assert closed == [True]
