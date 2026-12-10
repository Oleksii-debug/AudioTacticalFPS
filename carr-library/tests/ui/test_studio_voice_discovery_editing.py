"""A pending optional voice inventory must not strand an editable Studio draft."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice
from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
from carr_library.ui.save_all import SaveCoordinator


class Control:
    def __init__(self, value='', selection=-1):
        self.value, self.selection, self.enabled = value, selection, True
        self.items, self.focused = [], 0

    def ChangeValue(self, value):
        self.value = value

    def GetValue(self):
        return self.value

    def SetSelection(self, value):
        self.selection = value

    def GetSelection(self):
        return self.selection

    def SetItems(self, items):
        self.items = list(items)
        self.selection = -1

    def Enable(self, value=True):
        self.enabled = value

    def Disable(self):
        self.enabled = False

    def SetFocus(self):
        self.focused += 1

    def HasFocus(self):
        return bool(self.focused)


@pytest.fixture
def studio(tmp_path):
    entered, release = Event(), Event()
    ready = Event()
    posted, messages, errors, cancelled_checks = [], [], [], []

    class Registry:
        def voices(self, *, cancelled):
            entered.set()
            assert release.wait(5), 'Synthetic inventory was not released.'
            cancelled_checks.append(cancelled())
            return (Voice('fixture:voice', 'Local fixture', ('en',), 'fixture'),)

        def capabilities(self):
            return ({'engine': 'fixture', 'available': True},)

    view = AudioStudioDialog.__new__(AudioStudioDialog)
    (tmp_path / 'library').mkdir()
    view.controller = StudioController(private_root=tmp_path / 'library', registry=Registry())
    view.controller.new('Immutable source', title='Pending discovery')
    view.controller.configure(voice='fixture:voice')
    view.parent = SimpleNamespace(ui_language='en', _save_coordinator=SaveCoordinator())
    view.dialog = SimpleNamespace(SetTitle=lambda value: None, IsBeingDeleted=lambda: False,
        IsModal=lambda: True, EndModal=lambda value: None)
    view.busy = view.closed = view.close_pending = view._loading = False
    view.editing_dirty, view._script_dirty, view._save_edit_generation = True, False, 0
    view.title, view.language = Control(view.controller.title), Control('en')
    view.script, view.output, view.differences = Control(view.controller.script), Control(), Control()
    view.status = Control()
    view.input_kind, view.voice = Control(selection=0), Control(selection=-1)
    view.render_button, view.save_button, view.save_as_button = Control(), Control(), Control()
    view.voice_rows, view.windows_playback_controls = [], []
    view.controls = [view.title, view.language, view.script, view.output, view.input_kind,
                     view.voice, view.render_button, view.save_button, view.save_as_button]
    view._draft_controls = [view.title, view.language, view.script, view.input_kind,
                            view.save_button, view.save_as_button]
    view.cancel_button = Control()
    view.cancel_button.Disable()
    view.cancelled, view._active_render_pause = Event(), None
    view.playback = SimpleNamespace(native=None, stop=lambda: None, close=lambda: None)
    view.queue_state, view.operation_progress = None, None
    view._cancel_content_request = lambda: None
    view.timer = view.playback_timer = SimpleNamespace(Stop=lambda: None)
    view.executor = ThreadPoolExecutor(max_workers=1)

    def post(callback):
        posted.append(callback)
        ready.set()

    view.wx = SimpleNamespace(CallAfter=post, NOT_FOUND=-1, ID_CANCEL=5101)
    view._message = lambda text, **kwargs: messages.append((text, kwargs))
    view._error = errors.append
    view._register_save_participant()
    yield SimpleNamespace(view=view, entered=entered, release=release, ready=ready,
        posted=posted, messages=messages, errors=errors, cancelled_checks=cancelled_checks)
    release.set()
    view.cancelled.set()
    view.executor.shutdown(wait=True, cancel_futures=True)
    view._save_unregister()


def begin(studio):
    studio.view.reload_voices()
    assert studio.entered.wait(2)
    assert studio.view.busy and studio.view.cancel_button.enabled


def complete(studio):
    studio.release.set()
    assert studio.ready.wait(2)
    for callback in list(studio.posted):
        callback()


def edit(view, text):
    view.script.ChangeValue(text)
    view._changed(SimpleNamespace(GetEventObject=lambda: view.script, Skip=lambda: None))


def test_slow_discovery_keeps_editing_and_real_save_available(studio):
    view = studio.view
    begin(studio)
    assert all(control.enabled for control in view._draft_controls)
    assert not view.voice.enabled and not view.render_button.enabled
    edit(view, 'Edited while the optional engine is still starting')
    assert view.save()
    saved = view.controller.project_path
    reopened = StudioController(private_root=view.controller.private_root).open(saved)
    assert reopened.draft.source_text == 'Immutable source'
    assert reopened.script == view.script.GetValue()
    assert view.busy, 'Saving must not claim the inventory has finished.'
    complete(studio)
    assert not view.busy and not view.cancel_button.enabled
    assert view.script.GetValue() == reopened.script
    assert view.controller.voice == 'fixture:voice'
    assert view.voice.GetSelection() == 0
    assert not studio.errors
    assert studio.messages[-1][1] == {'focus': False}


def test_save_all_commits_current_draft_while_discovery_stays_pending(studio):
    view = studio.view
    begin(studio)
    edit(view, 'Save All during voice discovery')
    summaries = []
    assert view._save_coordinator.save_all(summaries.append)
    assert len(summaries) == 1 and summaries[0].complete
    assert StudioController(private_root=view.controller.private_root).open(
        view.controller.project_path).script == 'Save All during voice discovery'
    assert view.busy
    complete(studio)
    assert not studio.errors


def test_autosave_preserves_edit_without_finishing_inventory(studio):
    view = studio.view
    begin(studio)
    edit(view, 'Autosaved while local voices are pending')
    view.autosave()
    assert view.controller.project_path is not None
    assert StudioController(private_root=view.controller.private_root).open(
        view.controller.project_path).script == view.script.GetValue()
    assert view.busy
    complete(studio)


def test_discovery_does_not_admit_a_second_worker_or_project_replacement(studio):
    view = studio.view
    begin(studio)
    original = view.controller.project_id
    view._unsaved = lambda: pytest.fail('A busy project replacement must not prompt.')
    view.new()
    assert view.controller.project_id == original
    assert not view._run('Another operation', lambda: pytest.fail('Concurrent worker'), lambda _: None)
    complete(studio)


def test_cancelled_inventory_cannot_replace_the_current_voice_list(studio):
    view = studio.view
    existing = [{'id': 'fixture:previous', 'name': 'Previous', 'languages': ['en']}]
    view.voice_rows = list(existing)
    begin(studio)
    view.cancel()
    complete(studio)
    assert studio.cancelled_checks == [True]
    assert view.voice_rows == existing
    assert not view.busy and not view.cancel_button.enabled
    assert not any('Local voices loaded.' in text for text, _ in studio.messages)


def test_late_inventory_cannot_replace_another_controllers_choices(studio):
    view = studio.view
    begin(studio)
    view.controller = StudioController(private_root=view.controller.private_root)
    view.voice_rows = [{'id': 'replacement:voice'}]
    complete(studio)
    assert view.voice_rows == [{'id': 'replacement:voice'}]


def test_close_waits_for_discovery_cleanup_then_honors_unsaved_decision(studio):
    view = studio.view
    begin(studio)
    decisions = []
    view._unsaved = lambda: decisions.append(True) or False
    view.close()
    assert view.close_pending and not view.closed and not decisions
    assert view.cancelled.is_set()
    complete(studio)
    assert decisions == [True]
    assert not view.close_pending and not view.closed and not view.busy


def test_mutating_operation_cannot_borrow_previous_discovery_edit_permission(studio):
    view = studio.view
    view.busy = True
    view._discovery_edit_token = object()
    view._job_token = object()
    assert not view.save()
    assert view.controller.project_path is None
    with pytest.raises(ValueError, match='current operation'):
        view._capture()


def test_finished_discovery_cannot_authorize_saves_or_stale_mutation_result(studio):
    view = studio.view
    begin(studio)
    discovery_token = view._job_token
    assert view.save()
    saved = view.controller.project_path
    saved_bytes = saved.read_bytes()
    complete(studio)
    discovery_complete = studio.posted[-1]
    studio.posted.clear()
    studio.ready.clear()
    edit(view, 'Keep these newer words unsaved during the reviewed operation')
    entered, release, current = Event(), Event(), Event()
    current.set()
    accepted, failed = [], []
    original_title = view.controller.title

    def work():
        entered.set()
        assert release.wait(5), 'Synthetic mutating worker was not released.'
        return 'Title from the reviewed worker'

    def accept(title):
        accepted.append(title)
        view.controller.configure(title=title)

    try:
        assert view._run('Reviewed mutating operation', work, accept,
                         failed=failed.append, still_current=current.is_set)
        assert entered.wait(2)
        mutation_token = view._job_token
        assert mutation_token is not discovery_token
        discovery_complete()  # A repeated old completion cannot release newer work.
        assert view.busy and view._job_token is mutation_token
        assert view._discovery_edit_token is None
        assert not any(control.enabled for control in view._draft_controls)
        assert not view.save()
        summaries = []
        assert view._save_coordinator.save_all(summaries.append)
        assert len(summaries) == 1 and not summaries[0].complete
        assert saved.read_bytes() == saved_bytes and view.editing_dirty

        release.set()
        assert studio.ready.wait(2)
        current.clear()  # Revoke the reviewed owner after return, before GUI acceptance.
        for callback in list(studio.posted):
            callback()
            callback()
        assert not accepted and view.controller.title == original_title
        assert len(failed) == 1 and isinstance(failed[0], InterruptedError)
        assert not view.busy and view._discovery_edit_token is None
        assert saved.read_bytes() == saved_bytes and view.editing_dirty
        assert not studio.errors
    finally:
        release.set()


def test_initial_discovery_keeps_unsaved_explicit_voice_selection(studio):
    view = studio.view
    view.controller.configure(voice='fixture:previous')
    view.voice_rows = [{'id': 'fixture:voice', 'name': 'Local fixture', 'languages': ['en']}]
    view.voice.SetSelection(0)
    begin(studio)
    complete(studio)
    assert view.voice.GetSelection() == 0
    assert view.voice_rows[0]['id'] == 'fixture:voice'
    assert view.controller.voice == 'fixture:previous', 'Discovery cannot commit an unsaved selection.'


def test_explicit_reload_does_not_take_focus_after_intervening_edit(studio, monkeypatch):
    view = studio.view
    registry = view.controller.registry
    monkeypatch.setattr('carr_library.runtime_settings.configured_voice_registry', lambda *args, **kwargs: registry)
    view.reload_voices(object())
    assert studio.entered.wait(2)
    edit(view, 'Continue typing while reload is pending')
    complete(studio)
    assert view.script.GetValue() == 'Continue typing while reload is pending'
    assert studio.messages[-1][1] == {'focus': False}


def test_cancel_after_worker_return_before_ui_acceptance_preserves_choices(studio):
    view = studio.view
    begin(studio)
    studio.release.set()
    assert studio.ready.wait(2)
    view.voice_rows = [{'id': 'fixture:previous'}]
    view.cancel()
    studio.posted[0]()
    assert view.voice_rows == [{'id': 'fixture:previous'}]
    assert not view.busy
    assert not any('Local voices loaded.' in text for text, _ in studio.messages)


def test_cancelled_reloaded_registry_never_replaces_previous_registry(tmp_path, monkeypatch):
    previous, candidate, cancelled = object(), SimpleNamespace(), Event()

    def voices(**kwargs):
        cancelled.set()
        return ()

    candidate.voices = voices
    controller = StudioController(private_root=tmp_path, registry=previous)
    monkeypatch.setattr('carr_library.runtime_settings.configured_voice_registry', lambda *args, **kwargs: candidate)
    with pytest.raises(InterruptedError):
        controller.voices(reload=True, cancelled=cancelled.is_set)
    assert controller.registry is previous
    assert not controller._owns_registry
