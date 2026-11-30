"""Controlled worker/device boundaries; no native playback claim."""
from threading import Event
from types import SimpleNamespace as NS

import pytest
from carr_library.ui.playback_queue import StudioQueue
from carr_library.audio.playlist import QueueChangeCommittedError


class Store:
    def __init__(self):
        self.calls = []
        self.value = self.receipt()

    def receipt(self, frame=4000, accuracy='historical_cursor'):
        state = NS(index=0, frame=frame, accuracy=accuracy, controls='settings',
                   items=(NS(frames=8000, sample_rate=8000),))
        return NS(owner=self, state=state)

    def review(self, *, cancelled):
        self.calls.append('review')
        if cancelled():
            raise InterruptedError('cancelled')
        return self.value

    def paths(self, review):
        if review.owner is not self:
            raise ValueError('wrong owner')
        return ('synthetic.wav',)

    def checkpoint(self, review, *, cancelled, **kwargs):
        self.calls.append('checkpoint')
        if review.owner is not self:
            raise ValueError('wrong owner')
        if cancelled():
            raise InterruptedError('cancelled')
        self.value = self.receipt(kwargs['frame'], kwargs['accuracy'])
        return self.value


@pytest.fixture
def scenario():
    store = Store()
    device = NS(index=1)
    device.GetSelection = lambda: device.index
    errors, messages, installs, plays, jobs, deferred, results = [], [], [], [], [], [], []
    owner = NS(closed=False, busy=False, cancelled=Event(),
               controller=NS(project_id='one', project_path='one.json'),
               playback_device=device, playback_device_ids=[None, 42],
               playlist_choice=NS(SetSelection=lambda value: None),
               _refresh_playback_choices=lambda: None,
               _message=lambda message, **kwargs: messages.append(message),
               _error=errors.append)
    owner.playback = NS(set_playlist=lambda paths: installs.append(paths),
                        play_index=lambda index, **kwargs: plays.append((index, kwargs)) or True)
    queue = StudioQueue.__new__(StudioQueue)
    queue.owner = owner
    queue.library = None
    queue._save_warning = None
    queue.key = ('one', 'one.json')
    queue.store = store
    queue.review = store.value
    queue.cursor = (0, 4000, 'historical_cursor')
    queue.controls = 'settings'
    queue._managed = lambda: queue.store
    queue.observe = lambda: None
    owner._run = lambda title, action, done, **kw: jobs.append((action, done, kw.get('failed'))) or True
    owner._playback_action = deferred.append

    def execute():
        action, done, failed = jobs.pop(0)
        try:
            done(action())
        except Exception as error:
            errors.append(error)
            if failed:
                failed(error)

    def prepare():
        queue.restore(resume=True)
        execute()
        assert len(deferred) == 1

    def activate():
        try:
            deferred.pop(0)()
        except Exception as error:
            errors.append(error)

    return NS(owner=owner, queue=queue, store=store, device=device, errors=errors,
              messages=messages, installs=installs, plays=plays, jobs=jobs, deferred=deferred,
              results=results, execute=execute, prepare=prepare, activate=activate)


@pytest.mark.parametrize('selected', [-1, 2, True])
def test_invalid_device_does_not_fall_back_to_default(scenario, selected):
    s = scenario
    s.device.index = selected
    s.queue.restore(resume=True)
    assert not s.jobs and not s.installs and s.errors


def test_restore_without_resume_needs_no_device_selection(scenario):
    s = scenario
    s.device.index = -1
    s.queue.restore()
    s.execute()
    assert len(s.installs) == 1 and not s.deferred and not s.errors


@pytest.mark.parametrize('change', ['cancel', 'project', 'path', 'store', 'review', 'busy', 'device', 'device_inventory', 'closed'])
def test_deferred_playback_revalidates_current_authority(scenario, change):
    s = scenario
    s.prepare()
    if change == 'cancel': s.owner.cancelled.set()
    elif change == 'project': s.owner.controller.project_id = 'two'
    elif change == 'path': s.owner.controller.project_path = 'two.json'
    elif change == 'store': s.queue.store = Store()
    elif change == 'review': s.queue.review = s.store.receipt()
    elif change == 'busy': s.owner.busy = True
    elif change == 'device': s.device.index = 0
    elif change == 'device_inventory': s.owner.playback_device_ids[1] = 77
    elif change == 'closed': s.owner.closed = True
    s.activate()
    assert not s.plays and s.errors
    assert not any('Resuming the historical' in message for message in s.messages)


def test_historical_resume_reports_only_after_actual_dispatch(scenario):
    s = scenario
    s.prepare()
    assert not s.messages and not s.plays
    s.activate()
    assert s.plays == [(0, dict(device_id=42, start_seconds=.5))]
    assert any('Resuming the historical' in message for message in s.messages)


def test_explicit_default_device_is_supported(scenario):
    s = scenario
    s.device.index = 0
    s.prepare()
    s.activate()
    assert s.plays == [(0, dict(device_id=None, start_seconds=.5))]


def test_completed_cursor_is_restored_stopped(scenario):
    s = scenario
    s.store.value = s.store.receipt(frame=8000)
    s.queue.restore(resume=True)
    s.execute()
    assert s.installs and not s.deferred and not s.plays and not s.errors
    assert s.queue.cursor[1] == 8000 and any('end of the recording' in x for x in s.messages)


@pytest.mark.parametrize('change', ['cancel', 'project', 'path', 'store'])
def test_revoked_restore_never_enters_store(scenario, change):
    s = scenario
    s.queue.restore(resume=True)
    if change == 'cancel': s.owner.cancelled.set()
    elif change == 'project': s.owner.controller.project_id = 'two'
    elif change == 'path': s.owner.controller.project_path = 'two.json'
    else: s.queue.store = Store()
    s.execute()
    assert not s.store.calls and not s.installs and not s.deferred and s.errors


def test_cancel_after_verification_prevents_install(scenario):
    s = scenario
    s.queue.restore(resume=True)
    action, done, _ = s.jobs.pop(0)
    value = action()
    s.owner.cancelled.set()
    with pytest.raises(InterruptedError):
        done(value)
    assert not s.installs and not s.deferred


@pytest.mark.parametrize('change', ['cancel', 'project', 'path', 'store'])
def test_revoked_save_never_enters_store(scenario, change):
    s = scenario
    assert s.queue._save(s.results.append)
    if change == 'cancel': s.owner.cancelled.set()
    elif change == 'project': s.owner.controller.project_id = 'two'
    elif change == 'path': s.owner.controller.project_path = 'two.json'
    else: s.queue.store = Store()
    s.execute()
    assert not s.store.calls and len(s.results) == 1 and not s.results[0].saved
    if change == 'store':
        assert not s.queue.store.calls


def test_save_settles_without_adopting_old_project_receipt(scenario):
    s = scenario
    old = s.queue.review
    s.queue._save(s.results.append)
    action, done, failed = s.jobs.pop(0)
    committed = action()
    s.owner.controller.project_id = 'two'
    try:
        done(committed)
    except InterruptedError as error:
        failed(error)
    assert s.queue.review is old and len(s.results) == 1 and not s.results[0].saved
    assert s.store.calls == ['checkpoint']


def test_late_cancel_does_not_discard_successful_save_receipt(scenario):
    s = scenario
    s.queue._save(s.results.append)
    action, done, _ = s.jobs.pop(0)
    committed = action()
    s.owner.cancelled.set()
    done(committed)
    assert s.queue.review is committed and len(s.results) == 1 and s.results[0].saved
