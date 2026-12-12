"""Full production translation construction and handlers with controlled widgets.

The service records the real controller's approved typed request. No provider,
network call, translator model or native Windows widget is simulated as passed.
"""
from dataclasses import asdict, replace
from hashlib import sha256
import json
import sys
from threading import Event
from types import ModuleType, SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.providers import LOCAL_TRANSLATION_PROVIDER, ProviderProfile
from carr_library.provider_preferences import ProviderPreferenceStore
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
        self.profiles = None
        self.language_profiles = []
        self.calls = []
        self.jobs = N(load=lambda identity: {'source_text': SOURCE, 'receipts': [{'text': DERIVATIVE}]})

    def available_profiles(self):
        return tuple(self.profiles) if self.profiles is not None else (self.profile,)

    def languages(self, profile):
        assert profile in self.available_profiles()
        self.language_profiles.append(profile)
        return ({'language': 'en', 'name': 'English', 'targets': ['uk']},
                {'language': 'uk', 'name': 'Українська', 'targets': ['en']})

    def preview(self, profile, value, source, target, *, rate_per_million=None):
        self.calls.append(('preview', profile, value, source, target, rate_per_million))
        return {'estimated_cost': None, 'source_sha256': sha256(value.encode()).hexdigest(),
                'calls': 1, 'characters': len(value), 'language_catalog_sha256': 'b' * 64}

    def submit(self, profile, value, source, target, *, approval, title, cancelled, expected_language_catalog_sha256):
        assert expected_language_catalog_sha256 == 'b' * 64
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
    def open_view(language, inspect, *, approve=lambda *args: True,
                  profiles=None, initial_profile=None, choices=(), workspace=None,
                  library=None, inspect_sources=None):
        wx = ModuleType('wx')
        widgets, questions, queued = [], [], []
        remaining_choices = list(choices)
        constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
            'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY', 'ID_CLOSE', 'ID_ANY',
            'EVT_BUTTON', 'EVT_CHOICE', 'EVT_CLOSE', 'YES', 'YES_NO', 'NO_DEFAULT',
            'ICON_QUESTION', 'NOT_FOUND', 'ID_OK', 'ID_CANCEL', 'LB_SINGLE')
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
                callback = inspect if self.parent is frame else inspect_sources
                assert callback is not None, 'Unexpected nested dialog: ' + self.title
                callback(N(dialog=self, find=find, click=click, frame=frame,
                           service=service, wx=wx, questions=questions, drain=drain,
                           widgets=widgets))
                return getattr(self, 'modal_result', wx.ID_CLOSE)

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

        for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl', 'Choice', 'Button', 'ListBox'):
            setattr(wx, name, Widget)
        class CheckBox(Widget):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, value=False, **kwargs)
        wx.CheckBox = CheckBox
        class ChoiceDialog(Widget):
            def __init__(self, parent, message, title, items):
                super().__init__(parent, title=title, choices=items)
            def ShowModal(self):
                assert remaining_choices, 'Unexpected mode choice: ' + self.title
                answer = remaining_choices.pop(0)
                if answer is None:
                    return wx.ID_CANCEL
                self.selection = answer
                return wx.ID_OK
        wx.SingleChoiceDialog = ChoiceDialog
        wx.MessageBox = question
        wx.CallAfter = lambda callback, *args: queued.append((callback, args))
        monkeypatch.setitem(sys.modules, 'wx', wx)
        root = library.root if library is not None else tmp_path
        service = PresentationService(root)
        if profiles is not None:
            service.profiles = list(profiles)
        # The presentation fixture controls the displayed inventory, while the
        # real policy store rechecks a corresponding saved profile snapshot.
        # Credential references here are inert fixture strings, never secrets.
        profile_path = root / 'api-connections.json'
        profile_bytes = json.dumps({
            'version': 1, 'profiles': [asdict(p) for p in service.available_profiles()]})
        profile_path.write_text(profile_bytes, encoding='utf-8')
        preference_store = ProviderPreferenceStore(root)
        task_policy = None
        if initial_profile is not None:
            # Obtain the real original handoff policy before publishing the
            # possibly changed inventory that this dialog must revalidate.
            original_profiles = [p for p in service.available_profiles() if p.id != initial_profile.id]
            profile_path.write_text(json.dumps({'version': 1,
                'profiles': [asdict(p) for p in (*original_profiles, initial_profile)]}), encoding='utf-8')
            _, task_policy = preference_store.task('translation', override=initial_profile,
                mode='LOCAL_ONLY' if initial_profile.local else 'APPROVED_REMOTE')
            profile_path.write_text(profile_bytes, encoding='utf-8')
        frame = N(library=library if library is not None else N(root=root), ui_language=language, working=False,
                  _closing=False, cancel_event=Event(), jobs=[],
                  operation_progress=N(event=N(token=object()), update=Mock()))
        frame.active = (workspace, None) if workspace else None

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
                         initial_profile=initial_profile, task_policy=task_policy,
                         preference_store=preference_store)
        assert not remaining_choices
        assert all(widget.destroyed for widget in widgets if widget.title)
        return service, frame, questions
    return open_view


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_document_picker_localizes_review_and_captures_only_the_selected_range(
        open_workspace, tmp_path, language):
    from carr_library.application import LibraryApp
    library = LibraryApp(tmp_path / 'sources')
    workspace = library.create_workspace('Source picker')
    exact_title = 'Original {first} & джерело'
    exact_second = 'Second {last} & дослівний текст.'
    library.add_text(workspace, exact_title, 'First source position.\f' + exact_second)

    def inspect_sources(view):
        view.drain()
        assert view.dialog.title == ('Вибір документів і розділів для перекладу'
                                     if language == 'uk' else 'Choose translation documents and chapters')
        controls = [widget for widget in view.widgets if widget.parent is view.dialog]
        mnemonics = [widget.label.split('&', 1)[1][0].lower()
                     for widget in controls if '&' in widget.label]
        assert len(mnemonics) == len(set(mnemonics)) == 16
        assert all('&' not in widget.name for widget in controls)
        kind = view.find(caption(language, 'Selection &type'))
        assert kind.choices == (['Увесь документ', 'Діапазон позицій джерела включно', 'Один розділ EPUB']
                                if language == 'uk' else
                                ['Whole document', 'Inclusive source-location range', 'One actual EPUB chapter'])
        selected = view.find(caption(language, '&Ordered translation selections; at most 32'))
        view.click(caption(language, '&Add selected document or range'))
        assert selected.choices == [f'1. {exact_title} — ' + ('Увесь документ' if language == 'uk' else 'Whole document')]
        kind.SetSelection(1)
        first = view.find(caption(language, 'F&irst reading-order source location or EPUB chapter ordinal'))
        last = view.find(caption(language, '&Last reading-order source location; required for a range'))
        first.ChangeValue('not a number')
        view.click(caption(language, '&Add selected document or range'))
        status = view.find(caption(language, 'Selection status'))
        assert status.value == ('Введіть цілі номери позицій для вибраного діапазону або розділу.'
                                if language == 'uk' else
                                'Enter whole-number source positions for the selected range or chapter.')
        assert len(selected.choices) == 1
        first.ChangeValue('2')
        last.ChangeValue('2')
        view.click(caption(language, '&Add selected document or range'))
        assert selected.choices[-1] == f'2. {exact_title} — ' + (
            'Позиції джерела 2–2' if language == 'uk' else 'Source locations 2–2')
        view.click(caption(language, 'Move selection &up'))
        selected.SetSelection(1)
        view.click(caption(language, '&Remove selected range'))
        assert len(selected.choices) == 1 and exact_title in selected.choices[0]
        view.click(caption(language, '&Capture exact sources'))
        assert view.dialog.modal_result == view.wx.ID_OK

    def inspect(view):
        view.click(caption(language, 'Choose documents or chapters...'))
        source = view.find(caption(language, 'Selected te&xt; originals remain unchanged'))
        assert source.value == exact_second and not source.editable
        assert not view.service.calls and not view.questions
        assert view.frame.jobs == (['Завантаження джерел перекладу',
                                   'Підготовка точних джерел перекладу в заданому порядку']
                                  if language == 'uk' else
                                  ['Loading translation source choices', 'Capturing exact ordered translation sources'])
    open_workspace(language, inspect, workspace=workspace, library=library,
                   inspect_sources=inspect_sources)


def translation_accounts():
    local = ProviderProfile('local', 'Selected local account', LOCAL_TRANSLATION_PROVIDER,
        'http://127.0.0.1:19090', 'Reviewed local runtime', ('translation',), local=True)
    remote = ProviderProfile('remote', 'Selected remote account', 'google-translation-v2',
        'https://translation.googleapis.com/language/translate/v2', 'nmt', ('translation',),
        credential_ref='url-api-' + 'a' * 32)
    return local, remote


def caption(language, original):
    from carr_library.ui.studio_dialog_language import accessible_caption
    from carr_library.ui.translation_labels import UK
    return accessible_caption(UK.get(original, original) if language == 'uk' else original)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('selected_kind', ['local', 'remote'])
def test_handoff_opens_exact_second_account_and_still_requires_approval(
        open_workspace, language, selected_kind):
    local, remote = translation_accounts()
    first, selected = (remote, local) if selected_kind == 'local' else (local, remote)
    def inspect(view):
        choice = view.find(caption(language, 'Translation &connection; Google Basic, Advanced or local'))
        assert choice.GetSelection() == 1
        assert view.service.language_profiles == [selected]
        assert not view.service.calls and not view.frame.jobs and not view.questions
        view.find(caption(language, 'Maximum approved reservation in USD; no default price')).ChangeValue('0')
        view.click(caption(language, '&Preview'))
        assert view.service.calls[0][1] == selected
        view.click(caption(language, 'T&ranslate / resume'))
        assert len(view.questions) == 1
        assert selected.name in view.questions[0][0]
        assert selected.endpoint in view.questions[0][0]
        assert [row[0] for row in view.service.calls] == ['preview']
        assert not view.frame.jobs
    open_workspace(language, inspect, profiles=[first, selected], initial_profile=selected,
                   approve=lambda *args: False)


@pytest.mark.parametrize('change', ['missing', 'endpoint', 'model', 'name', 'credential'])
def test_changed_handoff_never_falls_back_to_first_account(open_workspace, change):
    local, remote = translation_accounts()
    first, selected = (local, remote) if change == 'credential' else (remote, local)
    updates = {
        'endpoint': {'endpoint': 'http://127.0.0.1:19091'},
        'model': {'model': 'Different runtime'},
        'name': {'name': 'Different reviewed account name'},
        'credential': {'credential_ref': 'url-api-' + 'b' * 32},
    }
    rows = [first] if change == 'missing' else [first, replace(selected, **updates[change])]
    def inspect(view):
        choice = view.find('Translation connection; Google Basic, Advanced or local')
        assert choice.GetSelection() == view.wx.NOT_FOUND
        assert not view.service.language_profiles
        assert view.find('Preview, language inventory and charge status').value == (
            'Choose an explicit Google or local translation profile in AI/API connections.')
        view.click('Preview')
        view.click('Translate / resume')
        view.click('New translation')
        assert choice.GetSelection() == view.wx.NOT_FOUND
        assert view.find('Preview, language inventory and charge status').value == (
            'Choose an explicit Google or local translation profile in AI/API connections.')
        assert not view.service.calls and not view.frame.jobs and not view.questions
    open_workspace('en', inspect, profiles=rows, initial_profile=selected)


def test_explicit_new_choice_replaces_handoff_and_survives_reordered_refresh(open_workspace):
    local, remote = translation_accounts()
    def inspect(view):
        choice = view.find('Translation connection; Google Basic, Advanced or local')
        assert choice.GetSelection() == 1
        # A new explicit dropdown choice must not be pinned to the handoff.
        choice.SetSelection(0)
        choice.bindings[view.wx.EVT_CHOICE](N())
        view.service.profiles.reverse()
        view.click('New translation')
        assert choice.GetSelection() == 1
        assert view.service.language_profiles == [local, remote, remote]
        assert not view.service.calls and not view.frame.jobs and not view.questions
    open_workspace('en', inspect, profiles=[remote, local], initial_profile=local)


@pytest.mark.parametrize('change', ['removed', 'modified'])
def test_new_translation_refuses_changed_current_account_then_allows_explicit_choice(
        open_workspace, change):
    local, remote = translation_accounts()
    def inspect(view):
        choice = view.find('Translation connection; Google Basic, Advanced or local')
        assert choice.GetSelection() == 1
        view.service.profiles = ([remote] if change == 'removed' else
                                [remote, replace(local, model='New runtime')])
        view.click('New translation')
        assert choice.GetSelection() == view.wx.NOT_FOUND
        view.click('Preview')
        assert not view.service.calls and not view.frame.jobs and not view.questions
        # The remaining account is usable only after the user chooses it.
        choice.SetSelection(0)
        choice.bindings[view.wx.EVT_CHOICE](N())
        view.click('Task network mode')
        view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
        view.click('Preview')
        assert view.service.calls[0][1] == remote
        assert not view.frame.jobs and not view.questions
    open_workspace('en', inspect, profiles=[remote, local], initial_profile=local, choices=[1])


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


@pytest.mark.parametrize('language, field_name, source_name, preview_name, run_name', [
    ('en', 'Optional translation background for local Hy-MT3; up to 2048 UTF-8 bytes',
     'Source language', 'Preview', 'Translate / resume'),
    ('uk', 'Необов’язковий контекст перекладу для локального Hy-MT3; до 2048 байтів UTF-8',
     'Мова оригіналу', 'Переглянути', 'Перекласти / продовжити'),
])
@pytest.mark.parametrize('changed', [False, True])
def test_explicit_background_is_readable_approved_and_revalidated(
        open_workspace, monkeypatch, language, field_name, source_name, preview_name, run_name, changed):
    from carr_library.providers import HYMT_CONTEXT_MODEL
    from carr_library.assistant.translation import translation_approval
    exact = 'Mechanical spring, not the season.  Контекст {target}.'
    initial = PresentationService.__init__
    def initialize(self, root):
        initial(self, root)
        self.profile = ProviderProfile('hymt-local', 'Hy-MT3 reviewed', LOCAL_TRANSLATION_PROVIDER,
            'http://127.0.0.1:18090', HYMT_CONTEXT_MODEL, ('translation',), local=True)
    monkeypatch.setattr(PresentationService, '__init__', initialize)
    old_preview = PresentationService.preview
    old_submit = PresentationService.submit
    def preview(self, profile, value, source, target, *, rate_per_million=None, background=None):
        data = old_preview(self, profile, value, source, target, rate_per_million=rate_per_million)
        assert background == exact
        return {**data, 'background': background}
    def submit(self, profile, value, source, target, *, approval, title, cancelled,
               expected_language_catalog_sha256, background=None):
        assert background == exact
        wanted = translation_approval(profile, value, source, target, 0, background=exact)
        assert approval.request_hashes == wanted.request_hashes
        assert approval.mode == 'LOCAL_ONLY' and approval.budget_micros == 0
        return old_submit(self, profile, value, source, target, approval=approval, title=title,
                          cancelled=cancelled, expected_language_catalog_sha256=expected_language_catalog_sha256)
    monkeypatch.setattr(PresentationService, 'preview', preview)
    monkeypatch.setattr(PresentationService, 'submit', submit)
    fields = []
    def inspect(view):
        field = view.find(field_name)
        fields.append(field)
        assert field.enabled and field.editable and field.value == ''
        assert view.find(source_name).choices == ['en — English', 'uk — Українська']
        field.ChangeValue(exact)
        view.click(preview_name)
        assert [x[0] for x in view.service.calls] == ['preview']
        view.click(run_name)
        view.drain()
        assert len(view.questions) == 1 and exact in view.questions[0][0]
        if changed:
            assert [x[0] for x in view.service.calls] == ['preview']
            assert not view.frame.jobs
        else:
            assert [x[0] for x in view.service.calls] == ['preview', 'submit', 'resume']
    def approve(*args):
        if changed:
            fields[0].ChangeValue(exact + ' changed')
        return True
    open_workspace(language, inspect, approve=approve)


def test_ordinary_local_profile_never_enables_context(open_workspace):
    def inspect(view):
        field = view.find('Optional translation background for local Hy-MT3; up to 2048 UTF-8 bytes')
        assert not field.enabled and not field.editable and field.value == ''
        assert not view.service.calls
    open_workspace('en', inspect)
