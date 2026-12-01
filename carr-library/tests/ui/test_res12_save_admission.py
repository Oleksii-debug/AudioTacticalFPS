"""Save All must not dispatch stale drafts or close against obsolete UI state."""
from types import SimpleNamespace
import pytest
from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


def register_disk_draft(c, key, path, *, dirty, content='новий текст'):
    def save(done):
        path.write_text(content, encoding='utf-8')
        done(SaveResult(True))
    return c.register(key, key, dirty=dirty, save=save)


@pytest.mark.parametrize('stop_error', [False, True])
def test_stop_after_dirty_before_write(tmp_path, stop_error):
    c = SaveCoordinator()
    state = {'stop': False}
    target = tmp_path / 'чернетка.txt'
    target.write_text('original')
    def dirty():
        state['stop'] = True
        return True
    def cancelled():
        if state['stop'] and stop_error:
            raise OSError('stop probe failed')
        return state['stop']
    register_disk_draft(c, 'draft', target, dirty=dirty)
    summaries = []
    assert c.save_all(summaries.append, cancelled=cancelled)
    assert target.read_text() == 'original'
    assert len(summaries) == 1 and summaries[0].cancelled
    assert not summaries[0].saved and not summaries[0].complete and not c.busy
    if stop_error:
        assert any('stop probe failed' in reason for _, reason in summaries[0].remaining)


@pytest.mark.parametrize('replace', [False, True])
def test_dirty_callback_changes_registration(tmp_path, replace):
    c = SaveCoordinator()
    target = tmp_path / 'old.txt'
    replacement = tmp_path / 'new.txt'
    def dirty():
        unregister()
        if replace:
            register_disk_draft(c, 'draft', replacement, dirty=lambda: True)
        return True
    unregister = register_disk_draft(c, 'draft', target, dirty=dirty)
    summaries = []
    c.save_all(summaries.append)
    assert not target.exists() and not replacement.exists()
    assert not summaries[0].complete and not summaries[0].saved
    assert any('changed during saving' in reason for _, reason in summaries[0].remaining)


def test_stop_probe_replaces_registration(tmp_path):
    c = SaveCoordinator()
    old = tmp_path / 'old.txt'
    new = tmp_path / 'new.txt'
    state = {'dirty_checked': False, 'changed': False}
    def dirty():
        state['dirty_checked'] = True
        return True
    register_disk_draft(c, 'draft', old, dirty=dirty)
    def cancelled():
        if state['dirty_checked'] and not state['changed']:
            state['changed'] = True
            register_disk_draft(c, 'draft', new, dirty=lambda: True)
        return False
    summaries = []
    c.save_all(summaries.append, cancelled=cancelled)
    assert state['changed']
    assert not old.exists() and not new.exists()
    assert not summaries[0].complete and not summaries[0].saved


def test_final_verification_registers_new_dirty_draft(tmp_path):
    c = SaveCoordinator()
    state = {'reads': 0}
    new = tmp_path / 'new.txt'
    def dirty():
        state['reads'] += 1
        if state['reads'] == 2:
            register_disk_draft(c, 'new', new, dirty=lambda: True)
        return False
    register_disk_draft(c, 'clean', tmp_path / 'clean.txt', dirty=dirty)
    summaries = []
    c.save_all(summaries.append)
    assert len(summaries) == 1 and not summaries[0].complete
    assert c.has_unsaved() and not new.exists() and not c.busy


@pytest.mark.parametrize('change', ['new', 'replace', 'remove'])
def test_has_unsaved_fails_closed_for_changed_snapshot(tmp_path, change):
    c = SaveCoordinator()
    def dirty():
        if change == 'remove':
            unregister()
        else:
            register_disk_draft(c, 'new' if change == 'new' else 'old',
                                tmp_path / 'draft.txt', dirty=lambda: True)
        return False
    unregister = register_disk_draft(c, 'old', tmp_path / 'old.txt', dirty=dirty)
    assert c.has_unsaved()


def test_deferred_close_new_registration_during_final_check(tmp_path):
    c = SaveCoordinator()
    state = {'dirty': True, 'new_on_check': False}
    replies, posted, closed, reports, summaries = [], [], [], [], []
    def dirty():
        if state['new_on_check']:
            state['new_on_check'] = False
            register_disk_draft(c, 'new', tmp_path / 'new.txt', dirty=lambda: True)
        return state['dirty']
    c.register('old', 'old', dirty=dirty, save=replies.append)
    c.save_all(summaries.append)
    assert defer_close(SimpleNamespace(), c, close=lambda: closed.append(True),
                       report=reports.append, alive=lambda: True, post=posted.append)
    state['dirty'] = False
    replies[0](SaveResult(True))
    assert summaries[0].complete and len(posted) == 1
    state['new_on_check'] = True
    posted[0]()
    assert not closed and c.has_unsaved()
    assert any('newer unsaved' in report for report in reports)


def test_prior_durable_write_remains_after_late_stop(tmp_path):
    c = SaveCoordinator()
    state = {'first_dirty': True, 'stop': False}
    one, two = tmp_path / 'перший.txt', tmp_path / 'другий.txt'
    two.write_text('original')
    def save(done):
        one.write_text('saved', encoding='utf-8')
        state['first_dirty'] = False
        done(SaveResult(True))
    c.register('one', 'one', dirty=lambda: state['first_dirty'], save=save)
    def second_dirty():
        state['stop'] = True
        return True
    register_disk_draft(c, 'two', two, dirty=second_dirty)
    summaries = []
    c.save_all(summaries.append, cancelled=lambda: state['stop'])
    assert one.read_text() == 'saved' and two.read_text() == 'original'
    assert summaries[0].saved == ('one',) and summaries[0].cancelled
    assert not summaries[0].complete


def test_clean_deferred_close_and_confirmed_write_still_work(tmp_path):
    c = SaveCoordinator()
    replies, posted, closed, summaries = [], [], [], []
    state = {'dirty': True}
    c.register('one', 'one', dirty=lambda: state['dirty'], save=replies.append)
    c.save_all(summaries.append)
    assert defer_close(SimpleNamespace(), c, close=lambda: closed.append(True),
                       report=lambda _: None, alive=lambda: True, post=posted.append)
    (tmp_path / 'saved').write_text('complete')
    state['dirty'] = False
    replies[0](SaveResult(True))
    assert summaries[0].complete and summaries[0].saved == ('one',)
    assert len(posted) == 1
    posted[0]()
    assert closed == [True]


@pytest.mark.parametrize('change', ['new_save', 'destroyed'])
def test_deferred_close_rechecks_busy_and_alive(tmp_path, change):
    c = SaveCoordinator()
    state = {'dirty': True, 'trigger': False, 'alive': True}
    replies, posted, closed, summaries = [], [], [], []
    def dirty():
        if state['trigger']:
            state['trigger'] = False
            if change == 'new_save':
                state['dirty'] = True
                assert c.save_all(summaries.append)
            else:
                state['alive'] = False
            return False
        return state['dirty']
    c.register('old', 'old', dirty=dirty, save=replies.append)
    c.save_all(summaries.append)
    assert defer_close(SimpleNamespace(), c, close=lambda: closed.append(True),
                       report=lambda _: None, alive=lambda: state['alive'], post=posted.append)
    state['dirty'] = False
    replies[0](SaveResult(True))
    assert summaries[0].complete and len(posted) == 1
    state['trigger'] = True
    posted[0]()
    assert not closed
    if change == 'new_save':
        assert c.busy and len(replies) == 2
        state['dirty'] = False
        replies[1](SaveResult(True))
        assert not c.busy and len(summaries) == 2 and summaries[1].complete
    else:
        assert not state['alive'] and not c.busy
