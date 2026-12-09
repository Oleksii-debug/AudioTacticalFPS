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
    def open_view(language, inspect, *, profile=None, choices=(), answers=(), approved=False):
        root = tmp_path / 'library'
        root.mkdir(exist_ok=True)
        class Vault:
            def get(self, *args): pytest.fail('Local settings must not read credentials.')
            def put(self, *args): pytest.fail('Local settings must not write credentials.')
            def delete(self, *args): pytest.fail('Local settings must not remove credentials.')
        class Transport:
            def __init__(self): self.calls = []
            def post(self, selected, route, body, headers, **options):
                self.calls.append((selected, route, json.loads(body), dict(headers)))
                return b'{"choices":[{"message":{"content":"Synthetic derivative"}}]}'
        transport = Transport()
        controller = api_connections.ConnectionsController(root, vault=Vault(), transport=transport)
        if profile is not None:
            controller.store.save(profile)
        monkeypatch.setattr(api_connections, 'ConnectionsController', lambda selected: controller)
        wx = ModuleType('wx')
        widgets, forms, questions, queued, jobs, reports = [], [], [], [], [], []
        remaining_choices, remaining_answers = list(choices), list(answers)
        constants = ('VERTICAL', 'HORIZONTAL', 'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY',
            'TE_PASSWORD', 'ID_CLOSE', 'ID_OK', 'ID_CANCEL', 'ID_ANY', 'EVT_BUTTON',
            'EVT_LISTBOX', 'YES', 'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'OK', 'CANCEL',
            'CLOSE', 'FD_SAVE', 'FD_OPEN', 'FD_FILE_MUST_EXIST')
        for index, name in enumerate(constants):
            setattr(wx, name, 1 << index)

        class Widget:
            def __init__(self, parent=None, *args, **kwargs):
                self.parent, self.title = parent, kwargs.get('title', '')
                self.label, self.value = kwargs.get('label', ''), kwargs.get('value', '')
                self.identifier = kwargs.get('id', None)
                self.name, self.selection, self.items = '', -1, []
                self.bindings, self.destroyed = {}, False
                self.added = []
                widgets.append(self)
            def Add(self, *args): self.added.append(args)
            def SetSizer(self, value): pass
            def SetName(self, value): self.name = value
            def SetLabel(self, value): self.label = value
            def SetEscapeId(self, value): self.escape_id = value
            def SetFocus(self): self.focused = True
            def Bind(self, event, callback, id=None): self.bindings[event, id] = callback
            def ChangeValue(self, value): self.value = value
            def SetValue(self, value): self.value = value
            def GetValue(self): return self.value
            def SetItems(self, values): self.items = list(values)
            def SetSelection(self, value): self.selection = value
            def GetSelection(self): return self.selection
            def Destroy(self): self.destroyed = True
            def EndModal(self, value): self.modal_result = value
            def FindWindow(self, identifier):
                return next((w for w in widgets if w.parent is self and w.identifier == identifier), None)
            def CreateButtonSizer(self, flags):
                Widget(self, id=wx.ID_CLOSE, label='Close')
                return Widget(self)
            def ShowModal(self):
                inspect(N(dialog=self, find=find, click=click, controller=controller,
                    transport=transport, forms=forms, questions=questions, frame=frame,
                    queued=queued, wx=wx, widgets=widgets, output=tmp_path / 'result.txt'))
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
            def ShowModal(self): return wx.ID_OK
            def GetPath(self): return str(tmp_path / 'result.txt')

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
            return wx.YES if approved else 0
        def run_job(label, operation, *, done):
            jobs.append(label)
            done(operation())
        for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl', 'ListBox', 'Button'):
            setattr(wx, name, Widget)
        wx.StaticText = type('StaticText', (Widget,), {})
        wx.TextEntryDialog, wx.SingleChoiceDialog, wx.FileDialog = TextEntry, Choice, FileDialog
        wx.MessageBox = question
        wx.CallAfter = lambda callback, *args: queued.append((callback, args))
        monkeypatch.setitem(sys.modules, 'wx', wx)
        frame = N(library=N(root=root), ui_language=language, cancel_event=Event(),
                  run_job=run_job, report=reports.append, jobs=jobs, reports=reports)
        api_connections.show_api_connections(frame)
        assert all(w.destroyed for w in widgets if w.title)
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
        assert len(keys) == 7 and len(set(keys)) == 7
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


def test_qwen_settings_handoff_queues_existing_translation_workspace(settings, monkeypatch):
    from carr_library.ui import translation_dialog
    handed = []
    monkeypatch.setattr(translation_dialog, 'show_translation', handed.append)
    profile = ProviderProfile('qwen', NAME, 'qwen-local-translation', 'http://127.0.0.1:18089',
                              'qwen2.5-7b-instruct-q4_k_m', ('translation',), local=True)
    def inspect(view):
        view.click('Виконати погоджене завдання')
        assert view.dialog.modal_result == view.wx.ID_OK
        assert len(view.queued) == 1 and not handed
        callback, args = view.queued[0]
        callback(*args)
        assert handed == [view.frame]
        assert not view.transport.calls and not view.forms and not view.questions
    settings('uk', inspect, profile=profile)


def test_caption_templates_preserve_all_dynamic_fields():
    from string import Formatter
    from carr_library.ui.api_connection_labels import UK
    fields = lambda text: {field for _, field, _, _ in Formatter().parse(text) if field is not None}
    for original, translated in UK.items():
        assert fields(original) == fields(translated), original


@pytest.mark.parametrize('language,list_label,warning,close', [
    ('en', 'Saved provider accounts',
     'Default: LOCAL ONLY. Profiles do not enable automatic external requests.', 'Close'),
    ('uk', 'Збережені підключення до постачальників',
     'Типово — лише локальна робота. Профілі не вмикають автоматичні зовнішні запити.', 'Закрити'),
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


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
def test_import_form_reviews_exact_profiles_and_never_activates_provider(settings, language, approved):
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
    settings(language, inspect, profile=profile, approved=approved)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_import_rejection_is_localized_and_keeps_settings(settings, language):
    def inspect(view):
        view.output.write_text('{"version":1,"profiles":[{"unsupported":"synthetic-only"}]}', encoding='utf-8')
        view.click('Import profiles' if language == 'en' else 'Імпортувати профілі')
        status = view.find('Connection status' if language == 'en' else 'Стан підключення')
        assert status.value == ('The selected profile export is invalid or exceeds its size limit.'
            if language == 'en' else 'Вибраний файл експорту профілів пошкоджений або перевищує дозволений розмір.')
        assert status.focused
        assert not view.controller.store.path.exists()
        assert not view.questions and not view.transport.calls and not view.frame.jobs
    settings(language, inspect)

