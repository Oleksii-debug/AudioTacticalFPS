"""Controlled worker/device boundaries; no native playback claim."""
from threading import Event, RLock
from types import SimpleNamespace as NS

import pytest
from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.ui.playback_queue import StudioQueue
from carr_library.audio.playlist import QueueChangeCommittedError
from carr_library.audio.playback_devices import PlaybackDevice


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
    binding = PlaybackDevice(42, 'Output A', 'interface-a', 1, 2, 3, 2)
    device.GetSelection = lambda: device.index
    errors, messages, installs, plays, jobs, deferred, results = [], [], [], [], [], [], []
    owner = NS(closed=False, busy=False, cancelled=Event(),
               controller=NS(project_id='one', project_path='one.json', result=None),
               playback_device=device, playback_device_ids=[None, 42],
               playback_device_bindings=[None, binding],
               playlist_choice=NS(SetSelection=lambda value: None),
               _refresh_playback_choices=lambda: None,
               _message=lambda message, **kwargs: messages.append(message),
               _error=errors.append)
    owner.playback = NS(_queue=(), path=None, playlist_index=None, segments=(), _device_id=None,
                        native=NS(_lock=RLock(), _thread=object(), _stop_generation=0), process=None,
                        play_index=lambda index, **kwargs: plays.append((index, kwargs)) or True)

    def install(paths):
        installs.append(paths)
        owner.playback._queue = tuple(list(paths))

    owner.playback.set_playlist = install
    owner._selected_playback_context = lambda: AudioStudioDialog._selected_playback_context(owner)
    owner._selected_playback_binding = lambda selected: AudioStudioDialog._selected_playback_binding(owner, selected)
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
    owner._playback_action = lambda action, **kwargs: deferred.append(action)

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


@pytest.mark.parametrize('change', [
    'queue', 'player', 'thread', 'generation', 'segments', 'native', 'process',
    'recording', 'index', 'current-device', 'controller', 'result', 'selector',
    'inventory-same', 'inventory-unused', 'same-id-index', 'close-pending',
])
def test_saved_resume_rejects_replaced_session_or_output(scenario, change):
    s = scenario
    if change == 'same-id-index':
        s.owner.playback_device_ids.append(42)
        s.owner.playback_device_bindings.append(s.owner.playback_device_bindings[1])
    s.prepare()
    player = s.owner.playback
    if change == 'queue': player._queue = tuple(list(player._queue))
    elif change == 'player': s.owner.playback = NS(**vars(player))
    elif change == 'thread': player.native._thread = object()
    elif change == 'generation': player.native._stop_generation += 1
    elif change == 'segments': player.segments = ((0.0, 'replacement'),)
    elif change == 'native': player.native = NS(**vars(player.native))
    elif change == 'process': player.process = object()
    elif change == 'recording': player.path = 'other.wav'
    elif change == 'index': player.playlist_index = 0
    elif change == 'current-device': player._device_id = 99
    elif change == 'controller': s.owner.controller = NS(**vars(s.owner.controller))
    elif change == 'result': s.owner.controller.result = object()
    elif change == 'selector': s.owner.playback_device = NS(GetSelection=lambda: 1)
    elif change == 'inventory-same': s.owner.playback_device_ids = list(s.owner.playback_device_ids)
    elif change == 'inventory-unused': s.owner.playback_device_ids.append(99)
    elif change == 'same-id-index': s.device.index = 2
    elif change == 'close-pending': s.owner.close_pending = True
    s.activate()
    assert not s.plays and len(s.errors) == 1
    assert not any('Resuming the historical' in message for message in s.messages)


def test_historical_resume_reports_only_after_actual_dispatch(scenario):
    s = scenario
    s.prepare()
    assert not s.messages and not s.plays
    s.activate()
    binding = s.owner.playback_device_bindings[1]
    assert s.plays == [(0, dict(device_id=binding, start_seconds=.5))]
    assert s.plays[0][1]['device_id'] is binding
    assert any('Resuming the historical' in message for message in s.messages)


@pytest.mark.parametrize('phase', ['verification', 'quiet-output'])
@pytest.mark.parametrize('change', ['same-index-other-interface', 'same-value-new-record',
                                     'same-values-new-list', 'raw-index', 'missing-binding'])
def test_saved_resume_rejects_stale_stable_binding(scenario, phase, change):
    s = scenario
    if phase == 'verification':
        s.queue.restore(resume=True)
    else:
        s.prepare()
    bindings = s.owner.playback_device_bindings
    if change == 'same-index-other-interface':
        bindings[1] = PlaybackDevice(42, 'Output B', 'interface-b', 1, 2, 3, 2)
    elif change == 'same-value-new-record':
        from dataclasses import replace
        bindings[1] = replace(bindings[1])
    elif change == 'same-values-new-list':
        s.owner.playback_device_bindings = list(bindings)
    elif change == 'raw-index':
        bindings[1] = 42
    else:
        bindings.pop()
    if phase == 'verification':
        s.execute()
    s.activate()
    assert not s.plays and len(s.errors) == 1
    assert not any('Resuming the historical' in message for message in s.messages)


@pytest.mark.parametrize('value', [42, None, PlaybackDevice(42, 'Output A', '', 1, 2, 3, 2)])
def test_saved_resume_refuses_nonselectable_explicit_binding(scenario, value):
    s = scenario
    s.owner.playback_device_bindings[1] = value
    s.queue.restore(resume=True)
    assert not s.jobs and not s.installs and not s.plays and len(s.errors) == 1


def test_bookmark_activation_forwards_exact_binding(scenario):
    s = scenario
    bookmark = NS(label='Chapter')
    s.store.value.digest = 'same-receipt'
    s.store.bookmark_position = lambda review, mark: (0, 2000)
    s.owner.playback.retain_playlist_recording = lambda index: object()
    binding = s.owner.playback_device_bindings[1]
    s.queue.restore(bookmark=bookmark, bookmark_review=s.queue.review)
    s.execute()
    assert not s.plays and len(s.deferred) == 1
    s.activate()
    assert s.plays == [(0, dict(device_id=binding, start_seconds=.25))]
    assert s.plays[0][1]['device_id'] is binding
    assert not s.errors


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


@pytest.mark.parametrize('command', ['append', 'clear'])
@pytest.mark.parametrize('state', ['busy', 'closed'])
def test_mutation_rejected_before_managed_resolution(scenario, command, state):
    s = scenario
    setattr(s.owner, state, True)
    managed = []
    s.queue._managed = lambda: managed.append(True) or s.store
    s.queue.save_now = lambda: True
    if command == 'append':
        s.queue.append(['audio.wav'])
    else:
        s.queue.clear()
    assert not managed and not s.jobs


def test_append_freezes_selected_paths(scenario):
    s = scenario
    s.queue.save_now = lambda: True
    selected, received = ['first.wav'], []
    s.store.append = lambda paths, **kw: received.extend(paths) or s.store.receipt()
    s.queue.append(selected)
    selected[:] = ['second.wav']
    s.execute()
    assert received == ['first.wav'] and not s.errors


@pytest.mark.parametrize('command', ['append', 'clear'])
@pytest.mark.parametrize('change', ['cancel', 'project', 'path', 'store'])
def test_revoked_mutation_does_not_enter_store(scenario, command, change):
    s = scenario
    s.queue.save_now = lambda: True
    s.store.append = lambda paths, **kw: s.store.calls.append('append') or s.store.receipt()
    s.store.checkpoint = lambda *a, **kw: s.store.calls.append('checkpoint') or s.store.receipt()
    if command == 'append': s.queue.append(['audio.wav'])
    else: s.queue.clear()
    if change == 'cancel': s.owner.cancelled.set()
    elif change == 'project': s.owner.controller.project_id = 'two'
    elif change == 'path': s.owner.controller.project_path = 'two.json'
    else: s.queue.store = Store()
    s.execute()
    assert not s.store.calls and not s.installs and s.errors


def test_clear_rechecks_cancel_after_loading_initial_receipt(scenario):
    s = scenario
    s.queue.review = None
    def read(**kw):
        s.owner.cancelled.set()
        return s.store.value
    s.store.review = read
    s.store.checkpoint = lambda *a, **kw: s.store.calls.append('checkpoint') or s.store.receipt()
    s.queue.clear()
    s.execute()
    assert not s.store.calls and not s.installs and s.errors


@pytest.mark.parametrize('change', ['busy', 'project', 'path'])
def test_sync_save_does_not_enter_stale_store_or_clear_stop(scenario, change):
    s = scenario
    s.queue.dirty = lambda: True
    s.owner.cancelled.set()
    if change == 'busy': s.owner.busy = True
    elif change == 'project': s.owner.controller.project_id = 'two'
    else: s.owner.controller.project_path = 'two.json'
    with pytest.raises((InterruptedError, RuntimeError)):
        s.queue.save_now()
    assert not s.store.calls and s.owner.cancelled.is_set()


def test_sync_save_preserves_committed_value_without_adopting_into_new_scope(scenario):
    s = scenario
    s.queue.dirty = lambda: True
    old = s.queue.review
    committed = s.store.receipt(frame=6000)
    def checkpoint(*a, **kw):
        s.store.value = committed
        s.owner.controller.project_path = 'other.json'
        return committed
    s.store.checkpoint = checkpoint
    with pytest.raises(InterruptedError):
        s.queue.save_now()
    assert s.queue.review is old and s.store.value is committed


def test_sync_save_updates_confirmed_current_receipt(scenario):
    s = scenario
    s.queue.dirty = lambda: True
    s.queue.cursor = (0, 5000, 'completed_buffers')
    assert s.queue.save_now() is True
    assert s.queue.review is s.store.value and s.queue.review.state.frame == 5000


@pytest.fixture
def measured_scenario(scenario, tmp_path):
    s = scenario
    s.queue.observe = StudioQueue.observe.__get__(s.queue)
    s.store.audio = tmp_path
    item = s.queue.review.state.items[0]
    item.asset, item.channels = 'audio.wav', 1
    path = tmp_path / 'assets' / item.asset
    snapshot = NS(state='playing', path=str(path), total_frames=8000, sample_rate=8000,
                  channels=1, position_accuracy='driver_reported', position_frames=5000)
    s.owner.playback.playlist_index = 0
    s.owner.playback.playlist = (path,)
    s.owner.playback.path = path
    s.owner.playback.status = lambda: snapshot
    s.snapshot = snapshot
    return s


@pytest.mark.parametrize('field,value', [('path', 'other.wav'), ('total_frames', 9000),
    ('sample_rate', 16000), ('channels', 2), ('channels', True), ('position_frames', True),
    ('position_frames', -1), ('position_frames', 8001), ('position_frames', 5000.0)])
def test_measured_cursor_requires_matching_native_geometry(measured_scenario, field, value):
    s = measured_scenario
    setattr(s.snapshot, field, value)
    s.queue.observe()
    assert s.queue.cursor == (0, 4000, 'historical_cursor')


def test_valid_measured_and_external_cursor_are_distinguished(measured_scenario):
    s = measured_scenario
    s.queue.observe()
    assert s.queue.cursor == (0, 5000, 'driver_reported')
    s.snapshot.position_accuracy = 'external_player'
    s.queue.observe()
    assert s.queue.cursor == (0, None, 'external_player')


def test_old_native_position_does_not_enter_changed_project(measured_scenario):
    s = measured_scenario
    s.owner.controller.project_path = 'other.json'
    s.queue.observe()
    assert s.queue.cursor == (0, 4000, 'historical_cursor')


@pytest.mark.parametrize('language, expected', [
    ('en', ('Save queue and position', 'Restore saved queue', 'Resume saved position')),
    ('uk', ('Зберегти чергу й позицію', 'Відновити збережену чергу',
            'Продовжити відтворення зі збереженої позиції')),
])
def test_retained_queue_control_captions(language, expected):
    from carr_library.ui.studio_labels import studio_text
    assert tuple(studio_text(language, key) for key in (
        'Save queue and position', 'Restore saved queue', 'Resume saved position')) == expected


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('command', ['restore', 'resume', 'completed', 'append', 'save', 'busy-save'])
def test_retained_queue_status_language(scenario, language, command):
    s = scenario
    s.owner.parent = NS(ui_language=language)
    expected = {
        'restore': (
            'Saved queue verified and restored in a stopped state. Choose the current output device and an explicit Play or Resume action. The saved position is a historical coordinate, not new device evidence.',
            'Збережену чергу перевірено й відновлено в зупиненому стані. Виберіть поточний пристрій виведення та явно запустіть або продовжте відтворення. Збережена позиція є історичною координатою, а не новим вимірюванням пристрою.'),
        'resume': (
            'Resuming the historical saved coordinate; it is not a newly measured playback position.',
            'Відтворення продовжується зі збереженої історичної координати, а не з нової виміряної позиції.'),
        'completed': (
            'The saved position is at the end of the recording. Choose a recording and Play explicitly.',
            'Збережена позиція розташована в кінці запису. Виберіть запис і явно запустіть відтворення.'),
        'append': (
            'Saved 1 retained recordings. Choose Play selected recording or Resume saved position.',
            'Збережено записів: 1. Виберіть «Відтворити вибраний запис» або «Продовжити відтворення зі збереженої позиції».'),
        'save': (
            'Playback queue, measured position and playback settings saved.',
            'Чергу, виміряну позицію та налаштування відтворення збережено.'),
        'busy-save': (
            'The playback queue has a running operation; keep its window open.',
            'У черзі відтворення виконується операція; залиште її вікно відкритим.'),
    }[command][language == 'uk']
    if command == 'restore':
        s.queue.restore()
        s.execute()
    elif command == 'resume':
        s.prepare()
        assert not s.messages and not s.plays
        s.activate()
    elif command == 'completed':
        s.store.value = s.store.receipt(frame=8000)
        s.queue.restore(resume=True)
        s.execute()
        assert not s.deferred
    elif command == 'append':
        s.queue.save_now = lambda: True
        s.store.append = lambda paths, **kw: s.store.receipt()
        s.queue.append(['audio.wav'])
        s.execute()
    elif command == 'save':
        assert s.queue.save()
        s.execute()
    else:
        s.owner.busy = True
        assert not s.queue.save_for_all(s.results.append)
        assert not s.results[0].saved and s.results[0].message == expected
        assert not s.jobs and not s.plays and not s.errors
        return
    assert s.messages == [expected] and not s.errors
    assert bool(s.plays) == (command == 'resume')


@pytest.mark.parametrize('message, expected', [
    ('Choose an output device before resuming the saved position.',
     'Виберіть пристрій виведення, перш ніж продовжити відтворення зі збереженої позиції.'),
    ('No measured cursor is saved. Choose a recording and Play from its beginning.',
     'Виміряну позицію не збережено. Виберіть запис і відтворіть його з початку.'),
    ('The output device selection changed. Choose Resume again.',
     'Вибір пристрою виведення змінився. Повторно виберіть продовження відтворення.'),
    ('The saved playback request is no longer current.',
     'Запит на відновлення відтворення більше не актуальний.'),
])
def test_retained_queue_errors_use_studio_translation(message, expected):
    from carr_library.ui.studio_labels import studio_text
    assert studio_text('uk', message) == expected
    assert studio_text('en', message) == message
