"""Stop and dirty-state admission after the reverse Save All sweep."""
import pytest
from carr_library.ui.save_all import SaveCoordinator, SaveResult


@pytest.mark.parametrize('revisioned', [False, True])
@pytest.mark.parametrize('mode', ['clean', 'dirty', 'error', 'replace', 'stop-error'])
def test_stop_during_reverse_sweep(mode, revisioned):
    coordinator = SaveCoordinator()
    reads, stop, revision = [0], [False], [0]
    summaries, observers, writes = [], [], []

    def dirty():
        reads[0] += 1
        if reads[0] == 3:
            stop[0] = True
            if mode == 'dirty':
                revision[0] += 1
                return True
            if mode == 'error':
                raise OSError('draft status unavailable')
            if mode == 'replace':
                coordinator.register('draft', 'Replacement', dirty=lambda: True, save=writes.append)
        return False

    def cancelled():
        if stop[0] and mode == 'stop-error':
            raise OSError('Stop unavailable')
        return stop[0]

    def first_probe():
        if not observers and reads[0] == 0:
            coordinator.after_current(observers.append)
        return cancelled()

    coordinator.register('draft', 'Draft', dirty=dirty, save=writes.append,
                         revision=(lambda: revision[0]) if revisioned else None)
    assert coordinator.save_all(summaries.append, cancelled=first_probe)
    assert len(summaries) == 1 and observers == summaries
    summary = summaries[0]
    assert summary.cancelled and not summary.complete
    assert not summary.saved and not writes and not coordinator.busy
    if mode == 'clean':
        assert not summary.remaining
    if mode == 'stop-error':
        assert any('Stop unavailable' in reason for _, reason in summary.remaining)


@pytest.mark.parametrize('revisioned', [False, True])
def test_final_stop_probe_cannot_certify_edited_draft(revisioned):
    coordinator = SaveCoordinator()
    reads, changed = [0], [False]
    summaries, writes = [], []

    def dirty():
        reads[0] += 1
        return changed[0]

    def cancelled():
        if reads[0] >= 3:
            changed[0] = True
        return False

    coordinator.register('draft', 'Draft', dirty=dirty, save=writes.append,
                         revision=(lambda: changed[0]) if revisioned else None)
    assert coordinator.save_all(summaries.append, cancelled=cancelled)
    assert changed[0] and not summaries[0].complete and not summaries[0].cancelled
    assert not writes and not coordinator.busy and coordinator.has_unsaved()


def test_confirmed_durable_write_still_wins_over_late_stop():
    coordinator = SaveCoordinator()
    reads, changed, stop = [0], [True], [False]
    summaries = []

    def dirty():
        reads[0] += 1
        if reads[0] == 3:
            stop[0] = True
        return changed[0]

    def save(done):
        changed[0] = False
        done(SaveResult(True))

    coordinator.register('draft', 'Draft', dirty=dirty, save=save)
    assert coordinator.save_all(summaries.append, cancelled=lambda: stop[0])
    assert stop[0] and summaries[0].complete and not summaries[0].cancelled
    assert summaries[0].saved == ('Draft',) and not coordinator.busy
