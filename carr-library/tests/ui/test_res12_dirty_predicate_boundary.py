"""A failure while interpreting a dirty result must settle Save All safely."""
from types import SimpleNamespace

import pytest
from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


class BrokenTruth:
    def __bool__(self):
        raise OSError('dirty state unavailable')


@pytest.mark.parametrize('bad_read', [1, 2])
@pytest.mark.parametrize('asynchronous', [False, True])
def test_dirty_truth_failure_settles_without_losing_other_saved_draft(tmp_path, bad_read, asynchronous):
    c = SaveCoordinator()
    state = SimpleNamespace(reads=0, good_dirty=True)
    summaries, observers, posted, closed, reports, bad_writes, focused = [], [], [], [], [], [], []
    owner = SimpleNamespace()
    good = tmp_path / 'збережений.txt'
    bad = tmp_path / 'чернетка.txt'
    bad.write_text('original', encoding='utf-8')
    replies = []

    def good_save(done):
        good.write_text('durable', encoding='utf-8')
        state.good_dirty = False
        if asynchronous:
            replies.append(done)
        else:
            assert c.after_current(observers.append)
            assert defer_close(owner, c, close=lambda: closed.append(True), report=reports.append,
                               alive=lambda: True, post=posted.append)
            done(SaveResult(True))

    def bad_dirty():
        state.reads += 1
        return BrokenTruth() if state.reads == bad_read else False

    def bad_save(done):
        bad_writes.append(True)
        bad.write_text('overwritten', encoding='utf-8')
        done(SaveResult(True))

    c.register('good', 'Good', dirty=lambda: state.good_dirty, save=good_save)
    c.register('bad', 'Bad', dirty=bad_dirty, save=bad_save, focus=lambda: focused.append(True))
    assert c.save_all(summaries.append)
    if asynchronous:
        assert c.after_current(observers.append)
        assert defer_close(owner, c, close=lambda: closed.append(True), report=reports.append,
                           alive=lambda: True, post=posted.append)
        replies[0](SaveResult(True))
    assert len(summaries) == 1 and observers == summaries
    summary = summaries[0]
    assert summary.saved == ('Good',)
    assert summary.remaining == (('Bad', 'dirty state unavailable'),)
    assert not summary.complete and not summary.cancelled
    assert not c.busy and not owner._save_close_pending
    assert not posted and not closed and not bad_writes
    assert focused == [True]
    assert good.read_text(encoding='utf-8') == 'durable'
    assert bad.read_text(encoding='utf-8') == 'original'
    # The next attempt remains usable once the transient predicate recovers.
    again = []
    assert c.save_all(again.append) and again[0].complete and not c.busy


@pytest.mark.parametrize('truth', [0, 1, [], ['changed']])
def test_truth_compatible_dirty_predicates_keep_existing_behavior(truth):
    c = SaveCoordinator()
    calls, summaries = [], []
    state = SimpleNamespace(value=truth)

    def save(done):
        calls.append(True)
        state.value = False
        done(SaveResult(True))

    c.register('draft', 'Draft', dirty=lambda: state.value, save=save)
    assert c.save_all(summaries.append)
    assert len(calls) == int(bool(truth)) and summaries[0].complete and not c.busy
