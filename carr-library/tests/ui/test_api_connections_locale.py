"""Construct the complete settings dialog and drive its real event handlers.

Only widget presentation is controlled here. Profile validation, persistence,
task approval and the gateway are production code. Native Windows controls and
model quality remain separate acceptance.
"""
import json
import sys
from threading import Event
from types import ModuleType, SimpleNamespace as N

import pytest

from carr_library.providers import ProviderProfile
from carr_library.ui import api_connections
from carr_library.ui.studio_dialog_language import accessible_caption

NAME = 'Мій {name} & client — Ångström'
MODEL = 'Модель {model} & original'
TEXT = 'Exact {endpoint} & source — Ґрунт.'
DIAGNOSTIC = 'Backend {profile}: literal & Ångström'


@pytest.fixture
def settings(tmp_path, monkeypatch):
    controller_type = api_connections.ConnectionsController
    def open_view(language, inspect, *, profile=None, profiles=(), choices=(), answers=(), approved=False,
                  drain_pending_during_exit=False, files=(), decisions=(), secret=None,
                  stt_response=b'{"text":""}', defer_connections_destroy=False, preference_edits=(), mode=None):
        root = tmp_path / 'library'
        root.mkdir(exist_ok=True)
        class Vault:
            def __init__(self): self.values = {}
            def get(self, reference, binding):
                assert secret is not None, 'Local settings must not read credentials.'
                return self.values[reference, binding]
            def put(self, reference, binding, value):
                assert secret is not None and value == secret, 'Unexpected credential write.'
                self.values[reference, binding] = value
            def delete(self, reference, binding):
                assert secret is not None, 'Local settings must not remove credentials.'
                self.values.pop((reference, binding), None)
        class Transport:
            def __init__(self): self.calls = []
            def post(self, selected, route, body, headers, **options):
                payload = body if route in ('/audio/transcriptions', '/voices/add') else json.loads(body)
                self.calls.append((selected, route, payload, dict(headers)))
                if route == '/audio/transcriptions':
                    return stt_response
                if route == '/voices/add':
                    return b'{"voice_id":"synthetic-voice","requires_verification":true}'
                return b'{"choices":[{"finish_reason":"stop","message":{"content":"Synthetic derivative"}}]}'
        transport = Transport()
        controller = controller_type(root, vault=Vault(), transport=transport)
        for saved in ((*profiles, profile) if profile is not None else profiles):
            controller.store.save(saved, secret=secret if not saved.local else None)
        monkeypatch.setattr(api_connections, 'ConnectionsController', lambda selected: controller)
        wx = ModuleType('wx')
        widgets, forms, questions, queued, jobs, reports = [], [], [], [], [], []
        pending_destructions = []
        remaining_preferences = list(preference_edits)
        remaining_choices, remaining_answers = list(choices), list(answers)
        remaining_files, remaining_decisions = list(files), list(decisions)
        constants = ('VERTICAL', 'HORIZONTAL', 'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY',
            'TE_PASSWORD', 'ID_CLOSE', 'ID_OK', 'ID_CANCEL', 'ID_ANY', 'EVT_BUTTON',
            'EVT_LISTBOX', 'YES', 'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'OK', 'CANCEL',
            'CLOSE', 'FD_SAVE', 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'FD_MULTIPLE', 'EVT_WINDOW_DESTROY',
            'ID_SAVE', 'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER')
        for index, name in enumerate(constants):
            setattr(wx, name, 1 << index)

        class Widget:
            def __init__(self, parent=None, *args, **kwargs):
                self.parent, self.title = parent, kwargs.get('title', '')
                self.label, self.value = kwargs.get('label', ''), kwargs.get('value', '')
                self.identifier = kwargs.get('id', 1000 + len(widgets))
                self.name, self.selection, self.items = '', -1, list(kwargs.get('choices', []))
                self.bindings, self.destroyed = {}, False
                self.added = []
                widgets.append(self)
            def Add(self, *args): self.added.append(args)
            def SetSizer(self, value): pass
            def SetName(self, value): self.name = value
            def SetLabel(self, value): self.label = value
            def SetEscapeId(self, value): self.escape_id = value
            def GetId(self): return self.identifier
            def SetFocus(self): self.focused = True
            def Bind(self, event, callback, id=None): self.bindings[event, id] = callback
            def ChangeValue(self, value): self.value = value
            def SetValue(self, value): self.value = value
            def GetValue(self): return self.value
            def SetItems(self, values): self.items = list(values)
            def SetSelection(self, value): self.selection = value
            def GetSelection(self): return self.selection
            def notify_destroy(self, source=None):
                source = self if source is None else source
                event = N(GetEventObject=lambda: source, GetId=source.GetId,
                          Skip=lambda: None)
                callback = self.bindings.get((wx.EVT_WINDOW_DESTROY, self.identifier))
                if callback is not None:
                    callback(event)
            def finish_destroy(self, source=None):
                self.notify_destroy(source)
                self.destroyed = True
            def Destroy(self):
                if defer_connections_destroy and self.parent is frame:
                    pending_destructions.append(self)
                else:
                    self.finish_destroy()
            def EndModal(self, value): self.modal_result = value
            def FindWindow(self, identifier):
                return next((w for w in widgets if w.parent is self and w.identifier == identifier), None)
            def CreateButtonSizer(self, flags):
                Widget(self, id=wx.ID_CLOSE, label='Close')
                return Widget(self)
            def ShowModal(self):
                if self.title in ('Provider defaults and task modes', 'Типові підключення та режими завдань'):
                    from carr_library.ui.provider_preferences import CAPABILITY_LABELS, UK as PREFERENCE_UK
                    edit = remaining_preferences.pop(0)
                    for capability, index in edit.get('defaults', {}).items():
                        label = CAPABILITY_LABELS[capability]
                        caption = ('Default account: ' + label if language == 'en' else
                                   'Типове підключення: ' + PREFERENCE_UK[label])
                        control = next(w for w in widgets if w.parent is self and w.name == caption)
                        control.SetSelection(index)
                    if 'mode' in edit:
                        caption = 'Default mode for new tasks' if language == 'en' else 'Типовий режим для нових завдань'
                        next(w for w in widgets if w.parent is self and w.name == caption).SetSelection(edit['mode'])
                    button_id = wx.ID_SAVE if edit.get('save', True) else wx.ID_CANCEL
                    self.FindWindow(button_id).bindings[wx.EVT_BUTTON, None](None)
                    return self.modal_result
                if mode is not None:
                    self.task_mode.SetSelection(mode)
                inspect(N(dialog=self, find=find, click=click, controller=controller,
                    transport=transport, forms=forms, questions=questions, frame=frame,
                    queued=queued, wx=wx, widgets=widgets, pending_destructions=pending_destructions,
                    output=tmp_path / 'result.txt'))
                if drain_pending_during_exit:
                    # wxEventLoopManual::DoRun drains pending wx events after
                    # EndModal but before ShowModal returns to its caller.
                    while queued:
                        callback, args, kwargs = queued.pop(0)
                        callback(*args, **kwargs)
                return wx.ID_CLOSE

        class TextEntry(Widget):
            def __init__(self, parent, label, title, value='', **options):
                super().__init__(parent, title=title, value=value)
                forms.append(('text', title, label, value, options))
            def ShowModal(self):
                assert remaining_answers, 'Unexpected extra prompt: ' + self.title
                answer = remaining_answers.pop(0)
                if answer is None:
                    return wx.ID_CANCEL
                self.value = answer
                return wx.ID_OK

        class Choice(Widget):
            def __init__(self, parent, label, title, items):
                super().__init__(parent, title=title)
                self.items = list(items)
                forms.append(('choice', title, label, list(items), {}))
            def ShowModal(self):
                assert remaining_choices, 'Unexpected extra choice: ' + self.title
                answer = remaining_choices.pop(0)
                if answer is None:
                    return wx.ID_CANCEL
                self.selection = answer
                return wx.ID_OK

        class FileDialog(Widget):
            def __init__(self, parent, title, **options):
                super().__init__(parent, title=title)
                forms.append(('file', title, '', '', options))
                self.options = options
            def ShowModal(self):
                if self.options.get('style', 0) & wx.FD_OPEN:
                    assert remaining_files, 'Unexpected input file selection.'
                    selected = remaining_files.pop(0)
                    if selected is None:
                        return wx.ID_CANCEL
                    self.selected_paths = selected if isinstance(selected, tuple) else (selected,)
                else:
                    self.selected_paths = (tmp_path / ('result.json' if self.options.get('defaultFile', '').endswith('.json') else 'result.txt'),)
                return wx.ID_OK
            def GetPath(self): return str(self.selected_paths[0])
            def GetPaths(self): return [str(path) for path in self.selected_paths]

        def find(name):
            matches = [w for w in widgets if w.name == name]
            assert len(matches) == 1, (name, [w.name for w in widgets])
            return matches[0]
        def click(name):
            control = find(name)
            callback = control.bindings.get((wx.EVT_BUTTON, None))
            if callback is None:
                callback = control.parent.bindings[wx.EVT_BUTTON, control.identifier]
            callback(None)
        def question(*args):
            questions.append(args)
            decision = remaining_decisions.pop(0) if remaining_decisions else approved
            return wx.YES if decision else 0
        def run_job(label, operation, *, done):
            jobs.append(label)
            done(operation())
        for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl', 'ListBox', 'Button', 'Choice'):
            setattr(wx, name, Widget)
        wx.StaticText = type('StaticText', (Widget,), {})
        wx.TextEntryDialog, wx.SingleChoiceDialog, wx.FileDialog = TextEntry, Choice, FileDialog
        wx.MessageBox = question
        wx.CallAfter = lambda callback, *args, **kwargs: queued.append((callback, args, kwargs))
        monkeypatch.setitem(sys.modules, 'wx', wx)
        frame = N(library=N(root=root), ui_language=language, cancel_event=Event(),
                  run_job=run_job, report=reports.append, jobs=jobs, reports=reports)
        api_connections.show_api_connections(frame)
        assert all(w.destroyed or w in pending_destructions for w in widgets if w.title)
        return controller, transport, forms, questions
    return open_view


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('provider,index,endpoint,model,extra_choices,extra_answers', [
    ('qwen-local-translation', 5, 'http://127.0.0.1:18089', 'qwen2.5-7b-instruct-q4_k_m', [], []),
    ('libretranslate-local', 6, 'http://127.0.0.1:18090', 'hy-mt3-7b-q8_0-llama-cpu-1', [], []),
    ('libretranslate-local', 4, 'http://127.0.0.1:5000', MODEL, [], [MODEL]),
    ('openai-compatible', 0, 'http://127.0.0.1:8080/v1', MODEL, [0], [MODEL, '']),
])
def test_real_profile_form_localizes_controls_and_keeps_literal_values(
        settings, language, provider, index, endpoint, model, extra_choices, extra_answers):
    def inspect(view):
        assert not view.controller.store.path.exists() and not view.transport.calls
        assert view.dialog.title == ('AI and API connections' if language == 'en' else 'Підключення ШІ та API')
        assert view.dialog.escape_id == view.wx.ID_CLOSE
        view.click('Add profile' if language == 'en' else 'Додати профіль')
        saved, = view.controller.store.profiles()
        assert (saved.name, saved.provider, saved.endpoint, saved.model) == (NAME, provider, endpoint, model)
        assert saved.local and saved.credential_ref is None
        expected_capability = 'llm' if provider == 'openai-compatible' else 'translation'
        assert saved.capabilities == (expected_capability,)
        assert not view.transport.calls and not view.questions and not view.frame.jobs
        if index == 6:
            text_forms = [row for row in view.forms if row[0] == 'text']
            assert len(text_forms) == 2
            assert text_forms[0][3] == (
                'Local English/Ukrainian translator (Hy-MT3)' if language == 'en'
                else 'Локальний перекладач англійської та української (Hy-MT3)')
            assert text_forms[1][3] == 'http://127.0.0.1:18090'
            assert text_forms[1][2] == (
                'Address shown by your local translator' if language == 'en'
                else 'Адреса у вікні локального перекладача')
        assert NAME in view.find('Saved provider accounts' if language == 'en'
                                 else 'Збережені підключення до постачальників').items[0]
        status = view.find('Connection status' if language == 'en' else 'Стан підключення').value
        assert status.startswith('Profile saved.' if language == 'en' else 'Профіль збережено.')
        titles = [row[1] for row in view.forms]
        assert titles[0] == ('Provider adapter' if language == 'en' else 'Адаптер постачальника')
        assert all(title == ('Connection profile' if language == 'en' else 'Профіль підключення')
                   for kind, title, *_ in view.forms if kind == 'text'
                   and title not in ('API key', 'Ключ API'))
        captions = [w.label for w in view.widgets if w.parent is view.dialog
                    and (view.wx.EVT_BUTTON, None) in w.bindings]
        captions.append(view.dialog.FindWindow(view.wx.ID_CLOSE).label)
        keys = [caption.split('&')[1][0].casefold() for caption in captions]
        assert len(keys) == 13 and len(set(keys)) == 13
    settings(language, inspect, choices=[index, *extra_choices],
             answers=[NAME, endpoint, *extra_answers])


@pytest.mark.parametrize('stop,choices,answers', [
    ('adapter', [None], []), ('name', [5], [None]), ('endpoint', [5], [NAME, None]),
])
def test_cancelled_local_form_preserves_existing_profile_bytes(settings, stop, choices, answers):
    original = ProviderProfile('retained', NAME, 'openai-compatible', 'http://127.0.0.1:8080/v1',
                               MODEL, ('llm',), local=True)
    def inspect(view):
        before = view.controller.store.path.read_bytes()
        view.click('Додати профіль')
        assert view.controller.store.path.read_bytes() == before
        assert view.controller.store.profiles() == (original,)
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings('uk', inspect, profile=original, choices=choices, answers=answers)


@pytest.mark.parametrize('approved', [False, True])
def test_localized_task_consent_keeps_source_model_and_budget_exact(settings, approved):
    profile = ProviderProfile('local', NAME, 'openai-compatible', 'http://127.0.0.1:8080/v1',
                              MODEL, ('llm',), local=True)
    def inspect(view):
        view.click('Виконати погоджене завдання')
        assert len(view.questions) == 1
        notice, title, style, _ = view.questions[0]
        assert title == 'Погодити дані завдання й оцінку вартості'
        assert style & view.wx.NO_DEFAULT
        assert NAME in notice and MODEL in notice and profile.endpoint in notice
        assert 'USD 0' in notice and str(view.output) in notice
        text_form = next(row for row in view.forms if row[1] == 'Дані завдання')
        assert text_form[4]['style'] & view.wx.TE_MULTILINE
        if approved:
            selected, route, body, headers = view.transport.calls[0]
            assert selected == profile and not headers
            assert body['model'] == MODEL and body['messages'][-1]['content'] == TEXT
            assert view.output.read_text() == 'Synthetic derivative'
            assert view.frame.jobs == ['Виконання погодженого завдання постачальника']
            assert str(view.output) in view.frame.reports[0]
        else:
            assert not view.transport.calls and not view.frame.jobs and not view.output.exists()
    settings('uk', inspect, profile=profile, choices=[0], answers=[TEXT, '0'], approved=approved)


def test_unknown_diagnostic_remains_literal(settings, monkeypatch):
    def inspect(view):
        def refuse(*args, **kwargs):
            raise RuntimeError(DIAGNOSTIC)
        monkeypatch.setattr(view.controller.store, 'save', refuse)
        view.click('Додати профіль')
        assert view.find('Стан підключення').value == DIAGNOSTIC
        assert not view.controller.store.path.exists() and not view.transport.calls
    settings('uk', inspect, choices=[5], answers=[NAME, 'http://127.0.0.1:18089'])


@pytest.mark.parametrize('selected_kind', ['local', 'remote'])
def test_settings_handoff_preserves_exact_selected_translation_profile(
        settings, monkeypatch, selected_kind):
    from carr_library.ui import translation_dialog
    handed, views = [], []
    monkeypatch.setattr(translation_dialog, 'show_translation',
                        lambda frame, **kwargs: handed.append((frame, kwargs)))
    local = ProviderProfile('qwen', NAME, 'qwen-local-translation', 'http://127.0.0.1:18089',
                            'qwen2.5-7b-instruct-q4_k_m', ('translation',), local=True)
    remote = ProviderProfile('google', 'Remote account', 'google-translation-v2',
        'https://translation.googleapis.com/language/translate/v2', 'nmt', ('translation',))
    first, selected = (remote, local) if selected_kind == 'local' else (local, remote)
    def inspect(view):
        views.append(view)
        view.controller.store.save(selected)
        view.dialog.refresh()
        view.dialog.profiles.SetSelection(1)
        assert view.dialog.selected() == selected
        view.click('Виконати погоджене завдання')
        assert view.dialog.modal_result == view.wx.ID_OK
        assert not view.queued and not handed
        assert not view.transport.calls and not view.forms and not view.questions
        assert view.controller.store.profiles() == (first, selected)
    settings('uk', inspect, profile=first)
    view, = views
    assert view.dialog.destroyed and len(view.queued) == 1
    callback, args, kwargs = view.queued[0]
    callback(*args, **kwargs)
    assert handed == [(view.frame, {'initial_profile': selected, 'initial_mode': 'LOCAL_ONLY'})]
    assert not view.transport.calls and not view.frame.reports


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_settings_handoff_keeps_nonfirst_translation_connection_after_modal_close(settings, monkeypatch, language):
    from carr_library.ui import translation_dialog
    from carr_library.providers import GOOGLE_TRANSLATION_ENDPOINT
    handed, views = [], []
    monkeypatch.setattr(translation_dialog, 'show_translation',
                        lambda frame, **options: handed.append((frame, options)))
    first = ProviderProfile('remote', 'Disconnected remote account', 'google-translation-v2',
                            GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',))
    profile = ProviderProfile('qwen', NAME, 'qwen-local-translation', 'http://127.0.0.1:18089',
                              'qwen2.5-7b-instruct-q4_k_m', ('translation',), local=True)
    def inspect(view):
        views.append(view)
        view.find('Saved provider accounts' if language == 'en'
                  else 'Збережені підключення до постачальників').SetSelection(1)
        view.click('Run a reviewed task' if language == 'en' else 'Виконати погоджене завдання')
        assert view.dialog.modal_result == view.wx.ID_OK
        assert not view.queued and not handed
        assert not view.transport.calls and not view.forms and not view.questions
    settings(language, inspect, profiles=(first, profile))
    view, = views
    assert view.dialog.destroyed and len(view.queued) == 1
    # Unrelated profile changes do not discard the exact selected connection.
    view.controller.store.save(ProviderProfile('another', 'Another local model',
        'openai-compatible', 'http://127.0.0.1:18091/v1', 'another', ('llm',), local=True))
    callback, args, kwargs = view.queued[0]
    callback(*args, **kwargs)
    assert handed == [(view.frame, {'initial_profile': profile, 'initial_mode': 'LOCAL_ONLY'})]
    assert not view.transport.calls and not view.frame.reports


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_translation_handoff_cannot_reenter_the_exiting_connections_modal(settings, monkeypatch, language):
    from carr_library.ui import translation_dialog
    views, handed = [], []
    profile = ProviderProfile('chosen', NAME, 'libretranslate-local', 'http://127.0.0.1:18089',
                              MODEL, ('translation',), local=True)
    def observe(frame, **options):
        handed.append((frame, options, views[0].dialog.destroyed))
    monkeypatch.setattr(translation_dialog, 'show_translation', observe)
    def inspect(view):
        views.append(view)
        view.click('Run a reviewed task' if language == 'en' else 'Виконати погоджене завдання')
        assert view.dialog.modal_result == view.wx.ID_OK
    settings(language, inspect, profile=profile, drain_pending_during_exit=True)
    view, = views
    assert not handed, 'Translation opened while the previous modal was still being unwound.'
    assert view.dialog.destroyed and len(view.queued) == 1
    callback, args, kwargs = view.queued[0]
    callback(*args, **kwargs)
    assert handed == [(view.frame, {'initial_profile': profile, 'initial_mode': 'LOCAL_ONLY'}, True)]
    assert not view.transport.calls and not view.frame.jobs and not view.frame.reports


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('change', ['endpoint', 'model', 'name', 'removed', 'library', 'same-root-library', 'closing'])
def test_deferred_translation_handoff_refuses_stale_selection(settings, monkeypatch, language, change):
    from dataclasses import replace
    from carr_library.ui import translation_dialog
    handed, views = [], []
    monkeypatch.setattr(translation_dialog, 'show_translation',
                        lambda *args, **options: handed.append((args, options)))
    profile = ProviderProfile('chosen', NAME, 'libretranslate-local', 'http://127.0.0.1:18089',
                              MODEL, ('translation',), local=True)
    def inspect(view):
        views.append(view)
        view.click('Run a reviewed task' if language == 'en' else 'Виконати погоджене завдання')
    settings(language, inspect, profile=profile)
    view, = views
    assert view.dialog.destroyed
    if change == 'removed':
        view.controller.store.remove(profile.id)
    elif change in ('endpoint', 'model', 'name'):
        values = {'endpoint': 'http://127.0.0.1:18090', 'model': 'different', 'name': 'Renamed'}
        view.controller.store.save(replace(profile, **{change: values[change]}))
    elif change == 'library':
        view.frame.library.root = view.controller.root.parent / 'other-library'
    elif change == 'same-root-library':
        view.frame.library = N(root=view.controller.root)
    else:
        view.frame._closing = True
    before = view.controller.store.path.read_bytes()
    callback, args, kwargs = view.queued[0]
    callback(*args, **kwargs)
    assert not handed and not view.transport.calls
    assert view.controller.store.path.read_bytes() == before
    if change == 'closing':
        assert not view.frame.reports
    elif change in ('library', 'same-root-library'):
        assert view.frame.reports == [
            'The selected library changed. Reopen translation before reviewing a request.' if language == 'en'
            else 'Вибрана бібліотека змінилася. Знову відкрийте переклад перед переглядом запиту.']
    else:
        assert view.frame.reports == [
            'The selected translation connection changed or was removed. Reopen AI/API connections and select it again.'
            if language == 'en' else
            'Вибране підключення перекладу змінено або видалено. Знову відкрийте підключення ШІ та API й виберіть його.']


def test_caption_templates_preserve_all_dynamic_fields():
    from string import Formatter
    from carr_library.ui.api_connection_labels import UK
    fields = lambda text: {field for _, field, _, _ in Formatter().parse(text) if field is not None}
    for original, translated in UK.items():
        assert fields(original) == fields(translated), original


@pytest.mark.parametrize('language,list_label,warning,close', [
    ('en', 'Saved provider accounts',
     'Profiles do not approve requests. Choose and review the mode for each task.', 'Close'),
    ('uk', 'Збережені підключення до постачальників',
     'Профілі не дозволяють запити. Виберіть і перевірте режим для кожного завдання.', 'Закрити'),
])
def test_profile_list_has_its_own_preceding_visible_label(
        settings, language, list_label, warning, close):
    """Execute the real constructor; native UIA/MSAA remains a separate gate."""
    profile = ProviderProfile('hymt', NAME, 'libretranslate-local',
        'http://127.0.0.1:18090', 'hy-mt3-7b-q8_0-llama-cpu-1', ('translation',), local=True)
    def inspect(view):
        profiles = view.find(list_label)
        assert profiles is view.dialog.profiles
        siblings = [widget for widget in view.widgets if widget.parent is view.dialog]
        index = siblings.index(profiles)
        assert index >= 2
        label, notice = siblings[index - 1], siblings[index - 2]
        assert isinstance(label, view.wx.StaticText) and label.label == list_label
        assert isinstance(notice, view.wx.StaticText) and notice.label == warning
        layout = [row[0] for row in view.dialog.layout.added]
        position = layout.index(profiles)
        assert layout[position - 2:position] == [notice, label]
        assert view.controller.store.profiles() == (profile,)
        before = view.controller.store.path.read_bytes()
        view.click(close)
        assert view.dialog.modal_result == view.wx.ID_CLOSE
        assert view.controller.store.path.read_bytes() == before
        assert not view.transport.calls and not view.questions and not view.frame.jobs
        assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('was_hymt,select_hymt', [
    (False, False), (False, True), (True, False), (True, True),
])
def test_local_runtime_edit_defaults_match_selected_runtime(
        settings, language, was_hymt, select_hymt):
    from carr_library.providers import HYMT_CONTEXT_MODEL

    previous = ProviderProfile(
        'retained', NAME, 'libretranslate-local', 'http://127.0.0.1:19091',
        HYMT_CONTEXT_MODEL if was_hymt else MODEL, ('translation',), local=True)
    same_runtime = was_hymt == select_hymt
    endpoint_default = (previous.endpoint if same_runtime else
                        'http://127.0.0.1:18090' if select_hymt else
                        'http://127.0.0.1:5000')
    model_default = previous.model if same_runtime else ''
    final_model = HYMT_CONTEXT_MODEL if select_hymt else MODEL

    def inspect(view):
        view.click('Edit profile' if language == 'en' else 'Змінити профіль')
        forms = [row for row in view.forms if row[0] == 'text']
        assert len(forms) == (2 if select_hymt else 3)
        assert forms[0][3] == NAME
        assert forms[1][3] == endpoint_default
        if not select_hymt:
            assert forms[2][3] == model_default
        saved, = view.controller.store.profiles()
        assert (saved.id, saved.name, saved.endpoint, saved.model) == (
            previous.id, NAME, endpoint_default, final_model)
        assert saved.local and saved.credential_ref is None
        assert saved.capabilities == ('translation',)
        assert not view.transport.calls and not view.questions and not view.frame.jobs

    settings(language, inspect, profile=previous,
             choices=[6 if select_hymt else 4],
             answers=[NAME, endpoint_default] + ([] if select_hymt else [MODEL]))


def action(language, source):
    from carr_library.ui.api_connection_labels import UK
    return accessible_caption({**UK, **api_connections.PREFERENCE_UK}.get(source, source) if language == 'uk' else source)


def select_account(view, profile_id):
    index = next(i for i, profile in enumerate(view.dialog.rows) if profile.id == profile_id)
    view.dialog.profiles.SetSelection(index)
    view.dialog.profiles.bindings[view.wx.EVT_LISTBOX, None](None)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_saved_default_reopens_and_actual_task_override_preserves_it(settings, language):
    first = ProviderProfile('first', 'First account', 'openai-compatible',
                            'http://127.0.0.1:19091/v1', 'first-model', ('llm',), local=True)
    second = ProviderProfile('second', 'Default account', 'openai-compatible',
                             'http://127.0.0.1:19092/v1', 'default-model', ('llm',), local=True)
    saved = []
    def set_default(view):
        select_account(view, second.id)
        view.click(action(language, 'Capability &defaults'))
        assert view.dialog.selected() == second
        assert view.controller.preferences.get_default('llm') == second
        saved.append(view.controller.preferences.path.read_bytes())
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, set_default, profiles=(first, second), preference_edits=[{'defaults': {'llm': 2}}])
    def override(view):
        assert view.dialog.selected() == second and view.dialog.task_override is None
        assert second.name in view.dialog.status.GetValue()
        select_account(view, first.id)
        assert view.dialog.task_override == first
        assert view.controller.preferences.path.read_bytes() == saved[0]
        view.click(action(language, 'Run a re&viewed task'))
        assert len(view.transport.calls) == 1 and view.transport.calls[0][0] == first
        assert view.transport.calls[0][2]['model'] == first.model
        assert view.controller.preferences.path.read_bytes() == saved[0]
    settings(language, override, choices=[0], answers=[TEXT, '0'], approved=True)
    def reopen(view):
        assert view.dialog.selected() == second and view.dialog.task_override is None
        assert view.controller.preferences.path.read_bytes() == saved[0]
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, reopen)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('change', ['removed', 'model'])
def test_stale_default_never_selects_another_account_and_can_be_cleared(settings, language, change):
    from dataclasses import replace
    first = ProviderProfile('first', 'Default account', 'openai-compatible',
                            'http://127.0.0.1:19091/v1', MODEL, ('llm',), local=True)
    second = replace(first, id='second', name='Explicit alternative')
    captured = []
    def save(view):
        view.click(action(language, 'Capability &defaults'))
        captured.append(view.controller)
    settings(language, save, profiles=(first, second), preference_edits=[{'defaults': {'llm': 1}}])
    controller, = captured
    before = controller.preferences.path.read_bytes()
    if change == 'removed':
        controller.store.remove(first.id)
    else:
        controller.store.save(replace(first, model='changed-after-saving'))
    def inspect(view):
        assert view.dialog.profiles.GetSelection() == -1
        refusal = view.dialog.status.GetValue()
        assert ('no fallback' if language == 'en' else 'автоматично не обирався') in refusal
        view.click(action(language, 'Run a re&viewed task'))
        assert view.dialog.status.GetValue() == refusal
        assert not view.forms and not view.questions and not view.transport.calls
        view.click(action(language, 'Run a default ta&sk'))
        assert view.dialog.profiles.GetSelection() == -1
        assert view.dialog.status.GetValue() == refusal
        select_account(view, second.id)
        view.click(action(language, 'Run a re&viewed task'))
        assert second.name in view.questions[0][0]
        assert view.controller.preferences.path.read_bytes() == before
        assert not view.transport.calls and not view.output.exists()
        view.click(action(language, 'Capability &defaults'))
        assert view.controller.preferences.effective()['defaults'] == {}
        assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, choices=[0, 0], answers=[TEXT, '0'], approved=False,
             preference_edits=[{'defaults': {'llm': 0}}])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
def test_explicit_connection_test_discloses_fixed_data_charge_and_refusal(settings, language, approved):
    profile = ProviderProfile('test', NAME, 'openai-compatible',
                              'http://127.0.0.1:19091/v1', MODEL, ('llm',), local=True)
    def inspect(view):
        view.click(action(language, 'Test co&nnection'))
        notice, title, style, _ = view.questions[0]
        assert style & view.wx.NO_DEFAULT
        assert api_connections.TEST_TEXT in notice and 'USD 0' in notice
        assert profile.name in notice and profile.endpoint in notice and profile.model in notice
        assert ('may incur a charge' if language == 'en' else 'може бути платною') in notice
        assert not any(row[1] in ('Task data', 'Дані завдання') for row in view.forms)
        assert not view.controller.preferences.path.exists()
        if approved:
            assert len(view.transport.calls) == 1
            assert view.transport.calls[0][2]['messages'][-1]['content'] == api_connections.TEST_TEXT
            assert view.output.read_text() == 'Synthetic derivative'
            assert view.frame.jobs == ['Running approved connection test' if language == 'en'
                                       else 'Виконання погодженої перевірки підключення']
        else:
            assert not view.transport.calls and not view.output.exists() and not view.frame.jobs
            assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile, choices=[0], answers=['0'], approved=approved)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index,capability', [(7, 'transcription'), (9, 'ocr')])
def test_optional_file_adapter_profile_form_is_explicit_and_offline(settings, language, index, capability):
    def inspect(view):
        view.click(action(language, '&Add profile'))
        profile, = view.controller.store.profiles()
        assert profile.provider == 'openai-compatible' and profile.capabilities == (capability,)
        assert profile.local and profile.credential_ref is None
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, inspect, choices=[index, 0], answers=[NAME, 'http://127.0.0.1:19091/v1', MODEL, ''])


def write_wave(path):
    import wave
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\0\0' * 1600)
    return path.read_bytes()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved,transcript', [(False, ''), (True, ''), (True, 'Exact spoken words.')])
def test_selected_audio_uses_canonical_rights_review_and_retains_json(settings, tmp_path, language, approved, transcript):
    audio = tmp_path / 'private-original-name.wav'
    raw = write_wave(audio)
    profile = ProviderProfile('speech', NAME, 'openai-compatible',
                              'http://127.0.0.1:19091/v1', MODEL, ('transcription',), local=True)
    def inspect(view):
        view.click(action(language, 'Test co&nnection'))
        assert len(view.questions) == 3
        assert all(question[2] & view.wx.NO_DEFAULT for question in view.questions)
        assert ('may incur a charge' if language == 'en' else 'може бути платною') in view.questions[0][0]
        notice = view.questions[2][0]
        assert audio.name in notice and str(len(raw)) in notice
        assert profile.name in notice and profile.endpoint in notice
        assert not any(row[1] in ('Task data', 'Дані завдання') for row in view.forms)
        output = tmp_path / 'result.json'
        if approved:
            assert len(view.transport.calls) == 1
            selected, route, body, headers = view.transport.calls[0]
            assert selected == profile and route == '/audio/transcriptions'
            assert raw in body and audio.name.encode() not in body and str(audio).encode() not in body
            assert json.loads(output.read_bytes())['text'] == transcript
            assert ('without recognizing speech' in view.frame.reports[0]
                    or 'не розпізнав мовлення' in view.frame.reports[0]) == (not transcript)
        else:
            assert not view.transport.calls and not output.exists()
            assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile, choices=[0], answers=['', '0'], files=[audio],
             decisions=[True, True, approved], stt_response=json.dumps({'text': transcript}).encode())


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
def test_selected_image_consent_and_unverified_result(settings, tmp_path, language, approved):
    from hashlib import sha256
    from PIL import Image
    image = tmp_path / 'private-image.png'
    Image.new('RGB', (2, 2), 'white').save(image)
    raw = image.read_bytes()
    profile = ProviderProfile('ocr', NAME, 'openai-compatible',
                              'http://127.0.0.1:19091/v1', MODEL, ('ocr',), local=True)
    def inspect(view):
        view.click(action(language, 'Run a re&viewed task'))
        notice, title, style, _ = view.questions[0]
        assert style & view.wx.NO_DEFAULT and str(image) in notice
        assert sha256(raw).hexdigest() in notice
        if approved:
            assert len(view.transport.calls) == 1 and view.transport.calls[0][1] == '/chat/completions'
            assert view.output.read_text() == 'Synthetic derivative'
            assert ('unverified' if language == 'en' else 'не перевірено') in view.frame.reports[0]
        else:
            assert not view.transport.calls and not view.output.exists()
    settings(language, inspect, profile=profile, choices=[0], answers=['0'], files=[image], approved=approved)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('rights,approved', [(False, False), (True, False), (True, True)])
def test_voice_cloning_test_discloses_creation_then_canonical_rights_and_cost(settings, tmp_path, language, rights, approved):
    audio = tmp_path / 'private-speaker.wav'
    raw = write_wave(audio)
    profile = ProviderProfile('clone', NAME, 'elevenlabs', 'https://api.elevenlabs.io/v1',
                              'instant-voice-cloning', ('voice_cloning',))
    def inspect(view):
        view.click(action(language, 'Test co&nnection'))
        assert len(view.questions) == (3 if rights else 2)
        assert all(question[2] & view.wx.NO_DEFAULT for question in view.questions)
        assert ('creates a voice' if language == 'en' else 'створює голос') in view.questions[0][0]
        output = tmp_path / 'result.json'
        if rights and approved:
            assert len(view.transport.calls) == 1
            selected, route, body, headers = view.transport.calls[0]
            assert route == '/voices/add' and raw in body and audio.name.encode() not in body
            result = json.loads(output.read_bytes())
            assert result['voice_id'] == 'synthetic-voice' and result['requires_verification'] is True
            assert ('verification required' if language == 'en' else 'потрібна перевірка') in view.frame.reports[0]
        else:
            assert not view.transport.calls and not output.exists()
            assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile, choices=[0],
             answers=['Consented synthetic voice', '0'] if rights else [], files=[audio],
             decisions=[True, rights, approved] if rights else [True, False],
             mode=1, secret='synthetic-provider-test-key')


@pytest.mark.parametrize('capability', ['transcription', 'ocr'])
def test_cancelled_file_selection_has_no_budget_approval_or_request(settings, capability):
    profile = ProviderProfile('file', NAME, 'openai-compatible',
                              'http://127.0.0.1:19091/v1', MODEL, (capability,), local=True)
    def inspect(view):
        before = view.controller.store.path.read_bytes()
        view.click('Test connection')
        assert len(view.questions) == (2 if capability == 'transcription' else 0)
        assert not view.transport.calls and not view.frame.jobs
        assert not view.output.exists() and not (view.controller.root / 'api-operations.sqlite').exists()
        assert view.controller.store.path.read_bytes() == before
    settings('en', inspect, profile=profile, choices=[0], files=[None], decisions=[True, True])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('capability,formats', [
    ('transcription', ('PCM WAV',)), ('ocr', ('PNG', 'JPEG')),
    ('voice_cloning', ('PCM WAV',)), ('llm', ()),
])
def test_real_profile_status_exposes_canonical_manifest_limits_without_discovery(settings, language, capability, formats):
    from carr_library.provider_capabilities import manifest_for
    clone = capability == 'voice_cloning'
    profile = ProviderProfile('limits', NAME, 'elevenlabs' if clone else 'openai-compatible',
        'https://api.elevenlabs.io/v1' if clone else 'http://127.0.0.1:19091/v1',
        'instant-voice-cloning' if clone else MODEL, (capability,), local=not clone)
    limits = manifest_for(profile, capability)['limits']
    maximum = limits.get('audio_bytes', limits.get('image_bytes', limits.get('text_utf8_bytes')))
    def inspect(view):
        status = view.dialog.status.GetValue()
        assert str(maximum) in status and all(fmt in status for fmt in formats)
        assert ('application limits' if language == 'en' else 'обмеження програми') in status
        assert 'carr-provider-capability/' not in status
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, inspect, profile=profile)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('route', ['matching-default', 'explicit-override', 'stale-default'])
def test_capability_choice_uses_its_default_only_without_explicit_account_override(settings, language, route):
    from dataclasses import replace
    first = ProviderProfile('mixed', 'Mixed account', 'elevenlabs',
        'https://api.elevenlabs.io/v1', MODEL, ('tts', 'music'))
    second = replace(first, id='music', name='Music default account', capabilities=('music',))
    def inspect(view):
        view.controller.preferences.set_default('music', second, mode='APPROVED_REMOTE')
        before = view.controller.preferences.path.read_bytes()
        if route == 'stale-default':
            view.controller.store.remove(second.id)
        if route == 'explicit-override':
            select_account(view, first.id)
        view.click(action(language, 'Test co&nnection'))
        if route == 'stale-default':
            assert view.dialog.profiles.GetSelection() == -1 and view.dialog.default_problem
            assert not view.questions and not any(row[0] == 'file' for row in view.forms)
        else:
            expected = first if route == 'explicit-override' else second
            assert view.dialog.selected() == expected
            assert expected.name in view.questions[0][0]
            assert expected.endpoint in view.questions[0][0]
        assert view.controller.preferences.path.read_bytes() == before
        assert not view.transport.calls and not view.output.exists()
        assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profiles=(first, second), choices=[1], mode=1,
             answers=[] if route == 'stale-default' else ['10', '0'])


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_local_only_refuses_remote_test_before_input_cost_vault_or_history(settings, language):
    profile = ProviderProfile('remote', NAME, 'openai-compatible', 'https://example.com/v1', MODEL, ('llm',))
    def inspect(view):
        view.click(action(language, 'Test co&nnection'))
        assert ('LOCAL ONLY' if language == 'en' else 'ЛИШЕ ЛОКАЛЬНО') in view.dialog.status.GetValue()
        assert not view.questions and not view.transport.calls and not view.frame.jobs
        assert not any(form[0] in ('text', 'file') for form in view.forms)
        assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile, choices=[0])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('different_wrapper', [False, True])
def test_translation_handoff_waits_for_actual_top_level_destruction(
        settings, monkeypatch, language, different_wrapper):
    """Destroy() can return while the old hidden native settings HWND survives."""
    from carr_library.ui import translation_dialog
    views, handed = [], []
    profile = ProviderProfile('chosen', NAME, 'libretranslate-local', 'http://127.0.0.1:18089',
                              MODEL, ('translation',), local=True)
    def observe(frame, **options):
        handed.append((frame, options, views[0].dialog.destroyed))
    monkeypatch.setattr(translation_dialog, 'show_translation', observe)
    def inspect(view):
        views.append(view)
        view.click('Run a reviewed task' if language == 'en' else 'Виконати погоджене завдання')
    settings(language, inspect, profile=profile, drain_pending_during_exit=True,
             defer_connections_destroy=True)
    view, = views
    assert view.pending_destructions == [view.dialog] and not view.dialog.destroyed
    assert not view.queued and not handed, 'A hidden but live settings owner must retire first.'
    # Child destruction propagates too; it cannot release the top-level handoff.
    view.dialog.notify_destroy(view.dialog.profiles)
    assert not view.queued and not handed
    wrapper = N(GetId=view.dialog.GetId) if different_wrapper else view.dialog
    view.dialog.finish_destroy(wrapper)
    assert view.dialog.destroyed and len(view.queued) == 1 and not handed
    view.dialog.notify_destroy()
    assert len(view.queued) == 1, 'The same owner must not schedule translation twice.'
    callback, args, kwargs = view.queued.pop(0)
    callback(*args, **kwargs)
    assert handed == [(view.frame, {'initial_profile': profile, 'initial_mode': 'LOCAL_ONLY'}, True)]
    assert not view.transport.calls and not view.frame.jobs and not view.frame.reports



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('target', ['plans', 'history'])
def test_provider_workspaces_wait_for_actual_settings_owner_destruction(settings, monkeypatch, language, target):
    from carr_library.ui import provider_jobs_dialog, provider_history_dialog
    views, calls = [], []
    selected = provider_jobs_dialog if target == 'plans' else provider_history_dialog
    name = 'show_provider_jobs' if target == 'plans' else 'show_provider_history'
    monkeypatch.setattr(selected, name, lambda frame, **options: calls.append((frame, options)))
    def inspect(view):
        views.append(view)
        view.click(action(language, 'Provider &plans' if target == 'plans' else '&History and costs'))
        assert view.dialog.modal_result == view.wx.ID_OK
        assert not calls and not view.queued
    settings(language, inspect, defer_connections_destroy=True, drain_pending_during_exit=True)
    view, = views
    assert not calls and not view.queued
    view.dialog.notify_destroy(view.dialog.status)
    assert not view.queued
    view.dialog.finish_destroy()
    view.dialog.notify_destroy()
    assert len(view.queued) == 1
    callback, args, options = view.queued[0]
    callback(*args, **options)
    assert len(calls) == 1 and calls[0][0] is view.frame
    if target == 'plans':
        assert calls[0][1]['prepare_request'] is api_connections.prepare_provider_request
    else:
        assert calls[0][1] == {}
    assert not view.transport.calls and not view.frame.jobs


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
def test_import_form_reviews_exact_profiles_and_never_activates_provider(settings, tmp_path, language, approved):
    """Drive the real import event with real persistence; widgets are controlled."""
    from dataclasses import asdict

    profile = ProviderProfile('retained', NAME, 'openai-compatible',
        'http://127.0.0.1:8080/v1', MODEL, ('llm',), local=True)
    incoming = ProviderProfile('incoming', NAME, 'google-translation-v2',
        'https://translation.googleapis.com/language/translate/v2', 'nmt', ('translation',))

    def inspect(view):
        before = view.controller.store.path.read_bytes()
        view.output.write_text(json.dumps({'version': 1, 'profiles': [asdict(incoming)]},
                                         ensure_ascii=False), encoding='utf-8')
        view.click('Import profiles' if language == 'en' else 'Імпортувати профілі')
        assert not view.transport.calls and not view.frame.jobs and not view.queued
        assert not (view.controller.root / 'api-operations.sqlite').exists()
        assert len(view.questions) == 1
        notice, title, flags, parent = view.questions[0]
        assert NAME in notice and incoming.endpoint in notice and incoming.model in notice
        assert flags & view.wx.NO_DEFAULT and parent is view.dialog
        assert title == ('Review imported connection profiles' if language == 'en'
                         else 'Перегляд профілів для імпорту')
        assert ('task approvals are not imported' if language == 'en'
                else 'погодження завдань не імпортуються') in notice
        chooser = view.forms[0]
        assert chooser[1] == ('Import profiles without API keys' if language == 'en'
                              else 'Імпорт профілів без ключів API')
        assert chooser[4]['style'] == view.wx.FD_OPEN | view.wx.FD_FILE_MUST_EXIST
        saved = view.controller.store.profiles()
        assert saved[0] == profile
        if approved:
            assert len(saved) == 2 and saved[1].id not in (profile.id, incoming.id)
            assert saved[1].endpoint == incoming.endpoint and saved[1].credential_ref is None
            status = view.find('Connection status' if language == 'en' else 'Стан підключення')
            assert status.focused
            assert status.value.startswith('Imported 1 profiles.' if language == 'en' else 'Імпортовано профілі: 1.')
        else:
            assert saved == (profile,) and view.controller.store.path.read_bytes() == before
    settings(language, inspect, profile=profile, approved=approved, files=[tmp_path / 'result.txt'])


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_import_rejection_is_localized_and_keeps_settings(settings, tmp_path, language):
    def inspect(view):
        view.output.write_text('{"version":1,"profiles":[{"unsupported":"synthetic-only"}]}', encoding='utf-8')
        view.click('Import profiles' if language == 'en' else 'Імпортувати профілі')
        status = view.find('Connection status' if language == 'en' else 'Стан підключення')
        assert status.value == ('The selected profile export is invalid or exceeds its size limit.'
            if language == 'en' else 'Вибраний файл експорту профілів пошкоджений або перевищує дозволений розмір.')
        assert status.focused
        assert not view.controller.store.path.exists()
        assert not view.questions and not view.transport.calls and not view.frame.jobs
    settings(language, inspect, files=[tmp_path / 'result.txt'])
