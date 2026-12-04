"""Full production translation construction and handlers with controlled widgets.

The service records the real controller's approved typed request. No provider,
network call, translator model or native Windows widget is simulated as passed.
"""
from hashlib import sha256
import sys
from threading import Event
from types import ModuleType, SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.providers import LOCAL_TRANSLATION_PROVIDER, ProviderProfile
from carr_library.ui.translation_dialog import show_translation


SOURCE = 'Original {target} & джерело — Ångström\nLiteral words.'
TITLE = 'Власна {title} & source'
DERIVATIVE = 'Похідний текст {account} & literal'


class PresentationService:
    def __init__(self, root):
        self.root = root
        self.profile = ProviderProfile('local-fixture', 'Локальний {account} & original',
            LOCAL_TRANSLATION_PROVIDER, 'http://127.0.0.1:5000', 'Synthetic {model}',
            ('translation',), local=True)
        self.calls = []
        self.profiles = N(profiles=self.available_profiles, save=Mock(side_effect=AssertionError(
            'This presentation fixture must not create a local runtime profile.')))
        self.jobs = N(load=lambda identity: {'receipts': [{'text': DERIVATIVE}]})

    def available_profiles(self):
        return (self.profile,)

    def languages(self, profile):
        assert profile is self.profile
        return ({'language': 'en', 'name': 'English', 'targets': ['uk']},
                {'language': 'uk', 'name': 'Українська', 'targets': ['en']})

    def preview(self, profile, value, source, target, *, rate_per_million=None):
        self.calls.append(('preview', profile, value, source, target, rate_per_million))
        return {'estimated_cost': None, 'source_sha256': sha256(value.encode()).hexdigest(),
                'calls': 1, 'characters': len(value)}

    def submit(self, profile, value, source, target, *, approval, title, cancelled):
        assert not cancelled()
        self.calls.append(('submit', profile, value, source, target, approval, title))
        return approval.job_id

    def resume(self, identity, *, cancelled, progress):
        assert not cancelled()
        self.calls.append(('resume', identity))
        progress(1, 1, 'Accepted translation chunks')
        return {'id': identity, 'status': 'complete'}


@pytest.fixture
def open_workspace(tmp_path, monkeypatch):
    def open_view(language, inspect, *, approve=lambda *args: True, initial_profile_id=None):
        from carr_library.ui import local_translation
        monkeypatch.setattr(local_translation, 'selected_companion', lambda kind: None)
        from carr_library.ui import local_hymt_translation
        monkeypatch.setattr(local_hymt_translation.runtime, 'selection', lambda: None)
        wx = ModuleType('wx')
        widgets, questions, queued = [], [], []
        constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
            'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY', 'ID_CLOSE', 'ID_ANY',
            'EVT_BUTTON', 'EVT_CHOICE', 'EVT_CLOSE', 'YES', 'YES_NO', 'NO_DEFAULT',
            'ICON_QUESTION', 'NOT_FOUND')
        for index, name in enumerate(constants):
            setattr(wx, name, 1 << index)

        class Widget:
            def __init__(self, *args, **kwargs):
                self.parent = args[0] if args else None
                self.title = kwargs.get('title', '')
                self.label = kwargs.get('label', '')
                self.value = kwargs.get('value', '')
                self.choices = list(kwargs.get('choices', ()))
                self.name = ''
                self.selection = -1
                self.enabled = self.editable = True
                self.bindings = {}
                self.destroyed = False
                widgets.append(self)

            def SetName(self, value): self.name = value
            def GetParent(self): return self.parent
            def SetMaxLength(self, value): pass
            def Add(self, *args): pass
            def SetSizer(self, value): pass
            def SetEscapeId(self, value): self.escape_id = value
            def SetInsertionPoint(self, value): pass
            def Enable(self, value): self.enabled = value
            def SetEditable(self, value): self.editable = value
            def Bind(self, event, callback): self.bindings[event] = callback
            def ChangeValue(self, value): self.value = value
            def SetItems(self, values): self.choices = list(values)
            def GetSelection(self): return self.selection
            def SetSelection(self, value): self.selection = value
            def GetValue(self): return self.value
            def IsModal(self): return getattr(self, 'modal_active', False)
            def EndModal(self, value):
                self.modal_result = value
                self.modal_active = False
            def Destroy(self): self.destroyed = True
            def ShowModal(self):
                self.modal_active = True
                inspect(N(dialog=self, find=find, click=click, frame=frame,
                          service=service, wx=wx, questions=questions, drain=drain))
                self.modal_active = False
                return wx.ID_CLOSE

        def find(name):
            matches = [widget for widget in widgets if widget.name == name]
            assert len(matches) == 1, (name, [widget.name for widget in widgets])
            return matches[0]

        def click(name):
            control = find(name)
            assert control.enabled
            control.bindings[wx.EVT_BUTTON](None)

        def drain():
            while queued:
                callback, args = queued.pop(0)
                callback(*args)

        def question(*args):
            questions.append(args)
            return wx.YES if approve(*args) else 0

        for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl', 'Choice', 'Button'):
            setattr(wx, name, Widget)
        wx.MessageBox = question
        wx.CallAfter = lambda callback, *args: queued.append((callback, args))
        monkeypatch.setitem(sys.modules, 'wx', wx)
        service = PresentationService(tmp_path)
        frame = N(library=N(root=tmp_path), ui_language=language, working=False,
                  _closing=False, cancel_event=Event(), jobs=[],
                  operation_progress=N(event=N(token=object()), update=Mock()))

        def run_job(label, operation, *, done, failed):
            frame.jobs.append(label)
            frame.working = True
            try:
                result = operation()
            except Exception as error:
                failed(error)
            else:
                done(result)
            finally:
                frame.working = False
            return True

        frame.run_job = run_job
        show_translation(frame, initial_text=SOURCE, title=TITLE, service=service,
                         initial_profile_id=initial_profile_id)
        assert all(widget.destroyed for widget in widgets if widget.title)
        return service, frame, questions
    return open_view


@pytest.mark.parametrize('language,title,source_name,button_name', [
    ('en', 'Translation — selected text derivatives',
     'Selected text; originals remain unchanged', 'Preview'),
    ('uk', 'Переклад — похідні версії вибраного тексту',
     'Вибраний текст; оригінали залишаються без змін', 'Переглянути'),
])
def test_complete_dialog_localizes_names_without_sending_or_changing_source(
        open_workspace, language, title, source_name, button_name):
    def inspect(view):
        assert view.dialog.title == title
        assert view.find(source_name).value == SOURCE
        assert view.find(button_name).enabled
        assert view.dialog.escape_id == view.wx.ID_CLOSE
        assert not view.service.calls and not view.frame.jobs and not view.questions
    open_workspace(language, inspect)


def test_ukrainian_approval_preserves_exact_profile_text_pair_budget_and_title(open_workspace):
    def inspect(view):
        view.find('Мова оригіналу').SetSelection(1)  # literal en, not a translated code
        view.click('Переглянути')
        assert [call[0] for call in view.service.calls] == ['preview']
        view.click('Перекласти / продовжити')
        view.drain()
        submission = next(call for call in view.service.calls if call[0] == 'submit')
        assert submission[1:5] == (view.service.profile, SOURCE, 'en', 'uk')
        approval = submission[5]
        assert submission[6] == TITLE
        assert approval.profile_fingerprint == view.service.profile.fingerprint
        assert approval.mode == 'LOCAL_ONLY' and approval.allow_loopback
        assert approval.budget_micros == 0 and approval.max_calls == 1
        assert view.find('Прийнята похідна версія перекладу; не цитата з джерела').value == DERIVATIVE
        question = view.questions[0]
        assert question[1] == 'Погодити передавання точного тексту'
        assert question[2] & view.wx.NO_DEFAULT
        assert 'Обліковий запис: ' + view.service.profile.name in question[0]
        assert 'Модель: Synthetic {model}' in question[0]
        assert 'Мовна пара: en → uk' in question[0]
        assert 'USD 0' in question[0] and 'Автоматичної повторної спроби' in question[0]
        assert view.frame.jobs == ['Переклад явно погодженого тексту']
        view.frame.operation_progress.update.assert_called_once_with(
            1, 1, 'Прийняті частини перекладу', token=view.frame.operation_progress.event.token)
    open_workspace('uk', inspect)


def test_ukrainian_declined_approval_never_submits_or_resumes(open_workspace):
    def inspect(view):
        view.click('Переглянути')
        view.click('Перекласти / продовжити')
        assert [call[0] for call in view.service.calls] == ['preview']
        assert not view.frame.jobs and len(view.questions) == 1
    open_workspace('uk', inspect, approve=lambda *args: False)


def test_ukrainian_changed_source_during_consent_requires_new_preview(open_workspace):
    selected = []
    def inspect(view):
        selected.append(view.find('Вибраний текст; оригінали залишаються без змін'))
        view.click('Переглянути')
        view.click('Перекласти / продовжити')
        assert [call[0] for call in view.service.calls] == ['preview']
        assert not view.frame.jobs
        assert view.find('Перегляд, перелік мов і стан оплати').value == (
            'Під час погодження змінилися вибраний текст, обліковий запис або глосарій. Повторіть перегляд.')
    def approve(*args):
        selected[0].ChangeValue(SOURCE + ' changed during approval')
        return True
    open_workspace('uk', inspect, approve=approve)


def test_unknown_provider_diagnostic_is_preserved_literally_in_ukrainian_ui(open_workspace):
    diagnostic = 'Engine says {target}: literal & Ångström'
    def inspect(view):
        def fail(*args, **kwargs):
            raise RuntimeError(diagnostic)
        view.service.preview = fail
        view.click('Переглянути')
        assert view.find('Перегляд, перелік мов і стан оплати').value == diagnostic
        assert not view.frame.jobs and not view.questions
    open_workspace('uk', inspect)


@pytest.mark.parametrize('language,source_name,budget_name,fetch_name,status_name', [
    ('en', 'Source language', 'Maximum approved reservation in USD; no default price',
     'Fetch languages', 'Preview, language inventory and charge status'),
    ('uk', 'Мова оригіналу', 'Максимальне погоджене резервування в доларах США; без ціни за замовчуванням',
     'Отримати перелік мов', 'Перегляд, перелік мов і стан оплати'),
])
def test_qwen_full_dialog_uses_explicit_pair_and_truthful_readiness(
        open_workspace, monkeypatch, language, source_name, budget_name, fetch_name, status_name):
    from carr_library.assistant.translation_qwen import ADAPTER, MODEL
    original = PresentationService.__init__
    def initialize(self, root):
        original(self, root)
        self.profile = ProviderProfile('qwen-local', 'Qwen reviewed connection', ADAPTER,
            'http://127.0.0.1:18089', MODEL, ('translation',), local=True)
    monkeypatch.setattr(PresentationService, '__init__', initialize)
    def refresh(self, profile, *, approval, cancelled):
        assert not cancelled() and approval.mode == 'LOCAL_ONLY'
        assert approval.budget_micros == 0 and approval.max_calls == 1
        assert approval.profile_fingerprint == profile.fingerprint
        self.calls.append(('readiness',))
        return self.languages(profile)
    monkeypatch.setattr(PresentationService, 'refresh_languages', refresh, raising=False)
    def inspect(view):
        assert view.find(source_name).choices == ['en — English', 'uk — Українська']
        assert view.find(source_name).GetSelection() == 0
        assert view.find(budget_name).value == '0' and not view.find(budget_name).enabled
        assert not view.service.calls and not view.questions
        view.click(fetch_name)
        view.drain()
        assert view.service.calls == [('readiness',)] and len(view.questions) == 1
        assert 'Qwen' in view.questions[0][0] and '127.0.0.1:18089' in view.questions[0][0]
        message = view.find(status_name).value
        assert 'Qwen' in message
        assert ('not attested' if language == 'en' else 'не підтверджує') in message
    open_workspace(language, inspect)


@pytest.mark.parametrize("language,connection_name", [
    ("en", "Translation connection; Google Basic, Advanced or local"),
    ("uk", "Підключення перекладу; Google Basic, Advanced або локальне"),
])
def test_owner_handoff_selects_only_its_exact_profile_without_discovery_or_approval(
        open_workspace, monkeypatch, language, connection_name):
    original = PresentationService.available_profiles
    foreign = ProviderProfile("retained-other", "Existing other account", LOCAL_TRANSLATION_PROVIDER,
        "http://127.0.0.1:6000", "existing-model", ("translation",), local=True)
    monkeypatch.setattr(PresentationService, "available_profiles",
                        lambda self: (foreign, *original(self)))
    def inspect(view):
        assert view.find(connection_name).GetSelection() == 1
        assert not view.service.calls and not view.questions and not view.frame.jobs
        assert view.service.profiles.save.call_count == 0
    open_workspace(language, inspect, initial_profile_id="local-fixture")


def test_missing_owner_profile_cannot_silently_select_another_connection(open_workspace):
    with pytest.raises(ValueError, match="selected translation profile is unavailable"):
        open_workspace("en", lambda view: pytest.fail("The wrong profile reached a modal."),
                       initial_profile_id="removed-owner-profile")


def test_qwen_without_reviewed_discovery_has_no_implicit_source_language(open_workspace, monkeypatch):
    from carr_library.assistant.translation_qwen import ADAPTER, MODEL
    original = PresentationService.__init__
    def initialize(self, root):
        original(self, root)
        self.profile = ProviderProfile("qwen-local", "Owned Qwen", ADAPTER,
            "http://127.0.0.1:18089", MODEL, ("translation",), local=True)
    monkeypatch.setattr(PresentationService, "__init__", initialize)
    monkeypatch.setattr(PresentationService, "languages", lambda self, profile: ())
    def inspect(view):
        source = view.find("Source language")
        assert source.choices == [] and source.GetSelection() == view.wx.NOT_FOUND
        assert not view.service.calls and not view.questions and not view.frame.jobs
    open_workspace("en", inspect, initial_profile_id="qwen-local")
