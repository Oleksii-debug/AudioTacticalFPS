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
    def open_view(language, inspect, *, approve=lambda *args: True):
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
            def EndModal(self, value): self.modal_result = value
            def Destroy(self): self.destroyed = True
            def ShowModal(self):
                inspect(N(dialog=self, find=find, click=click, frame=frame,
                          service=service, wx=wx, questions=questions, drain=drain))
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
        show_translation(frame, initial_text=SOURCE, title=TITLE, service=service)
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


@pytest.fixture
def local_setup(monkeypatch, tmp_path):
    from carr_library.assistant import translation_setup
    candidate = N(library=tmp_path, output=tmp_path.parent / ('runtime-' + tmp_path.name),
                  notice='Exact retained model README {braces} & license notice.')
    calls = []
    monkeypatch.setattr(translation_setup, 'available', lambda: True)
    def review(library, *, cancelled):
        assert library == candidate.library and not cancelled()
        calls.append(('review', library))
        return candidate
    monkeypatch.setattr(translation_setup, 'review', review)
    monkeypatch.setattr(translation_setup, 'prepare',
                        lambda *a, **k: pytest.fail('unapproved preparation'))
    return N(module=translation_setup, candidate=candidate, calls=calls)


def test_local_setup_decline_preserves_source_and_never_prepares(open_workspace, local_setup):
    def inspect(view):
        view.click('Install local translation...')
        view.drain()
        assert len(local_setup.calls) == 1 and len(view.questions) == 1
        question = view.questions[0]
        assert local_setup.candidate.notice in question[0]
        assert str(local_setup.candidate.library) in question[0]
        assert str(local_setup.candidate.output) in question[0]
        assert question[2] & view.wx.NO_DEFAULT
        assert view.find('Selected text; originals remain unchanged').value == SOURCE
        assert not view.service.calls
    open_workspace('en', inspect, approve=lambda *a: False)


def test_local_setup_approved_path_defers_until_review_job_settles_and_selects_profile(
        open_workspace, local_setup, monkeypatch):
    from dataclasses import replace
    def inspect(view):
        original = view.service.profile
        def prepare(candidate, *, consent, cancelled):
            assert candidate is local_setup.candidate and consent is True and not cancelled()
            assert view.frame.working
            local_setup.calls.append(('prepare', candidate))
            view.service.profile = replace(original, id='local-opus-' + 'a' * 32)
            return dict(status='REGISTERED', profile_id=view.service.profile.id)
        monkeypatch.setattr(local_setup.module, 'prepare', prepare)
        view.click('Install local translation...')
        assert [row[0] for row in local_setup.calls] == ['review']
        view.drain()
        assert [row[0] for row in local_setup.calls] == ['review', 'prepare']
        assert view.find('Source language').choices == ['en — English', 'uk — Українська']
        assert 'prepared and selected' in view.find('Preview, language inventory and charge status').value
        assert view.find('Selected text; originals remain unchanged').value == SOURCE
        assert not view.service.calls
    open_workspace('en', inspect)


def test_local_setup_library_switch_during_consent_never_prepares(open_workspace, local_setup):
    shown = []
    def inspect(view):
        shown.append(view)
        view.click('Install local translation...')
        view.drain()
        assert len(local_setup.calls) == 1
        assert not view.service.calls
    def approve(*args):
        shown[0].frame.library = N(root=local_setup.candidate.library / 'changed')
        return True
    open_workspace('en', inspect, approve=approve)


@pytest.mark.parametrize('change', ['library', 'close'])
def test_local_setup_deferred_start_rechecks_current_scope(
        open_workspace, local_setup, change):
    def inspect(view):
        view.click('Install local translation...')
        if change == 'library':
            view.frame.library = N(root=local_setup.candidate.library / 'changed')
        else:
            view.click('Close')
        view.drain()
        assert len(local_setup.calls) == 1
    open_workspace('en', inspect)


def test_local_setup_cancelled_review_can_retry_same_library(
        open_workspace, local_setup, monkeypatch):
    def inspect(view):
        calls = []
        def review(library, *, cancelled):
            calls.append(library)
            if len(calls) == 1:
                view.click('Pause')
                assert cancelled()
                raise InterruptedError('Synthetic review cancellation')
            assert not cancelled()
            return local_setup.candidate
        monkeypatch.setattr(local_setup.module, 'review', review)
        view.click('Install local translation...')
        assert view.find('Install local translation...').enabled
        view.click('Install local translation...')
        assert calls == [local_setup.candidate.library] * 2
        assert len(view.questions) == 1
    open_workspace('en', inspect, approve=lambda *a: False)


def test_closing_active_setup_retains_published_manifest_recovery_until_settlement(
        open_workspace, local_setup, monkeypatch):
    def inspect(view):
        ordinary_run = view.frame.run_job
        pending = {}
        def run_job(label, operation, **callbacks):
            if label == 'Preparing local translation for this library':
                view.frame.working = True
                pending.update(operation=operation, **callbacks)
                return True
            return ordinary_run(label, operation, **callbacks)
        view.frame.run_job = run_job
        path = local_setup.candidate.output / 'opus-manifest.json'
        def prepare(candidate, *, consent, cancelled):
            assert consent and cancelled()
            raise local_setup.module.PreparedTranslationError(path, 'f' * 64,
                'Synthetic publication completed before cancellation')
        monkeypatch.setattr(local_setup.module, 'prepare', prepare)
        view.click('Install local translation...')
        view.drain()
        assert pending
        view.click('Close')
        assert not hasattr(view.dialog, 'modal_result')
        assert 'Cancelling local translation setup' in view.find(
            'Preview, language inventory and charge status').value
        # A real worker may already have published before observing cancellation.
        pending['failed'](local_setup.module.PreparedTranslationError(
            path, 'f' * 64, 'Synthetic publication completed before cancellation'))
        view.frame.working = False
        assert str(path) in view.find('Preview, language inventory and charge status').value
        assert 'f' * 64 in view.find('Preview, language inventory and charge status').value
        assert view.find('Install local translation...').enabled
        view.click('Close')
        assert view.dialog.modal_result == view.wx.ID_CLOSE
    open_workspace('en', inspect)
