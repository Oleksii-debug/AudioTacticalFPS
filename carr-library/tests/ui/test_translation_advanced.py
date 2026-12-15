"""Current native callback policy; these cases do not claim Windows device proof."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest

from carr_library import providers
from carr_library.providers import (ProfileStore, ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT,
    GOOGLE_TRANSLATION_PROVIDERS, google_v3_parent)
from carr_library.ui import api_connections, translation_dialog
from carr_library.ui.translation_dialog import TranslationController

PARENT = 'projects/123456789/locations/us-central1'
ENDPOINT = 'https://translation.googleapis.com/v3/' + PARENT
GLOSSARY = PARENT + '/glossaries/terms'
TOKEN = 'SYNTHETIC_NATIVE_FORM_TOKEN'


def profile():
    return ProviderProfile('advanced', 'Synthetic IAM account', 'google-translation-v3',
        ENDPOINT, 'general/nmt', ('translation',), credential_ref='url-api-' + 'a' * 32)


class Service:
    def __init__(self, root):
        self.root, self.calls = root, []
    def preview(self, profile, text, source, target, *, rate_per_million=None, glossary=''):
        self.calls.append(('preview', glossary))
        return {'estimated_cost': None, 'characters': len(text), 'glossary': glossary,
                'language_catalog_sha256': 'b' * 64}
    def submit(self, profile, text, source, target, *, approval, title, glossary='',
               expected_language_catalog_sha256, cancelled=None):
        assert expected_language_catalog_sha256 == 'b' * 64
        self.calls.append(('submit', glossary, approval))
        return approval.job_id
    def resume(self, identity, *, cancelled, progress):
        assert callable(cancelled) and not cancelled() and callable(progress)
        self.calls.append(('resume', identity))
        return {'job_id': identity}


def test_controller_binds_glossary_to_preview_approval_and_submission(tmp_path):
    service = Service(tmp_path)
    controller = TranslationController(tmp_path, service=service)
    selected = profile()
    values = selected, 'Exact source', 'en', 'uk', '1'
    controller.preview(*values, glossary=GLOSSARY)
    with pytest.raises(PermissionError):
        controller.submit(*values, approved=True, glossary=GLOSSARY + '-other')
    assert service.calls == [('preview', GLOSSARY)]
    identity = controller.submit(*values, approved=True, glossary=GLOSSARY)
    assert service.calls[-1][1] == GLOSSARY and service.calls[-1][2].job_id == identity


def _configure_method(store):
    source = Path(api_connections.__file__)
    tree = ast.parse(source.read_text(encoding='utf-8'))
    show = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'show_api_connections')
    dialog = next(node for node in show.body if isinstance(node, ast.ClassDef) and node.name == 'Dialog')
    configure = next(node for node in dialog.body if isinstance(node, ast.FunctionDef) and node.name == 'configure')
    # Use the real module's imports; the extracted native callback retains its
    # actual globals when a new adapter is registered.
    namespace = dict(vars(api_connections), controller=SimpleNamespace(store=store),
                     t=api_connections.dialog_translator(None, api_connections.UK))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[configure], type_ignores=[])), str(source), 'exec'), namespace)
    return namespace['configure']


@pytest.mark.parametrize('decision', ['new-profile', 'replace-account', 'renew-same', 'cancel-expiry', 'cancel-renewal'])
def test_native_profile_form_keeps_token_only_in_vault_and_renewal_explicit(tmp_path, monkeypatch, decision):
    monkeypatch.setattr(providers, 'time', lambda: 1_800_000_000.0)
    class Vault:
        def __init__(self):
            self.values = {}
        def put(self, reference, binding, value):
            self.values[reference, binding] = value
        def get(self, *args):
            pytest.fail('Opening/configuring a profile must not read its saved token.')
        def delete(self, reference, binding):
            self.values.pop((reference, binding), None)
    vault = Vault()
    store = ProfileStore(tmp_path / 'api-connections.json', vault)
    previous = None
    if decision != 'new-profile':
        previous = store.save_google_token(profile(), TOKEN + '_OLD', 1_800_001_800.0)
    before = store.path.read_bytes() if store.path.exists() else None
    old_values = dict(vault.values)
    prompts, choices = [], []
    def prompt(title, label, value='', **options):
        prompts.append((title, label, options))
        return {'Advanced v3 project': '123456789', 'Advanced v3 location': 'us-central1',
                'Connection profile': 'Synthetic IAM account', 'OAuth access token': TOKEN,
                'OAuth token expiry': None if decision == 'cancel-expiry' else '2027-01-15T08:30:00Z'}[title]
    # Use an explicitly zoned timestamp derived from the fixed clock.
    from datetime import datetime, timezone
    expiry = datetime.fromtimestamp(1_800_001_800.0, timezone.utc).isoformat()
    original_prompt = prompt
    def bounded_prompt(title, label, value='', **options):
        answer = original_prompt(title, label, value, **options)
        return expiry if title == 'OAuth token expiry' and answer is not None else answer
    def choose(title, items):
        choices.append((title, tuple(items)))
        if title == 'Provider adapter':
            return 3
        assert title == 'OAuth credential update'
        return None if decision == 'cancel-renewal' else int(decision == 'renew-same')
    dialog = SimpleNamespace(prompt=bounded_prompt, choose=choose, refresh=Mock(), status=Mock())
    _configure_method(store)(dialog, previous)
    assert next(options for title, _, options in prompts if title == 'OAuth access token')['password'] is True
    assert not store.path.exists() or TOKEN not in store.path.read_text(encoding='utf-8')
    if decision.startswith('cancel'):
        assert store.path.read_bytes() == before and vault.values == old_values
        dialog.refresh.assert_not_called()
        return
    saved = store.profiles()[0]
    assert saved.endpoint == ENDPOINT and saved.model == 'general/nmt' and saved.provider == 'google-translation-v3'
    assert any(TOKEN in value for value in vault.values.values())
    dialog.refresh.assert_called_once()
    if previous is not None:
        assert (saved.credential_ref == previous.credential_ref) is (decision == 'renew-same')
        assert len(choices) == 2


def _run_callback():
    source = Path(translation_dialog.__file__)
    tree = ast.parse(source.read_text(encoding='utf-8'))
    show = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'show_translation')
    helpers = {node.name: node for node in show.body if isinstance(node, ast.FunctionDef)}
    run = helpers['run']
    factory = ast.parse('''
def factory(controller, values, job_title, rate, glossary, wx, begin, report, controls):
    current_job = None
    structured_source = None
    background = Mock()
    background.GetValue.return_value = ''
    dialog = object()
    completed = Mock()
    frame = SimpleNamespace(operation_progress=None)
    service = controller.service
    stopped = lambda: False
    return run
''').body[0]
    factory.body[-1:-1] = [helpers['selected_terminology'], run]
    from decimal import Decimal
    namespace = dict(vars(translation_dialog), Decimal=Decimal, Mock=Mock, SimpleNamespace=SimpleNamespace,
                     t=translation_dialog.dialog_translator(None, translation_dialog.UK))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])), str(source), 'exec'), namespace)
    return namespace['factory']


@pytest.mark.parametrize('change', ['text', 'glossary', 'account', 'library'])
def test_native_approval_does_not_launch_after_modal_selection_changes(tmp_path, change):
    selected = profile()
    service = Service(tmp_path)
    controller = TranslationController(tmp_path, service=service)
    current = [selected, 'Original source', 'en', 'uk', '1']
    title, rate, glossary = Mock(), Mock(), Mock()
    title.GetValue.return_value, rate.GetValue.return_value, glossary.GetValue.return_value = 'Title', '', GLOSSARY
    controller.preview(*current, title='Title', glossary=GLOSSARY)
    moved = [False]
    approvals = []
    def values():
        if moved[0]:
            raise ValueError('Library changed.')
        return tuple(current)
    def approve(*args, **kwargs):
        approvals.append((args, kwargs))
        if change == 'text':
            current[1] += ' changed'
        elif change == 'glossary':
            glossary.GetValue.return_value += '-other'
        elif change == 'account':
            from dataclasses import replace
            current[0] = replace(selected, name='Different account')
        else:
            moved[0] = True
        return 1
    wx = SimpleNamespace(MessageBox=approve, YES=1, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8)
    begin, report, controls = Mock(), Mock(), Mock()
    # The changed selection must stop before any worker or saved job is made.
    _run_callback()(controller, values, title, rate, glossary, wx, begin, report, controls)(None)
    assert all(call[0] == 'preview' for call in service.calls)
    assert len(approvals) == 1
    assert approvals[0][0][1] == 'Approve exact text transfer'
    begin.assert_not_called()
    assert report.called
    assert str(report.call_args.args[0]) == (
        'Library changed.' if change == 'library' else
        'The selected text, account or glossary changed during approval. Preview it again.')


@pytest.mark.parametrize('change', ['terms', 'clear', 'source'])
def test_exact_local_terminology_cannot_change_during_modal_approval(tmp_path, change):
    from carr_library.assistant.models import canonical
    from carr_library.assistant.translation_state import text_hash
    from carr_library.providers import HYMT_CONTEXT_MODEL
    from carr_library.ui.translation_terminology import terminology_key
    account = ProviderProfile('local-translator', 'Local Hy-MT3', 'libretranslate-local',
        'http://127.0.0.1:55123', HYMT_CONTEXT_MODEL, ('translation',), local=True)
    current = [account, 'The broken spring needs repair.', 'en', 'uk', '0']
    terms = [[['broken spring', 'зламана пружина']]]
    service = Mock(root=tmp_path)
    service.preview.return_value = {'estimated_cost': '0', 'language_catalog_sha256': 'b' * 64,
        'terminology': terms, 'terminology_sha256': text_hash(canonical(terms))}
    controller = TranslationController(tmp_path, service=service)
    key = terminology_key(*current[:4], None)
    controller.terminology_selection = (key, canonical(terms))
    title, rate, glossary = Mock(), Mock(), Mock()
    title.GetValue.return_value, rate.GetValue.return_value, glossary.GetValue.return_value = 'Title', '', ''
    controller.preview(*current, title='Title', terminology=terms)
    approvals = []
    def approve(message, *args):
        approvals.append(message)
        if change == 'terms':
            controller.terminology_selection = (key, canonical([[['broken spring', 'пошкоджена пружина']]]))
        elif change == 'clear':
            controller.terminology_selection = None
        else:
            current[1] += ' Changed.'
        return 1
    wx = SimpleNamespace(MessageBox=approve, YES=1, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8)
    begin, report, controls = Mock(), Mock(), Mock()
    _run_callback()(controller, lambda: tuple(current), title, rate, glossary, wx, begin, report, controls)(None)
    assert len(approvals) == 1 and text_hash(canonical(terms)) in approvals[0]
    begin.assert_not_called()
    service.submit.assert_not_called()
    assert 'terminology' in str(report.call_args.args[0]).lower()




@pytest.mark.parametrize('phase', ['modal', 'deferred-worker'])
@pytest.mark.parametrize('change', ['saved-job', 'review-cleared', 'new-preview', 'catalog', 'policy'])
def test_exact_approval_cannot_borrow_replacement_job_or_review(tmp_path, phase, change):
    selected = profile()
    service = Service(tmp_path)
    controller = TranslationController(tmp_path, service=service)
    current = (selected, 'Original source', 'en', 'uk', '1')
    title, rate, glossary = Mock(), Mock(), Mock()
    title.GetValue.return_value, rate.GetValue.return_value, glossary.GetValue.return_value = 'Title', '', GLOSSARY
    controller.preview(*current, title='Title', glossary=GLOSSARY)

    def replace_authority():
        if change == 'saved-job':
            # Exercise the actual callback's enclosing saved-job selection.
            cells = dict(zip(run.__code__.co_freevars, run.__closure__))
            cells['current_job'].cell_contents = 'saved-other-job'
        elif change == 'review-cleared':
            controller.reviewed = None
        elif change == 'new-preview':
            controller.preview(*current, title='Title', glossary=GLOSSARY)
        elif change == 'catalog':
            controller._reviewed_catalog = 'c' * 64
        else:
            controller.task_policy = object()

    approvals = []
    def approve(*args, **kwargs):
        approvals.append(args)
        if phase == 'modal':
            replace_authority()
        return 1

    wx = SimpleNamespace(MessageBox=approve, YES=1, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8)
    begin, report, controls = Mock(), Mock(), Mock()
    run = _run_callback()(controller, lambda: current, title, rate, glossary, wx, begin, report, controls)
    run(None)
    assert len(approvals) == 1
    assert approvals[0][1] == 'Approve exact text transfer'
    if phase == 'modal':
        begin.assert_not_called()
        assert 'Preview the current exact account' in str(report.call_args.args[0])
    else:
        report.assert_not_called()
        begin.assert_called_once()
        operation = begin.call_args.args[1]
        replace_authority()
        with pytest.raises(PermissionError, match='Preview the current exact account'):
            operation()
    assert all(call[0] == 'preview' for call in service.calls)


def test_unchanged_exact_approval_admits_worker_and_original_job(tmp_path):
    service = Service(tmp_path)
    controller = TranslationController(tmp_path, service=service)
    current = (profile(), 'Original source', 'en', 'uk', '1')
    title, rate, glossary = Mock(), Mock(), Mock()
    title.GetValue.return_value, rate.GetValue.return_value, glossary.GetValue.return_value = 'Title', '', GLOSSARY
    controller.preview(*current, title='Title', glossary=GLOSSARY)
    approve = Mock(return_value=1)
    wx = SimpleNamespace(MessageBox=approve, YES=1, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8)
    begin, report, controls = Mock(), Mock(), Mock()
    run = _run_callback()(controller, lambda: current, title, rate, glossary, wx, begin, report, controls)
    run(None)
    approve.assert_called_once()
    report.assert_not_called()
    begin.assert_called_once()
    assert service.calls == [('preview', GLOSSARY)]
    result = begin.call_args.args[1]()
    assert [call[0] for call in service.calls] == ['preview', 'submit', 'resume']
    identity = service.calls[1][2].job_id
    assert result == {'job_id': identity} and service.calls[2] == ('resume', identity)
    assert controller.reviewed is None and controller._reviewed_catalog is None


def test_native_terminology_editor_has_distinct_access_keys_and_spoken_names():
    import ast
    import inspect

    from carr_library.ui.studio_dialog_language import accessible_caption
    from carr_library.ui.translation_labels import UK
    from carr_library.ui.translation_terminology import edit_terminology

    calls = [
        node.args[0].value
        for node in ast.walk(ast.parse(inspect.getsource(edit_terminology)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id in ('field', 'button') and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ]
    assert len(calls) == 11
    keys = [label for label in calls if '&' in label]
    assert len(keys) == 8
    for captions in (keys, [UK[label] for label in keys]):
        assert all(label.count('&') == 1 for label in captions)
        mnemonics = [label.split('&')[1][0].casefold() for label in captions]
        assert len(set(mnemonics)) == len(mnemonics)
        names = [accessible_caption(label) for label in captions]
        assert len(set(names)) == len(names)
        assert all(name and '&' not in name for name in names)


def _terminology_modal_case(monkeypatch, language, scenario, fragments, previous):
    import sys
    from types import ModuleType, SimpleNamespace
    from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption
    from carr_library.ui.translation_labels import UK
    from carr_library.ui.translation_terminology import edit_terminology

    wx = ModuleType('wx')
    widgets, buttons = [], {}
    parent = SimpleNamespace(ui_language=language)
    t = dialog_translator(parent, UK)
    for i, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
            'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY', 'ID_ANY', 'ID_OK', 'ID_CANCEL',
            'EVT_BUTTON', 'EVT_CHOICE')):
        setattr(wx, name, 1 << i)

    class Control:
        def __init__(self, *args, **kwargs):
            self.name = ''
            self.value, self.label = kwargs.get('value', ''), kwargs.get('label', '')
            self.items, self.selection, self.handlers = list(kwargs.get('choices', [])), -1, {}
        def SetName(self, v): self.name = v
        def SetSelection(self, v): self.selection = v
        def GetSelection(self): return self.selection
        def ChangeValue(self, v): self.value = v
        def GetValue(self): return self.value
        def SetItems(self, v): self.items = list(v)
        def Bind(self, event, action): self.handlers[event] = action
        def Add(self, *args): pass
        def SetSizer(self, *args): pass
        def SetEscapeId(self, *args): pass
        def SetFocus(self): pass
        def Destroy(self): self.destroyed = True

    def action(label):
        buttons[t(label)].handlers[wx.EVT_BUTTON](None)

    def field(label):
        return next(w for w in widgets if w.name == accessible_caption(t(label)))

    class Dialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.code, self.calls = None, 0
        def EndModal(self, code):
            self.calls += 1
            if scenario == 'retry' and self.calls == 1:
                raise RuntimeError('Synthetic native dismissal failure')
            self.code = code
            if code == wx.ID_OK and scenario == 'reentrant-clear':
                action('C&lear terms')
        def ShowModal(self):
            if scenario == 'implicit':
                field('Exact &source phrase').ChangeValue('steel plate')
                field('Approved &target phrase').ChangeValue('сталева пластина')
                return wx.ID_OK
            if scenario == 'clear-approved':
                action('C&lear terms')
            action('Acce&pt terminology')
            if scenario == 'retry':
                assert self.code is None
                assert 'Synthetic native dismissal failure' in field('Terminology status').value
                action('Acce&pt terminology')
            if scenario == 'late-clear':
                action('C&lear terms')
            elif scenario == 'late-remove':
                field('Reviewed ter&ms').SetSelection(0)
                action('&Remove selected term')
            elif scenario == 'late-add':
                field('Exact &source phrase').ChangeValue('steel plate')
                field('Approved &target phrase').ChangeValue('сталева пластина')
                action('&Add term')
            return self.code

    wx.Dialog = Dialog
    for name in ('BoxSizer', 'StaticText', 'Choice', 'TextCtrl', 'ListBox', 'Button'):
        def make(*args, _kind=name, **kwargs):
            w = Control(*args, **kwargs)
            widgets.append(w)
            if _kind == 'Button':
                buttons[w.label] = w
            return w
        setattr(wx, name, make)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return edit_terminology(parent, t, fragments, previous)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('scenario', ['late-clear', 'late-remove', 'late-add', 'reentrant-clear',
                                    'implicit', 'retry', 'clear-approved'])
def test_terminology_modal_settlement_retains_exact_saved_review(tmp_path, monkeypatch, language, scenario):
    import json
    from copy import deepcopy
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation_structure import capture_library, source_text
    from carr_library.assistant.translation import terminology_fragments, translation_approval
    from carr_library.providers import ProviderProfile, HYMT_CONTEXT_MODEL
    from carr_library.ui.translation_terminology import checked_terms

    root = tmp_path / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Retained terminology source')
    book = app.add_text(workspace, 'Original Ω',
        'The broken spring needs repair. Keep the exact manual and the steel plate in the original document.')
    selection = [{'workspace': workspace, 'edition': book['edition'], 'kind': 'document',
                  'first': 1, 'last': None}]
    document = capture_library(app, selection)
    value = source_text(document)
    profile = ProviderProfile('local-translator', 'Local Hy-MT3', 'libretranslate-local',
        'http://127.0.0.1:55123', HYMT_CONTEXT_MODEL, ('translation',), local=True)
    fragments = terminology_fragments(profile, value, structure=document)
    terms = [None] * len(fragments)
    index = next(i for i, row in enumerate(fragments) if 'broken spring' in row['text'])
    terms[index] = [['broken spring', 'зламана пружина']]
    terms = checked_terms(fragments, terms)
    approval = translation_approval(profile, value, 'en', 'uk', 0, structure=document, terminology=terms)
    review = tmp_path / 'saved-review.json'
    review.write_text(json.dumps({'document': document, 'fragments': fragments, 'terms': terms,
                                 'request_hashes': approval.request_hashes}, ensure_ascii=False), encoding='utf-8')
    before = review.read_bytes()
    saved = json.loads(before)
    reopened = LibraryApp(root)
    restored = capture_library(reopened, selection)
    assert restored == saved['document']
    fragments = terminology_fragments(profile, source_text(restored), structure=restored)
    assert fragments == saved['fragments']
    previous = deepcopy(saved['terms'])

    accepted, result = _terminology_modal_case(monkeypatch, language, scenario, fragments, previous)
    if scenario == 'implicit':
        assert (accepted, result) == (False, None)
    elif scenario == 'clear-approved':
        assert accepted and result is None
    else:
        assert accepted and result == saved['terms']
        current = translation_approval(profile, source_text(restored), 'en', 'uk', 0,
                                       structure=restored, terminology=result)
        assert list(current.request_hashes) == saved['request_hashes']
    assert previous == saved['terms'] and review.read_bytes() == before
