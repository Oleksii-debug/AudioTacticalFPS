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
        self.children, self.focused = [], False
        self.title, self.style = kwargs.get('title', ''), kwargs.get('style', 0)
        if isinstance(parent, Widget):
            parent.children.append(self)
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
        self.focused = True
    def Bind(self, event, callback, **kwargs): self.bindings[event] = callback
    def SetSizer(self, sizer): pass
    def SetSizerAndFit(self, sizer): self.fitted = True
    def SetEscapeId(self, code): self.escape_id = code
    def GetId(self): return id(self)
    def CreateStdDialogButtonSizer(self, buttons):
        self.standard_buttons = buttons
        return Sizer()
    def Wrap(self, width): self.wrap_width = width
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
                        approve=True, executor=ControlledExecutor(),
                        settings_scenario=None, settings_windows=[], settings_errors=[])
    e.frame = SimpleNamespace(library=app, active=None)
    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL', 'LEFT', 'TOP',
        'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY', 'EVT_BUTTON', 'EVT_TEXT', 'EVT_CHOICE',
        'EVT_CHECKBOX', 'EVT_CLOSE', 'ID_OK', 'ID_CLOSE', 'ID_YES', 'ID_NO', 'YES_NO',
        'NO_DEFAULT', 'ICON_QUESTION', 'RIGHT', 'OK', 'CANCEL', 'ID_CANCEL', 'ICON_ERROR')
    wx = SimpleNamespace(**{name: index + 1 for index, name in enumerate(constants)})
    e.wx = wx
    def drain():
        while e.queue:
            callback, args = e.queue.pop(0)
            callback(*args)
    e.drain = drain
    class Dialog(Widget):
        def ShowModal(self):
            if self.title in ('Audio draft settings', 'Параметри аудіочернетки'):
                assert e.settings_scenario is not None
                e.settings_windows.append(self)
                return e.settings_scenario(self)
            self.modal = True
            e.dialog = self
            e.drain()
            e.scenario(e)
            self.modal = False
            return wx.ID_CLOSE
        def Destroy(self):
            super().Destroy()
            for child in self.children:
                child.destroyed = True
            if self is e.dialog:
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
    def message_box(message, title, **kwargs):
        e.settings_errors.append((message, title))
        return wx.ID_OK
    wx.MessageBox = message_box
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
        document = getattr(e, 'model_document', {
            'schema': 'carr-assistant-plan/1', 'summary': 'Synthetic proposal, no model quality claim',
            'steps': [{'tool': 'library.create', 'arguments': {'name': 'Reviewed library'}}]})
        return json.dumps({'choices': [{'message': {'content': json.dumps(document)}}]}).encode('utf-8')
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
        assert e.controls['review'].GetValue() == 'The goal or selected scope changed before the proposal was sent.'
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


@pytest.mark.parametrize('route', ['close_button', 'escape_binding'])
def test_close_discards_queued_model_result_and_remains_idempotent(native_handlers, route):
    before = []
    def scenario(e):
        e.press('model')
        e.executor.complete()
        before.append(e.controls['review'].GetValue())
        if route == 'escape_binding':
            target, = (child for child in e.dialog.children if child.GetId() == e.dialog.escape_id)
            assert target is e.controls['close']
            close = lambda: target.bindings[e.wx.EVT_BUTTON](None)
        else:
            close = lambda: e.press('close')
        close()
        assert not e.dialog.IsModal()
        close()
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



_AUDIO_SETTING_NAMES = {
    'en': ('Project title', 'Language code, for example uk, sk or en',
           'Audio output format', 'Separate WAV stems'),
    'uk': ('Назва проєкту', 'Код мови, наприклад uk, sk або en',
           'Формат аудіорезультату', 'Окремі доріжки WAV'),
}


def _draft_fields(dialog, language='en'):
    fields = {child.name: child for child in dialog.children if child.name}
    names = _AUDIO_SETTING_NAMES[language]
    assert set(fields) == set(names) | set(_NARRATION_SETTING_NAMES[language])
    return tuple(fields[name] for name in names)


def _audio_document(text='Original literal.'):
    return {'schema': 'carr-assistant-plan/1', 'summary': 'Synthetic editable audio',
            'steps': [{'tool': 'audio.plan',
                       'arguments': {'text': text, 'input_kind': 'narration'}}]}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stems', [None, False])
def test_draft_settings_modal_names_none_and_false(native_handlers, language, stems):
    e = native_handlers
    e.frame.ui_language = language
    def settings(dialog):
        title, code, output, separate = _draft_fields(dialog, language)
        assert dialog.title == ('Параметри аудіочернетки' if language == 'uk' else 'Audio draft settings')
        assert dialog.escape_id == e.wx.ID_CANCEL and dialog.fitted
        assert dialog.standard_buttons == (e.wx.OK | e.wx.CANCEL) and title.focused
        assert [getattr(child, 'wrap_width', None) for child in dialog.children].count(500) == 1
        assert title.GetValue() == code.GetValue() == ''
        assert output.GetSelection() == separate.GetSelection() == 0
        assert output.choices[0] == ('Не вибрано' if language == 'uk' else 'Not selected')
        title.ChangeValue('Тиха сцена 7')
        code.ChangeValue('uk')
        output.SetSelection(output.choices.index('FLAC'))
        separate.SetSelection(0 if stems is None else 2)
        return e.wx.ID_OK
    e.settings_scenario = settings
    def scenario(e):
        before = e.controls['instruction'].GetValue()
        button, summary = e.controls['draft_settings'], e.controls['draft_settings_summary']
        assert button.name == ('Параметри чернетки...' if language == 'uk' else 'Draft settings...')
        assert summary.style == e.wx.TE_READONLY
        assert summary.name == ('Параметри аудіо для наступної пропозиції моделі'
                                if language == 'uk' else 'Audio settings for next model proposal')
        e.press('draft_settings')
        assert e.settings_windows[-1].destroyed and button.focused
        assert 'Тиха сцена 7' in summary.GetValue() and '"uk"' in summary.GetValue()
        assert '"flac"' in summary.GetValue()
        master_only = 'Лише майстер-файл' if language == 'uk' else 'Master only'
        assert (master_only in summary.GetValue()) is (stems is False)
        assert e.controls['instruction'].GetValue() == before
        assert not e.calls and not e.executor.pending and not e.controls['run'].enabled
        assert AssistantService(e.app).jobs() == ()
    e.show(scenario)


@pytest.mark.parametrize('finish', ['cancel', 'clear'])
def test_cancel_preserves_review_but_clear_invalidates_it(native_handlers, finish):
    e = native_handlers
    def select(dialog):
        title, code, output, separate = _draft_fields(dialog)
        title.ChangeValue('Chosen title')
        code.ChangeValue('en')
        separate.SetSelection(1)
        return e.wx.ID_OK
    def clear(dialog):
        title, code, output, separate = _draft_fields(dialog)
        assert title.GetValue() == 'Chosen title' and code.GetValue() == 'en'
        assert separate.GetSelection() == 1
        title.ChangeValue('   ')
        code.ChangeValue('')
        output.SetSelection(0)
        separate.SetSelection(0)
        return e.wx.ID_CANCEL if finish == 'cancel' else e.wx.ID_OK
    def scenario(e):
        e.settings_scenario = select
        e.press('draft_settings')
        summary = e.controls['draft_settings_summary'].GetValue()
        e.controls['instruction'].ChangeValue('Create library "Not submitted"')
        e.press('preview')
        e.finish()
        assert e.controls['run'].enabled
        reviewed = e.controls['review'].GetValue()
        e.settings_scenario = clear
        e.press('draft_settings')
        if finish == 'cancel':
            assert e.controls['run'].enabled
            assert e.controls['review'].GetValue() == reviewed
            assert e.controls['draft_settings_summary'].GetValue() == summary
        else:
            assert not e.controls['run'].enabled
            assert 'No audio settings selected.' in e.controls['draft_settings_summary'].GetValue()
            assert 'existing draft was not changed' in e.controls['review'].GetValue()
        assert not e.calls and not e.executor.pending and AssistantService(e.app).jobs() == ()
    e.show(scenario)


def test_invalid_modal_values_stay_editable_before_any_request(native_handlers):
    e = native_handlers
    visits = []
    def settings(dialog):
        visits.append(dialog)
        title, code, output, separate = _draft_fields(dialog)
        assert title.focused and not dialog.destroyed
        if len(visits) == 1:
            title.ChangeValue('Keep this title')
            output.SetSelection(-1)
        elif len(visits) == 2:
            assert title.GetValue() == 'Keep this title'
            output.SetSelection(0)
            code.ChangeValue('not a language')
        else:
            assert len(visits) == 3 and code.GetValue() == 'not a language'
            code.ChangeValue('sk-SK')
        return e.wx.ID_OK
    e.settings_scenario = settings
    def scenario(e):
        e.press('draft_settings')
        assert len(visits) == 3 and all(dialog is visits[0] for dialog in visits)
        assert visits[0].destroyed and len(e.settings_errors) == 2
        assert 'listed format' in e.settings_errors[0][0]
        assert all(title == 'Invalid audio draft settings' for _, title in e.settings_errors)
        assert 'Keep this title' in e.controls['draft_settings_summary'].GetValue()
        assert '"sk-SK"' in e.controls['draft_settings_summary'].GetValue()
        assert not e.calls and not e.executor.pending and AssistantService(e.app).jobs() == ()
    e.show(scenario)


def test_selected_request_capture_and_manual_preview_keep_distinct_provenance(
        native_handlers, tmp_path, monkeypatch):
    from carr_library.assistant import llm
    e = native_handlers
    e.model_document = _audio_document()
    original_document = json.dumps(e.model_document, sort_keys=True)
    output_dir = tmp_path / 'audio-output'
    output_dir.mkdir()
    requests, proposals = [], []
    original_request, original_propose = llm.local_plan_request, llm.propose_local_plan
    def request(*args, **kwargs):
        requests.append(kwargs.get('audio_selection'))
        return original_request(*args, **kwargs)
    def propose(*args, **kwargs):
        proposals.append(kwargs.get('audio_selection'))
        return original_propose(*args, **kwargs)
    monkeypatch.setattr(llm, 'local_plan_request', request)
    monkeypatch.setattr(llm, 'propose_local_plan', propose)
    def settings(dialog):
        title, code, output, separate = _draft_fields(dialog)
        title.ChangeValue('Request title')
        code.ChangeValue('uk')
        output.SetSelection(output.choices.index('FLAC'))
        separate.SetSelection(2)
        return e.wx.ID_OK
    def next_settings(dialog):
        title, code, output, separate = _draft_fields(dialog)
        title.ChangeValue('Next request title')
        code.ChangeValue('en')
        return e.wx.ID_OK
    def scenario(e):
        e.controls['output'].ChangeValue(str(output_dir))
        e.controls['instruction'].ChangeValue('Read exactly: Original literal.')
        e.settings_scenario = settings
        e.press('draft_settings')
        e.press('model')
        assert not e.controls['draft_settings'].enabled
        opened = len(e.settings_windows)
        e.press('draft_settings')
        assert len(e.settings_windows) == opened
        e.finish()
        assert len(e.calls) == 1 and proposals[0] is requests[0]
        assert proposals[0].to_dict() == {
            'title': 'Request title', 'language': 'uk', 'format': 'flac', 'stems': False}
        request_document = json.loads(e.calls[0][1].text[len(llm.SYSTEM):])
        assert request_document['audio_selection'] == proposals[0].to_dict()
        draft = json.loads(e.controls['instruction'].GetValue())
        assert draft['steps'][0]['arguments'] == {
            'text': 'Original literal.', 'input_kind': 'narration',
            'title': 'Request title', 'language': 'uk', 'format': 'flac', 'stems': False}
        assert json.dumps(e.model_document, sort_keys=True) == original_document
        assert 'Editable draft derived from the model proposal and your choices:' in e.controls['review'].GetValue()
        assert not e.controls['run'].enabled and e.controls['draft_settings'].enabled
        args = draft['steps'][0]['arguments']
        args.update(title='Manual title', language='pl', format='mp3', stems=True)
        edited = json.dumps(draft)
        e.controls['instruction'].ChangeValue(edited)
        e.invalidate()
        e.settings_scenario = next_settings
        e.press('draft_settings')
        assert e.controls['instruction'].GetValue() == edited
        assert 'Next request title' in e.controls['draft_settings_summary'].GetValue()
        e.press('preview')
        e.finish()
        review = e.controls['review'].GetValue()
        assert e.controls['run'].enabled
        assert 'Request title' in review and 'Manual title' in review
        assert '"language": "uk"' in review and '"language": "pl"' in review
        assert '"stems": false' in review and '"stems": true' in review
        assert 'Next request title' not in review and 'does not apply them again' in review
        assert e.controls['instruction'].GetValue() == edited
        assert len(e.calls) == 1 and AssistantService(e.app).jobs() == ()
        assert not list(output_dir.iterdir())
    e.show(scenario)


def test_selection_changed_during_confirmation_cannot_use_old_approval(native_handlers):
    from carr_library.assistant import llm
    e = native_handlers
    def settings(dialog):
        _draft_fields(dialog)[1].ChangeValue('uk')
        return e.wx.ID_OK
    def scenario(e):
        e.settings_scenario = settings
        before = e.controls['draft_settings_summary'].GetValue()
        e.on_confirmation = lambda: e.press('draft_settings')
        e.press('model')
        # A proposal modal now owns its inputs: a nested settings event is
        # refused before it can change the selection covered by consent.
        assert e.settings_windows == []
        assert e.controls['draft_settings_summary'].GetValue() == before
        assert not e.calls and len(e.executor.pending) == 1 and not e.controls['run'].enabled
        e.finish()
        assert len(e.calls) == 1
        sent = json.loads(e.calls[0][1].text[len(llm.SYSTEM):])
        assert 'audio_selection' not in sent
        e.press('preview')
        e.finish()
        assert e.controls['run'].enabled
        e.press('draft_settings')
        assert len(e.settings_windows) == 1
        assert '"uk"' in e.controls['draft_settings_summary'].GetValue()
        assert not e.controls['run'].enabled and not e.executor.pending
        # Once the actual settings edit is admitted, the old approval cannot
        # authorize another request. Declining fresh consent is inert.
        e.on_confirmation = lambda: None
        e.approve = False
        e.press('model')
        assert len(e.calls) == 1 and not e.executor.pending and not e.controls['run'].enabled
        assert AssistantService(e.app).jobs() == ()
    e.show(scenario)


def test_new_request_without_selection_resets_previous_derived_note(native_handlers, tmp_path):
    from carr_library.assistant import llm
    e = native_handlers
    output_dir = tmp_path / 'audio-output'
    output_dir.mkdir()
    def settings(dialog):
        title, code, output, separate = _draft_fields(dialog)
        title.ChangeValue('Earlier selected title')
        code.ChangeValue('uk')
        separate.SetSelection(2)
        return e.wx.ID_OK
    def clear(dialog):
        title, code, output, separate = _draft_fields(dialog)
        title.ChangeValue('')
        code.ChangeValue('')
        output.SetSelection(0)
        separate.SetSelection(0)
        return e.wx.ID_OK
    def scenario(e):
        e.controls['output'].ChangeValue(str(output_dir))
        e.controls['instruction'].ChangeValue('Read exactly: Original literal.')
        e.model_document = _audio_document()
        e.settings_scenario = settings
        e.press('draft_settings')
        e.press('model')
        e.finish()
        assert 'Earlier selected title' in e.controls['review'].GetValue()
        e.settings_scenario = clear
        e.press('draft_settings')
        e.controls['instruction'].ChangeValue('Read exactly: A new literal.')
        e.invalidate()
        e.model_document = _audio_document('A new literal.')
        e.press('model')
        e.finish()
        review = e.controls['review'].GetValue()
        assert 'Editable model draft:' in review and 'Earlier selected title' not in review
        assert 'selected during this request' not in review and len(e.calls) == 2
        assert 'audio_selection' not in json.loads(e.calls[-1][1].text[len(llm.SYSTEM):])
        assert not e.controls['run'].enabled
        e.press('preview')
        e.finish()
        assert e.controls['run'].enabled and 'Earlier selected title' not in e.controls['review'].GetValue()
        assert 'selected during this request' not in e.controls['review'].GetValue()
        assert AssistantService(e.app).jobs() == () and not list(output_dir.iterdir())
    e.show(scenario)


_NARRATION_SETTING_NAMES = {
    'en': ('Use my exact narration text', 'Exact narration text (narration mode)'),
    'uk': ('Використати мій точний текст озвучки', 'Точний текст озвучки (режим озвучки)'),
}


def _narration_fields(dialog, language='en'):
    fields = {child.name: child for child in dialog.children if child.name}
    return tuple(fields[name] for name in _NARRATION_SETTING_NAMES[language])


def _enable_narration(e, checkbox, enabled):
    checkbox.SetValue(enabled)
    checkbox.bindings[e.wx.EVT_CHECKBOX](None)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accept', [False, True])
def test_exact_narration_modal_enable_capture_cancel_and_focus(native_handlers, language, accept):
    e = native_handlers
    e.frame.ui_language = language
    literal = '  First line\r\nДруга\tline\\n\nFinal.\f  '
    def choose(dialog):
        title, _, _, _ = _draft_fields(dialog, language)
        checkbox, content = _narration_fields(dialog, language)
        names = [child.name for child in dialog.children if child.name]
        assert names == [*_AUDIO_SETTING_NAMES[language], *_NARRATION_SETTING_NAMES[language]]
        assert checkbox.label == checkbox.name
        assert not checkbox.GetValue() and not content.enabled and content.GetValue() == ''
        assert content.style == e.wx.TE_MULTILINE and title.focused
        assert dialog.escape_id == e.wx.ID_CANCEL and dialog.fitted
        assert dialog.standard_buttons == (e.wx.OK | e.wx.CANCEL)
        _enable_narration(e, checkbox, True)
        assert content.enabled and content.focused
        content.ChangeValue(literal)
        _enable_narration(e, checkbox, False)
        assert not content.enabled and content.GetValue() == literal
        _enable_narration(e, checkbox, True)
        assert content.enabled and content.GetValue() == literal
        return e.wx.ID_OK if accept else e.wx.ID_CANCEL
    def reopen(dialog):
        _draft_fields(dialog, language)
        checkbox, content = _narration_fields(dialog, language)
        assert checkbox.GetValue() is accept and content.enabled is accept
        assert content.GetValue() == (literal if accept else '')
        _enable_narration(e, checkbox, True)
        content.ChangeValue('Cancelled replacement.')
        return e.wx.ID_CANCEL
    def scenario(e):
        original_goal = e.controls['instruction'].GetValue()
        original_summary = e.controls['draft_settings_summary'].GetValue()
        e.settings_scenario = choose
        e.press('draft_settings')
        summary = e.controls['draft_settings_summary'].GetValue()
        if accept:
            authority = ('Точний авторський текст озвучки' if language == 'uk' else
                         'Exact user-authored narration text')
            mode = 'Режим озвучки' if language == 'uk' else 'Narration mode'
            assert authority in summary and mode in summary and str(len(literal)) in summary
        else:
            assert summary == original_summary
        assert e.controls['draft_settings'].focused and e.settings_windows[-1].destroyed
        e.settings_scenario = reopen
        e.press('draft_settings')
        assert e.controls['draft_settings_summary'].GetValue() == summary
        assert e.controls['instruction'].GetValue() == original_goal
        assert e.controls['draft_settings'].focused and e.settings_windows[-1].destroyed
        assert not e.calls and not e.executor.pending and not e.settings_errors
        assert not e.controls['run'].enabled and AssistantService(e.app).jobs() == ()
    e.show(scenario)


@pytest.mark.parametrize('literal', ['', ' \t\r\n '])
def test_enabled_blank_narration_is_refused_without_clearing_the_control(native_handlers, literal):
    e = native_handlers
    visits = []
    def settings(dialog):
        visits.append(dialog)
        checkbox, content = _narration_fields(dialog)
        if len(visits) == 1:
            _enable_narration(e, checkbox, True)
            content.ChangeValue(literal)
        else:
            assert len(visits) == 2 and dialog is visits[0] and not dialog.destroyed
            assert checkbox.GetValue() is True and content.enabled
            assert content.GetValue() == literal and len(e.settings_errors) == 1
            _enable_narration(e, checkbox, False)
            assert content.GetValue() == literal
        return e.wx.ID_OK
    e.settings_scenario = settings
    def scenario(e):
        e.press('draft_settings')
        assert len(visits) == 2 and visits[0].destroyed
        assert len(e.settings_errors) == 1
        assert e.settings_errors[0][1] == 'Invalid audio draft settings'
        assert 'No audio settings selected.' in e.controls['draft_settings_summary'].GetValue()
        assert not e.calls and not e.executor.pending and not e.controls['run'].enabled
        assert AssistantService(e.app).jobs() == ()
    e.show(scenario)


def test_exact_narration_request_and_manual_preview_keep_request_time_authority(
        native_handlers, tmp_path, monkeypatch):
    from carr_library.assistant import llm
    e = native_handlers
    literal = '  User line.\nАвторський\tтекст\\n  '
    next_literal = 'Only for the next proposal.'
    e.model_document = _audio_document('A different model-authored passage.')
    e.model_document['steps'][0]['arguments']['input_kind'] = 'script'
    original_document = json.dumps(e.model_document, sort_keys=True)
    output = tmp_path / 'audio-output'
    output.mkdir()
    requests, proposals = [], []
    original_request, original_propose = llm.local_plan_request, llm.propose_local_plan
    def request(*args, **kwargs):
        requests.append(kwargs.get('audio_selection'))
        return original_request(*args, **kwargs)
    def propose(*args, **kwargs):
        proposals.append(kwargs.get('audio_selection'))
        return original_propose(*args, **kwargs)
    monkeypatch.setattr(llm, 'local_plan_request', request)
    monkeypatch.setattr(llm, 'propose_local_plan', propose)
    def settings(dialog):
        checkbox, content = _narration_fields(dialog)
        _enable_narration(e, checkbox, True)
        content.ChangeValue(literal)
        return e.wx.ID_OK
    def next_settings(dialog):
        checkbox, content = _narration_fields(dialog)
        assert checkbox.GetValue() and content.GetValue() == literal
        content.ChangeValue(next_literal)
        return e.wx.ID_OK
    def scenario(e):
        e.controls['output'].ChangeValue(str(output))
        e.controls['instruction'].ChangeValue('Make one audio draft from my selected passage.')
        e.settings_scenario = settings
        e.press('draft_settings')
        e.press('model')
        assert not e.controls['draft_settings'].enabled
        e.finish()
        assert len(e.calls) == 1 and proposals[0] is requests[0]
        assert proposals[0].to_dict() == {'narration_text': literal}
        sent = json.loads(e.calls[0][1].text[len(llm.SYSTEM):])
        assert sent['audio_selection'] == {'narration_text': literal}
        draft = json.loads(e.controls['instruction'].GetValue())
        assert draft['steps'][0]['arguments'] == {'text': literal, 'input_kind': 'narration'}
        assert json.dumps(e.model_document, sort_keys=True) == original_document
        review = e.controls['review'].GetValue()
        assert 'Your exact narration text has been applied to the draft in narration mode.' in review
        assert json.dumps(literal, ensure_ascii=False) in review
        assert 'Text-fidelity warning:' not in review
        assert not e.controls['run'].enabled
        draft['steps'][0]['arguments']['text'] = 'Manually edited current text.'
        edited = json.dumps(draft, ensure_ascii=False)
        e.controls['instruction'].ChangeValue(edited)
        e.invalidate()
        e.settings_scenario = next_settings
        e.press('draft_settings')
        assert e.controls['instruction'].GetValue() == edited
        assert 'existing draft was not changed' in e.controls['review'].GetValue()
        e.press('preview')
        e.finish()
        review = e.controls['review'].GetValue()
        assert e.controls['run'].enabled and 'Manually edited current text.' in review
        assert json.dumps(literal, ensure_ascii=False) in review and next_literal not in review
        assert 'You supplied exact text for narration mode during this request.' in review
        assert 'The current text or input mode differs' in review
        assert 'Text-fidelity warning:' not in review
        assert 'preview does not apply them again' in review
        assert e.controls['instruction'].GetValue() == edited and len(e.calls) == 1
        assert proposals[0].to_dict() == {'narration_text': literal}
        assert AssistantService(e.app).jobs() == () and not list(output.iterdir())
    e.show(scenario)


def test_same_length_narration_edit_during_confirmation_invalidates_approval(native_handlers):
    from carr_library.assistant import llm
    e = native_handlers
    previous, changed = 'First selected passage.', 'Other selected passage.'
    assert len(previous) == len(changed)
    def choose(dialog):
        checkbox, content = _narration_fields(dialog)
        _enable_narration(e, checkbox, True)
        content.ChangeValue(previous)
        return e.wx.ID_OK
    def replace(dialog):
        checkbox, content = _narration_fields(dialog)
        assert checkbox.GetValue() and content.GetValue() == previous
        content.ChangeValue(changed)
        return e.wx.ID_OK
    def scenario(e):
        e.model_document = _audio_document()
        e.settings_scenario = choose
        e.press('draft_settings')
        old_summary = e.controls['draft_settings_summary'].GetValue()
        e.settings_scenario = replace
        e.on_confirmation = lambda: e.press('draft_settings')
        e.press('model')
        assert len(e.settings_windows) == 1  # The nested edit was refused.
        assert e.controls['draft_settings_summary'].GetValue() == old_summary
        assert not e.calls and len(e.executor.pending) == 1 and not e.controls['run'].enabled
        e.finish()
        assert len(e.calls) == 1
        sent = json.loads(e.calls[0][1].text[len(llm.SYSTEM):])
        assert sent['audio_selection'] == {'narration_text': previous}
        draft = json.loads(e.controls['instruction'].GetValue())
        assert draft['steps'][0]['arguments']['text'] == previous
        e.press('preview')
        e.finish()
        assert e.controls['run'].enabled
        e.press('draft_settings')
        assert len(e.settings_windows) == 2
        assert e.controls['draft_settings_summary'].GetValue() == old_summary
        assert not e.controls['run'].enabled and not e.executor.pending
        assert json.loads(e.controls['instruction'].GetValue()) == draft
        e.on_confirmation = lambda: None
        e.approve = False
        e.press('model')
        assert len(e.calls) == 1 and not e.executor.pending and not e.controls['run'].enabled
        assert AssistantService(e.app).jobs() == ()
    e.show(scenario)


def test_unchecked_narration_keeps_other_choices_and_uses_model_text_for_new_proposal(
        native_handlers, tmp_path):
    from carr_library.assistant import llm
    e = native_handlers
    literal = 'Previously selected exact narration.'
    model_text = 'A separately generated new passage.'
    output = tmp_path / 'audio-output'
    output.mkdir()
    e.model_document = _audio_document(model_text)
    def choose(dialog):
        _draft_fields(dialog)[0].ChangeValue('Kept project title')
        checkbox, content = _narration_fields(dialog)
        _enable_narration(e, checkbox, True)
        content.ChangeValue(literal)
        return e.wx.ID_OK
    def uncheck(dialog):
        title, _, _, _ = _draft_fields(dialog)
        checkbox, content = _narration_fields(dialog)
        assert title.GetValue() == 'Kept project title' and content.GetValue() == literal
        _enable_narration(e, checkbox, False)
        assert content.GetValue() == literal
        return e.wx.ID_OK
    def scenario(e):
        e.controls['output'].ChangeValue(str(output))
        e.controls['instruction'].ChangeValue('Prepare a single audio draft.')
        e.settings_scenario = choose
        e.press('draft_settings')
        e.press('model')
        e.finish()
        first = json.loads(e.controls['instruction'].GetValue())
        assert first['steps'][0]['arguments']['text'] == literal
        e.settings_scenario = uncheck
        e.press('draft_settings')
        assert 'Kept project title' in e.controls['draft_settings_summary'].GetValue()
        assert 'Exact user-authored narration text' not in e.controls['draft_settings_summary'].GetValue()
        e.controls['instruction'].ChangeValue('Prepare a new audio draft.')
        e.invalidate()
        e.press('model')
        e.finish()
        sent = json.loads(e.calls[-1][1].text[len(llm.SYSTEM):])
        assert sent['audio_selection'] == {'title': 'Kept project title'}
        second = json.loads(e.controls['instruction'].GetValue())
        assert second['steps'][0]['arguments'] == {
            'text': model_text, 'input_kind': 'narration', 'title': 'Kept project title'}
        assert literal not in e.controls['review'].GetValue()
        assert 'narration_text' not in e.controls['review'].GetValue()
        assert len(e.calls) == 2 and not e.controls['run'].enabled
        assert AssistantService(e.app).jobs() == () and not list(output.iterdir())
    e.show(scenario)
