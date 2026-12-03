"""Save All receipts and independent close observers under fault injection."""
import errno
from types import SimpleNamespace

import pytest

from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


@pytest.mark.parametrize('invalid', [
    SaveResult(1), SaveResult('false'), SaveResult([True]), SaveResult(None),
    SaveResult(True, None), SaveResult(True, 123), SaveResult(False, 123),
], ids=['int', 'string', 'list', 'null-status', 'null-message', 'int-message', 'invalid-failure-message'])
def test_malformed_receipt_is_never_confirmed_or_allowed_to_close(invalid):
    coordinator = SaveCoordinator()
    dirty, callbacks, summaries = [True], [], []
    owner, posted, closed, messages = SimpleNamespace(), [], [], []
    coordinator.register('draft', 'Draft', dirty=lambda: dirty[0], save=callbacks.append)
    assert coordinator.save_all(summaries.append)
    assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                       report=messages.append, alive=lambda: True, post=posted.append)
    # Even a buggy participant which clears dirty cannot manufacture a receipt.
    dirty[0] = False
    callbacks[0](invalid)
    assert not summaries[0].complete
    assert not summaries[0].saved
    assert summaries[0].remaining == (('Draft', 'save completion was not confirmed'),)
    assert not posted and not closed and not owner._save_close_pending
    assert not coordinator.busy
    assert 'remains open' in messages[-1]


@pytest.mark.parametrize('failed_callback', ['primary', 'first-observer', 'both'])
def test_faulty_notifications_do_not_strand_other_observers_or_focus(failed_callback):
    coordinator = SaveCoordinator()
    callbacks, observed, focused, messages = [], [], [], []
    owner, posted, closed = SimpleNamespace(), [], []
    coordinator.register('draft', 'Draft', dirty=lambda: True, save=callbacks.append,
                         focus=lambda: focused.append('draft'))

    def primary(summary):
        observed.append(('primary', summary))
        if failed_callback in ('primary', 'both'):
            raise RuntimeError('primary delivery failed')

    def observer(summary):
        observed.append(('observer', summary))
        if failed_callback in ('first-observer', 'both'):
            raise RuntimeError('observer delivery failed')

    assert coordinator.save_all(primary)
    assert coordinator.after_current(observer)
    assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                       report=messages.append, alive=lambda: True, post=posted.append)
    assert coordinator.after_current(lambda summary: observed.append(('last', summary)))
    expected = 'observer delivery failed' if failed_callback == 'first-observer' else 'primary delivery failed'
    with pytest.raises(RuntimeError, match=expected):
        callbacks[0](SaveResult(False, 'write failed'))
    assert [name for name, _ in observed] == ['primary', 'observer', 'last']
    assert all(summary is observed[0][1] for _, summary in observed)
    assert focused == ['draft']
    assert not coordinator.busy and not coordinator._completion_observers
    assert not owner._save_close_pending and not posted and not closed
    assert 'write failed' in messages[-1]
    # A duplicated late reply cannot deliver again.
    callbacks[0](SaveResult(True))
    assert len(observed) == 3


def test_broken_window_dispatch_does_not_strand_another_pending_close(tmp_path):
    coordinator = SaveCoordinator()
    dirty, callbacks, summaries = [True], [], []
    first, second = SimpleNamespace(), SimpleNamespace()
    posted, closed = [], []
    coordinator.register('draft', 'Draft', dirty=lambda: dirty[0], save=callbacks.append)
    assert coordinator.save_all(summaries.append)

    def unavailable_post(callback):
        raise RuntimeError('dispatcher unavailable')

    assert defer_close(first, coordinator, close=lambda: closed.append('first'),
                       report=lambda message: None, alive=lambda: True, post=unavailable_post)
    assert defer_close(second, coordinator, close=lambda: closed.append('second'),
                       report=lambda message: None, alive=lambda: True, post=posted.append)
    destination = tmp_path / 'draft.txt'
    destination.write_bytes(b'confirmed output')
    dirty[0] = False
    with pytest.raises(RuntimeError, match='dispatcher unavailable'):
        callbacks[0](SaveResult(True))
    assert summaries[0].complete
    assert not first._save_close_pending and not second._save_close_pending
    assert len(posted) == 1 and not closed
    posted.pop()()
    assert closed == ['second']
    assert destination.read_bytes() == b'confirmed output'


def test_disk_full_draft_does_not_prevent_other_durable_write(tmp_path):
    coordinator = SaveCoordinator()
    destination = tmp_path / 'other.txt'
    original = tmp_path / 'original.txt'
    original.write_bytes(b'immutable original')
    dirty = {'first': True, 'second': True}
    summaries = []

    def disk_full(done):
        raise OSError(errno.ENOSPC, 'synthetic disk full')

    def save_other(done):
        destination.write_bytes(b'other draft')
        dirty['second'] = False
        done(SaveResult(True))

    coordinator.register('first', 'First', dirty=lambda: dirty['first'], save=disk_full)
    coordinator.register('second', 'Second', dirty=lambda: dirty['second'], save=save_other)
    assert coordinator.save_all(summaries.append)
    assert not summaries[0].complete and summaries[0].saved == ('Second',)
    assert 'synthetic disk full' in summaries[0].remaining[0][1]
    assert dirty == {'first': True, 'second': False}
    assert original.read_bytes() == b'immutable original'
    assert destination.read_bytes() == b'other draft'
    assert not coordinator.busy
