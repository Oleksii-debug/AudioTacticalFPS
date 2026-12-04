"""Retain edits dispatched by another draft's dirty predicate during verification."""
from types import SimpleNamespace

import pytest

from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


@pytest.mark.parametrize('asynchronous', [False, True])
@pytest.mark.parametrize('stop', [False, True])
def test_final_verification_retains_earlier_saved_draft_edit(tmp_path, asynchronous, stop):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(first=True, second=True, second_reads=0, changed=False, stop=False)
    summaries, replies, writes, posted, closed, focused = [], [], [], [], [], []
    owner = SimpleNamespace()
    first, second = tmp_path / 'перша.txt', tmp_path / 'друга.txt'

    def dirty_second():
        state.second_reads += 1
        if state.second_reads == 2:
            state.first, state.changed, state.stop = True, True, stop
        return state.second

    def save_first(done):
        writes.append('first')
        first.write_text('saved first revision', encoding='utf-8')
        state.first = False
        if asynchronous and not replies:
            replies.append(done)
            return
        done(SaveResult(True))

    def save_second(done):
        writes.append('second')
        second.write_text('saved second revision', encoding='utf-8')
        state.second = False
        assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                           report=lambda _: None, alive=lambda: True, post=posted.append)
        done(SaveResult(True))

    coordinator.register('first', 'First', dirty=lambda: state.first, save=save_first,
                         focus=lambda: focused.append('first'))
    coordinator.register('second', 'Second', dirty=dirty_second, save=save_second)
    assert coordinator.save_all(summaries.append, cancelled=lambda: state.stop)
    if asynchronous:
        assert coordinator.busy and not summaries
        replies[0](SaveResult(True))
    assert state.changed and state.first
    assert len(summaries) == 1 and not summaries[0].complete
    assert summaries[0].saved == ('First', 'Second')
    assert summaries[0].remaining == (('First', 'newer or unsaved edits are retained'),)
    assert summaries[0].cancelled is stop
    assert not posted and not closed and not owner._save_close_pending
    assert not coordinator.busy and focused == ['first']
    assert writes == ['first', 'second']
    assert first.read_text(encoding='utf-8') == 'saved first revision'
    assert second.read_text(encoding='utf-8') == 'saved second revision'
    # A subsequent explicit save owns the retained edit; verification never writes it.
    again = []
    assert coordinator.save_all(again.append) and again[0].complete
    assert writes == ['first', 'second', 'first'] and not state.first


def test_has_unsaved_observes_edit_from_later_predicate():
    coordinator = SaveCoordinator()
    state = SimpleNamespace(first=False, calls=0)

    def later_dirty():
        state.calls += 1
        state.first = True
        return False

    coordinator.register('first', 'First', dirty=lambda: state.first,
                         save=lambda _: pytest.fail('verification cannot write'))
    coordinator.register('later', 'Later', dirty=later_dirty,
                         save=lambda _: pytest.fail('verification cannot write'))
    assert coordinator.has_unsaved()
    assert state.first and state.calls <= 2


def test_deferred_close_retains_cross_draft_edit(tmp_path):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(first=True, closing=False, changed=False)
    owner = SimpleNamespace()
    replies, summaries, posted, closed, reports = [], [], [], [], []
    target = tmp_path / 'чернетка.txt'
    target.write_bytes(b'original')

    def later_dirty():
        if state.closing:
            state.first, state.changed = True, True
        return False

    coordinator.register('first', 'First', dirty=lambda: state.first, save=replies.append)
    coordinator.register('later', 'Later', dirty=later_dirty,
                         save=lambda _: pytest.fail('clean draft cannot be written'))
    assert coordinator.save_all(summaries.append)
    assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                       report=reports.append, alive=lambda: True, post=posted.append)
    target.write_bytes(b'saved')
    state.first = False
    replies[0](SaveResult(True))
    assert summaries[0].complete and len(posted) == 1
    state.closing = True
    posted[0]()
    assert state.changed and state.first and not closed
    assert 'newer unsaved changes' in reports[-1]
    assert target.read_bytes() == b'saved' and not owner._save_close_pending


def test_recheck_error_preserves_confirmed_save_without_clean_summary(tmp_path):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(dirty=True, reads=0)
    summaries = []
    target = tmp_path / 'saved.txt'

    def dirty():
        state.reads += 1
        if state.reads == 3:
            raise OSError('draft status changed during verification')
        return state.dirty

    def save(done):
        target.write_bytes(b'durable')
        state.dirty = False
        done(SaveResult(True))

    coordinator.register('first', 'First', dirty=dirty, save=save)
    coordinator.register('clean', 'Clean', dirty=lambda: False, save=lambda _: None)
    assert coordinator.save_all(summaries.append)
    assert not summaries[0].complete and summaries[0].saved == ('First',)
    assert summaries[0].remaining == (('First', 'draft status changed during verification'),)
    assert target.read_bytes() == b'durable' and not coordinator.busy


def test_clean_observation_invalidated_by_reentrant_save_generation():
    coordinator = SaveCoordinator()
    state = SimpleNamespace(started=False)
    nested = []

    def dirty():
        if not state.started:
            state.started = True
            assert coordinator.save_all(nested.append)
        return False

    coordinator.register('first', 'First', dirty=dirty,
                         save=lambda _: pytest.fail('clean draft cannot be written'))
    assert coordinator.has_unsaved()
    assert len(nested) == 1 and nested[0].complete and not coordinator.busy
    assert not coordinator.has_unsaved()


@pytest.mark.parametrize('save_all', [False, True])
def test_visible_registration_churn_fails_closed_without_loop(save_all):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(calls=0)
    summaries = []

    def dirty():
        state.calls += 1
        assert state.calls <= 8, 'verification must be bounded'
        coordinator.register('replacement', 'Replacement', dirty=dirty,
                             save=lambda _: pytest.fail('verification cannot write'))
        return False

    coordinator.register('first', 'First', dirty=dirty,
                         save=lambda _: pytest.fail('verification cannot write'))
    if save_all:
        assert coordinator.save_all(summaries.append)
        assert len(summaries) == 1 and not summaries[0].complete and not coordinator.busy
    else:
        assert coordinator.has_unsaved()
    assert state.calls <= 8
