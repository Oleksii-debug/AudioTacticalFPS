"""Actual native handler logic with controlled scheduling; no wx/LLM qualification."""
from concurrent.futures import Future
from dataclasses import replace
import json
import sys
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService
from carr_library.providers import ProfileStore, ProviderGateway, ProviderProfile
from carr_library.ui import assistant_dialog


class Widget:
    def __init__(self, parent=None, *args, value='', label='', choices=(), **kwargs):
        self.parent, self.value, self.label, self.choices = parent, value, label, list(choices)
        self.enabled, self.selection, self.name = True, -1, ''
        self.bindings, self.destroyed, self.modal = {}, False, False
    def SetName(self, value): self.name = value
    def GetValue(self): return self.value
    def SetValue(self, value):
        if self.destroyed:
            raise AssertionError('A late callback touched a destroyed control.')
        self.value = value
    ChangeValue = SetValue
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def SetLabel(self, value): self.label = value
    def Enable(self, value=True): self.enabled = value
    def Disable(self): self.enabled = False
    def SetFocus(self):
        if self.destroyed:
            raise AssertionError('A late callback focused a destroyed control.')
    def Bind(self, event, callback, **kwargs): self.bindings[event] = callback
    def SetSizer(self, sizer): pass
    def IsModal(self): return self.modal
    def EndModal(self, code): self.modal = False
    def Hide(self): self.hidden = True
    def Destroy(self): self.destroyed = True


class Sizer:
    def __init__(self, *args, **kwargs): pass
    def Add(self, *args, **kwargs): pass


class ControlledExecutor:
    def __init__(self):
        self.pending, self.shutdowns = [], []
        self.in_worker = False
    def submit(self, callback, *args, **kwargs):
        future = Future()
        future.set_running_or_notify_cancel()
        self.pending.append((future, callback, args, kwargs))
        return future
    def complete(self):
        future, callback, args, kwargs = self.pending.pop(0)
        self.in_worker = True
        try:
            future.set_result(callback(*args, **kwargs))
        except BaseException as exc:
            future.set_exception(exc)
        finally:
            self.in_worker = False
    def shutdown(self, **kwargs): self.shutdowns.append(kwargs)


@pytest.fixture
def native_handlers(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    profile = ProviderProfile('chosen-local', 'Chosen local profile', 'openai-compatible',
        'http://127.0.0.1:9/v1', 'synthetic-model', ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    e = SimpleNamespace(app=app, profile=profile, store=store, calls=[], queue=[], choices=[],
                        before_response=lambda: None, on_confirmation=lambda: None,
                        approve=True, executor=ControlledExecutor())
    e.frame = SimpleNamespace(library=app, active=None)
    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL', 'LEFT', 'TOP',
        'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY', 'EVT_BUTTON', 'EVT_TEXT', 'EVT_CHOICE',
        'EVT_CHECKBOX', 'EVT_CLOSE', 'ID_OK', 'ID_CLOSE', 'ID_YES', 'ID_NO', 'YES_NO',
        'NO_DEFAULT', 'ICON_QUESTION')
    wx = SimpleNamespace(**{name: index + 1 for index, name in enumerate(constants)})
    e.wx = wx
    def drain():
        while e.queue:
            callback, args = e.queue.pop(0)
            callback(*args)
    e.drain = drain
    class Dialog(Widget):
        def ShowModal(self):
            self.modal = True
            e.dialog = self
            e.drain()
            e.scenario(e)
            self.modal = False
            return wx.ID_CLOSE
        def Destroy(self):
            super().Destroy()
            for value in e.controls.values():
                if isinstance(value, Widget):
                    value.destroyed = True
    class Choice(Widget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.selection = 0
        def ShowModal(self):
            e.choices.append(self)
            return wx.ID_OK
    class Confirmation(Widget):
        def ShowModal(self):
            e.on_confirmation()
            return wx.ID_YES if e.approve else wx.ID_NO
    wx.Dialog, wx.SingleChoiceDialog, wx.MessageDialog = Dialog, Choice, Confirmation
    for name in ('StaticText', 'TextCtrl', 'Button', 'Choice'):
        setattr(wx, name, Widget)
    wx.CheckBox = lambda parent, **kwargs: Widget(parent, value=False, **kwargs)
    wx.BoxSizer = Sizer
    wx.CallAfter = lambda callback, *args: e.queue.append((callback, args))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(assistant_dialog, 'ThreadPoolExecutor', lambda **kwargs: e.executor)
    original_validate = AssistantService.validate
    def validate_off_ui(self, plan):
        assert e.executor.in_worker, 'Local runtime/plan validation ran on the event thread.'
        return original_validate(self, plan)
    monkeypatch.setattr(AssistantService, 'validate', validate_off_ui)
    def synthetic_request(self, selected, request, **kwargs):
        if kwargs['cancelled']():
            raise InterruptedError('Synthetic request was cancelled before transmission.')
        assert request.fingerprint(selected) in kwargs['approval'].request_hashes
        assert kwargs['approval'].max_calls == 1 and kwargs['approval'].budget_micros == 0
        e.calls.append((selected, request))
        e.before_response()
        return json.dumps({'choices': [{'message': {'content': json.dumps({
            'schema': 'carr-assistant-plan/1', 'summary': 'Synthetic proposal, no model quality claim',
            'steps': [{'tool': 'library.create', 'arguments': {'name': 'Reviewed library'}}]})}}]}).encode('utf-8')
    monkeypatch.setattr(ProviderGateway, 'perform', synthetic_request)
    def ready(dialog, controls):
        e.controls = controls
    def show(scenario):
        e.scenario = scenario
        assistant_dialog.show_assistant(e.frame, on_ready=ready)
        return e
    e.show = show
    e.press = lambda name: e.controls[name].bindings[wx.EVT_BUTTON](None)
    e.invalidate = lambda field='instruction': e.controls[field].bindings[
        wx.EVT_CHOICE if field == 'scope' else wx.EVT_CHECKBOX if field == 'full_backup' else wx.EVT_TEXT](
            SimpleNamespace(Skip=lambda: None))
    e.finish = lambda: (e.executor.complete(), e.drain())
    return e


def test_guided_preview_is_background_and_never_requests_a_model(native_handlers):
    def scenario(e):
        e.press('preview')
        assert len(e.executor.pending) == 1 and not e.calls
        assert not e.controls['run'].enabled
        e.finish()
        assert e.controls['run'].enabled and not e.calls
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
    native_handlers.show(scenario)


def test_model_proposal_requires_separate_preview_and_run(native_handlers):
    def scenario(e):
        e.controls['instruction'].ChangeValue('Create one named library.')
        e.press('model')
        assert len(e.executor.pending) == 1 and not e.calls
        assert not any(button.enabled for button in e.controls['folder_buttons'])
        e.finish()
        assert len(e.calls) == 1 and not e.controls['run'].enabled
        assert 'Nothing has run' in e.controls['review'].GetValue()
        e.press('run')
        assert not e.executor.pending and AssistantService(e.app).jobs() == ()
        e.press('preview')
        e.finish()
        assert e.controls['run'].enabled and AssistantService(e.app).jobs() == ()
        e.press('run')
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
        e.finish()
        assert len(AssistantService(e.app).jobs()) == 1
        assert [row.name for row in e.app.workspaces()] == ['Reviewed library']
        assert len(e.calls) == 1
    native_handlers.show(scenario)


@pytest.mark.parametrize('field', ['instruction', 'input', 'output', 'full_backup',
                                   'budget', 'file_budget', 'deadline', 'scope'])
def test_changed_inputs_discard_late_response_without_relying_on_events(native_handlers, field):
    def scenario(e):
        e.press('model')
        e.executor.complete()
        if field == 'scope':
            e.controls[field].SetSelection(-1)
        else:
            e.controls[field].ChangeValue(True if field == 'full_backup' else 'changed')
        e.drain()
        assert not e.controls['run'].enabled
        assert 'discarded' in e.controls['review'].GetValue()
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
    native_handlers.show(scenario)


def test_edit_then_restore_original_still_cancels_the_pending_request(native_handlers):
    def scenario(e):
        e.press('model')
        old = e.controls['instruction'].GetValue()
        e.controls['instruction'].ChangeValue('Edited')
        e.invalidate()
        e.controls['instruction'].ChangeValue(old)
        e.invalidate()
        e.finish()
        assert not e.calls and not e.controls['run'].enabled
        assert 'cancelled' in e.controls['review'].GetValue()
    native_handlers.show(scenario)


def test_changed_goal_during_native_confirmation_never_reaches_worker(native_handlers):
    def scenario(e):
        e.on_confirmation = lambda: e.controls['instruction'].ChangeValue('Changed while the question was open')
        e.press('model')
        assert not e.executor.pending and not e.calls
        assert 'changed before' in e.controls['review'].GetValue()
    native_handlers.show(scenario)


def test_saved_profile_change_before_dispatch_never_contacts_stale_model(native_handlers):
    def scenario(e):
        e.press('model')
        e.store.save(replace(e.profile, model='changed-model'))
        e.finish()
        assert not e.calls and not e.controls['run'].enabled
        assert 'profile changed' in e.controls['review'].GetValue()
    native_handlers.show(scenario)


def test_changed_library_discards_a_completed_proposal(native_handlers, tmp_path):
    def scenario(e):
        e.press('model')
        e.executor.complete()
        other = LibraryApp(tmp_path / 'other-library')
        e.frame.library = other
        e.drain()
        e.press('run')
        assert 'discarded' in e.controls['review'].GetValue()
        assert e.app.workspaces() == other.workspaces() == ()
        assert not e.controls['run'].enabled
    native_handlers.show(scenario)


def test_silent_change_of_reviewed_budget_cannot_submit_a_job(native_handlers):
    def scenario(e):
        e.controls['instruction'].ChangeValue('Create library "Reviewed library"')
        e.press('preview')
        e.finish()
        assert e.controls['run'].enabled
        e.controls['budget'].ChangeValue('2048')
        e.press('run')
        assert not e.executor.pending and not e.controls['run'].enabled
        assert 'reviewed goal or scope changed' in e.controls['review'].GetValue()
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
    native_handlers.show(scenario)


@pytest.mark.parametrize('cancelled', [False, True])
def test_voice_inventory_stays_off_event_thread_and_cannot_publish_after_cancel(
        native_handlers, tmp_path, monkeypatch, cancelled):
    from carr_library import runtime_settings
    from carr_library.audio.engines import Voice, VoiceRegistry
    e = native_handlers
    discoveries = []
    class Engine:
        id = 'fixture'
        def voices(self, *, cancelled):
            discoveries.append(True)
            return (Voice('fixture:voice', 'Synthetic voice', ('uk',), 'fixture'),)
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry',
                        lambda *args, **kwargs: VoiceRegistry([Engine()]))
    output = tmp_path / 'audio-output'
    output.mkdir()
    def scenario(e):
        e.controls['output'].ChangeValue(str(output))
        e.controls['instruction'].ChangeValue('Produce audio: Explicit synthetic narration.')
        e.press('preview')
        assert not discoveries and not e.choices
        if cancelled:
            e.press('pause')
        e.finish()
        if not cancelled:
            assert not e.controls['run'].enabled and len(e.executor.pending) == 1
            e.finish()
        # One displayed inventory and one independent selected-voice admission.
        assert discoveries == ([] if cancelled else [True, True])
        assert bool(e.choices) is (not cancelled)
        assert e.controls['run'].enabled is (not cancelled)
        assert AssistantService(e.app).jobs() == ()
    e.show(scenario)


@pytest.mark.parametrize('fresh_languages,admitted', [
    (('en', 'uk'), True),
    (('uk', 'en'), True),
    (('en',), False),
    ((), False),
])
def test_voice_picker_binds_displayed_language_before_refresh(
        native_handlers, tmp_path, monkeypatch, fresh_languages, admitted):
    from carr_library import runtime_settings
    from carr_library.audio.engines import Voice, VoiceRegistry
    e = native_handlers
    reads = []
    class Engine:
        id = 'fixture'
        def voices(self, *, cancelled):
            assert e.executor.in_worker
            languages = ('uk', 'en') if not reads else fresh_languages
            reads.append(languages)
            return (Voice('fixture:voice', 'Synthetic voice', languages, 'fixture'),) if languages else ()
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry',
                        lambda *args, **kwargs: VoiceRegistry([Engine()]))
    output = tmp_path / 'audio-output'
    output.mkdir()
    def scenario(e):
        e.controls['output'].ChangeValue(str(output))
        e.controls['instruction'].ChangeValue('Produce audio: Explicit synthetic narration.')
        e.press('preview')
        assert not reads
        e.finish()
        assert reads == [('uk', 'en')]
        assert not e.controls['run'].enabled
        e.finish()
        assert reads == [('uk', 'en'), fresh_languages]
        assert e.controls['run'].enabled is admitted
        if admitted:
            assert '"language": "uk"' in e.controls['review'].GetValue()
        assert AssistantService(e.app).jobs() == ()
        assert not list(output.iterdir())
    e.show(scenario)


def test_close_discards_queued_model_result_and_remains_idempotent(native_handlers):
    before = []
    def scenario(e):
        e.press('model')
        e.executor.complete()
        before.append(e.controls['review'].GetValue())
        e.press('close')
        e.press('close')
    e = native_handlers.show(scenario)
    e.drain()
    assert e.controls['review'].value == before[0]
    assert e.executor.shutdowns == [{'wait': False, 'cancel_futures': True}]
    assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()


def test_cancel_after_run_click_before_dispatch_never_submits(native_handlers):
    def scenario(e):
        e.controls['instruction'].ChangeValue('Create library "Not submitted"')
        e.press('preview')
        e.finish()
        e.press('run')
        assert len(e.executor.pending) == 1 and AssistantService(e.app).jobs() == ()
        e.press('pause')
        e.finish()
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
        assert 'before submitting' in e.controls['review'].GetValue()
    native_handlers.show(scenario)



@pytest.mark.parametrize('language', ['en', 'uk'])
def test_interface_language_keeps_exact_reviewed_json_and_explicit_run(native_handlers, language):
    e = native_handlers
    e.frame.ui_language = language
    literal = "Library {literal} & Україна"
    draft = json.dumps({'schema': 'carr-assistant-plan/1',
                        'steps': [{'tool': 'library.create', 'arguments': {'name': literal}}]},
                       ensure_ascii=False)
    def scenario(e):
        assert e.dialog.ui_language == language
        assert e.controls['instruction'].GetValue() == (
            'List libraries' if language == 'en' else 'Покажи бібліотеки')
        assert e.controls['preview'].name == (
            'Preview plan' if language == 'en' else 'Переглянути план')
        assert e.controls['run'].name == (
            'Run / resume' if language == 'en' else 'Виконати / продовжити')
        assert not e.controls['run'].enabled
        e.controls['instruction'].ChangeValue(draft)
        e.press('preview')
        assert not e.controls['run'].enabled and not e.calls
        e.finish()
        shown = e.controls['review'].GetValue()
        assert shown.startswith('LOCAL ONLY' if language == 'en' else 'ЛИШЕ ЛОКАЛЬНО')
        reviewed, _ = json.JSONDecoder().raw_decode(shown[shown.index('{'):])
        assert reviewed['steps'] == json.loads(draft)['steps']
        assert e.controls['instruction'].GetValue() == draft
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
        e.press('run')
        assert e.app.workspaces() == ()
        e.finish()
        assert [row.name for row in e.app.workspaces()] == [literal]
        assert len(AssistantService(e.app).jobs()) == 1 and not e.calls
    e.show(scenario)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_model_confirmation_keeps_literals_and_refusal_boundary(native_handlers, language):
    e = native_handlers
    e.frame.ui_language = language
    e.approve = False
    original_dialog = e.wx.MessageDialog
    confirmations = []
    def confirmation(parent, message, title, *args, **kwargs):
        row = {'message': message, 'title': title}
        confirmations.append(row)
        dialog = original_dialog(parent, message, title, *args, **kwargs)
        dialog.SetYesNoLabels = lambda yes, no: row.update(yes=yes, no=no)
        return dialog
    e.wx.MessageDialog = confirmation
    literal = 'Мій дослівний {goal} & original'
    def scenario(e):
        e.controls['instruction'].ChangeValue(literal)
        # Nested dialogs keep the language captured by this open assistant.
        e.frame.ui_language = 'uk' if language == 'en' else 'en'
        e.press('model')
        assert len(confirmations) == 1
        row = confirmations[0]
        assert row['title'] == (
            'Request a local proposal' if language == 'en' else 'Запитати локальну пропозицію')
        assert row['yes'] == ('&Yes' if language == 'en' else 'Так (&Y)')
        assert row['no'] == ('&No' if language == 'en' else 'Ні (&N)')
        assert e.profile.endpoint in row['message'] and e.profile.model in row['message']
        assert e.controls['instruction'].GetValue() == literal
        assert not e.executor.pending and not e.calls and not e.controls['run'].enabled
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
    e.show(scenario)



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('message', ['failed', '&Close', 'Plan preview cancelled.'])
def test_backend_error_equal_to_caption_key_remains_literal(native_handlers, monkeypatch, language, message):
    e = native_handlers
    e.frame.ui_language = language
    failure = ValueError(message)
    def preview(self, *args, **kwargs):
        raise failure
    monkeypatch.setattr(AssistantService, 'preview', preview)
    def scenario(e):
        e.press('preview')
        e.finish()
        assert e.controls['review'].GetValue() == message
        assert not e.controls['run'].enabled and not e.calls
        assert AssistantService(e.app).jobs() == () and e.app.workspaces() == ()
    e.show(scenario)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('message', ['failed', '&Close'])
def test_result_message_remains_literal_with_localized_typed_status(native_handlers, monkeypatch, language, message):
    e = native_handlers
    e.frame.ui_language = language
    resume = AssistantService.resume
    def with_message(self, *args, **kwargs):
        return replace(resume(self, *args, **kwargs), message=message)
    monkeypatch.setattr(AssistantService, 'resume', with_message)
    def scenario(e):
        e.press('preview')
        e.finish()
        e.press('run')
        e.finish()
        shown = e.controls['review'].GetValue()
        assert shown.startswith('complete:' if language == 'en' else 'завершено:')
        assert shown.endswith('\n' + message)
        assert len(AssistantService(e.app).jobs()) == 1 and not e.calls
    e.show(scenario)
