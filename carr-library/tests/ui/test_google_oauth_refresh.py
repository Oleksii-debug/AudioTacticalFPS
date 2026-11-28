"""Actual OAuth form/store/handler logic with inert native controls."""
import ast
from dataclasses import replace
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.providers import ProviderError
from carr_library.ui import google_oauth as oauth_ui
from tests.test_google_oauth_refresh import (
    CLIENT, CLIENT_SECRET, REFRESH, ENDPOINT, Vault, profile, environment, clock)


class Control:
    def __init__(self, owner, *, label='', style=0):
        self.owner, self.label, self.style = owner, label, style
        self.name, self.value, self.enabled = '', '', True
        self.cleared = []
        owner.controls.append(self)

    def SetName(self, value):
        self.name = value

    def SetValue(self, value):
        self.value = value

    def GetValue(self):
        if not self.owner.alive:
            raise RuntimeError('Native control is gone')
        return self.value

    def ChangeValue(self, value):
        if not self.owner.alive:
            raise RuntimeError('Native control is gone')
        self.value = value
        self.cleared.append(value)

    def Enable(self, value):
        self.enabled = value

    def Wrap(self, width):
        self.width = width


class Form:
    def __init__(self, wx, parent, **options):
        self.wx, self.parent, self.options = wx, parent, options
        self.controls, self.alive, self.destroy_calls = [], True, 0
        wx.forms.append(self)

    def CreateButtonSizer(self, flags):
        self.buttons = flags
        return object()

    def SetSizer(self, value):
        self.sizer = value

    def ShowModal(self):
        for control in self.controls:
            if control.name == 'Google Desktop app client ID':
                control.value = CLIENT
            elif control.name.startswith('Google Desktop app client secret'):
                control.value = CLIENT_SECRET
            elif control.name == 'Authorized Google refresh token':
                control.value = REFRESH + '_FORM'
            elif control.name == 'Explicit same-account renewal':
                self.wx.checkbox_initial.append((control.value, control.enabled))
                control.value = self.wx.preserve
        self.wx.on_form(self)
        return self.wx.form_result

    def Destroy(self):
        self.destroy_calls += 1
        if not self.alive:
            raise RuntimeError('Native form is gone')
        self.alive = False


class Wx:
    DEFAULT_DIALOG_STYLE, RESIZE_BORDER, VERTICAL = 1, 2, 4
    ALL, EXPAND, TE_PASSWORD = 8, 16, 32
    OK, CANCEL, ID_OK, ID_CANCEL = 64, 128, 256, 512
    YES_NO, NO_DEFAULT, ICON_QUESTION = 1024, 2048, 4096
    YES, NO = 8192, 16384

    def __init__(self):
        self.forms, self.questions, self.checkbox_initial = [], [], []
        self.form_result, self.answer, self.preserve = self.ID_OK, self.YES, False
        self.on_form = lambda form: None
        self.on_confirm = lambda form: None

    def Dialog(self, parent, **options):
        return Form(self, parent, **options)

    def StaticText(self, parent, *, label):
        return Control(parent, label=label)

    def TextCtrl(self, parent, *, style):
        return Control(parent, style=style)

    def CheckBox(self, parent, *, label):
        return Control(parent, label=label)

    def BoxSizer(self, flags):
        return SimpleNamespace(Add=lambda *args: None)

    def MessageBox(self, text, title, style, parent):
        self.questions.append((text, title, style, parent))
        self.on_confirm(parent)
        return self.answer


def form_environment(tmp_path, clock):
    h = environment(tmp_path, clock)
    h.frame = SimpleNamespace(library=SimpleNamespace(root=h.root), _closing=False)
    h.parent, h.wx = object(), Wx()
    h.vault.reads.clear()
    h.vault.writes.clear()
    h.vault.deletes.clear()
    return h


def show(h):
    return oauth_ui.show_google_refresh(h.parent, h.frame, h.store, h.selected, wx_module=h.wx)


def secrets_were_cleared(h):
    form = h.wx.forms[0]
    fields = [control for control in form.controls if control.style == h.wx.TE_PASSWORD]
    assert len(fields) == 2
    assert all(control.value == '' and control.cleared == [''] for control in fields)
    assert form.destroy_calls == 1 and not form.alive


@pytest.mark.parametrize('preserve', (False, True))
def test_actual_form_defaults_no_masks_secrets_and_only_explicit_same_account_retains_identity(
        tmp_path, clock, preserve):
    h = form_environment(tmp_path, clock)
    h.wx.preserve = preserve
    before = h.store.path.read_bytes()
    saved = show(h)
    assert h.wx.checkbox_initial == [(False, True)]
    question, title, style, parent = h.wx.questions[0]
    assert style & h.wx.NO_DEFAULT and style & h.wx.YES_NO
    assert parent is h.wx.forms[0] and 'oauth2.googleapis.com/token' in question
    assert CLIENT_SECRET not in question and REFRESH not in question
    assert (saved.credential_ref == h.selected.credential_ref) is preserve
    assert (saved.fingerprint == h.selected.fingerprint) is preserve
    assert (h.store.path.read_bytes() == before) is preserve
    assert len(h.vault.writes) == 1 and not h.vault.reads
    assert not h.transport.exchanges and not h.transport.calls
    secrets_were_cleared(h)


@pytest.mark.parametrize('decision', ('form-cancel', 'confirmation-no', 'confirmation-cancel'))
def test_form_or_default_confirmation_refusal_never_reads_or_writes_any_credential(
        tmp_path, clock, decision):
    h = form_environment(tmp_path, clock)
    before, values = h.store.path.read_bytes(), dict(h.vault.values)
    if decision == 'form-cancel':
        h.wx.form_result = h.wx.ID_CANCEL
    else:
        h.wx.answer = h.wx.NO if decision == 'confirmation-no' else h.wx.ID_CANCEL
    assert show(h) is None
    assert h.store.path.read_bytes() == before and h.vault.values == values
    assert not h.vault.reads and not h.vault.writes and not h.vault.deletes
    assert len(h.wx.questions) == (0 if decision == 'form-cancel' else 1)
    secrets_were_cleared(h)


@pytest.mark.parametrize('boundary', ('form', 'confirmation'))
@pytest.mark.parametrize('change', ('library-object', 'library-root', 'root-replaced', 'profile', 'closing'))
def test_real_root_profile_and_close_changes_revoke_the_captured_form_without_vault_access(
        tmp_path, clock, boundary, change):
    h = form_environment(tmp_path, clock)
    prior_values = dict(h.vault.values)
    prior_file = h.store.path.read_bytes()
    original_library = h.frame.library
    def mutate(form):
        if change == 'library-object':
            h.frame.library = SimpleNamespace(root=h.root)
        elif change == 'library-root':
            original_library.root = tmp_path / 'different-library'
        elif change == 'root-replaced':
            old = h.root.with_name('prior-library')
            h.root.rename(old)
            h.root.mkdir()
            h.store.path.write_bytes(prior_file)
        elif change == 'profile':
            h.store.save(replace(h.selected, name='Different reviewed account'))
        else:
            h.frame._closing = True
    if boundary == 'form':
        h.wx.on_form = mutate
    else:
        h.wx.on_confirm = mutate
    with pytest.raises(ProviderError, match='library or account changed'):
        show(h)
    assert h.vault.values == prior_values
    assert not h.vault.reads and not h.vault.writes and not h.vault.deletes
    assert len(h.wx.questions) == (0 if boundary == 'form' else 1)
    assert not h.transport.exchanges and not h.transport.calls
    if change != 'profile':
        assert h.store.path.read_bytes() == prior_file
    secrets_were_cleared(h)


@pytest.mark.parametrize('change', ('closing', 'profile'))
def test_actual_before_commit_guard_removes_only_new_reference_after_a_late_scope_change(
        tmp_path, clock, change):
    h = form_environment(tmp_path, clock)
    old_values, old_file = dict(h.vault.values), h.store.path.read_bytes()
    def after_real_vault_write():
        if change == 'closing':
            h.frame._closing = True
        else:
            import json
            from dataclasses import asdict
            competing = replace(h.selected, name='Concurrent profile')
            h.store.path.write_text(json.dumps({'version': 1, 'profiles': [asdict(competing)]}),
                                    encoding='utf-8')
    h.vault.on_put = after_real_vault_write
    with pytest.raises(ProviderError, match='library or account changed'):
        show(h)
    assert h.vault.values == old_values and len(h.vault.writes) == len(h.vault.deletes) == 1
    assert h.vault.deletes[0][0] != h.selected.credential_ref
    assert h.store.profiles()[0].credential_ref == h.selected.credential_ref
    if change == 'closing':
        assert h.store.path.read_bytes() == old_file
    else:
        assert h.store.profiles()[0].name == 'Concurrent profile'
    secrets_were_cleared(h)


def test_disconnected_profile_has_unchecked_disabled_same_account_and_cannot_forge_preservation(
        tmp_path, clock):
    h = form_environment(tmp_path, clock)
    h.selected = h.store.save(replace(h.selected, credential_ref=None))
    h.vault.writes.clear()
    h.vault.deletes.clear()
    h.wx.preserve = True
    with pytest.raises(ProviderError, match='existing connected profile'):
        show(h)
    assert h.wx.checkbox_initial == [(False, False)]
    assert not h.wx.questions and not h.vault.reads and not h.vault.writes
    secrets_were_cleared(h)


def current_handler(frame, controller):
    path = Path(importlib.util.find_spec('carr_library.ui.api_connections').origin)
    tree = ast.parse(path.read_text(encoding='utf-8'))
    rows = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
            and node.name == 'google_refresh']
    assert len(rows) == 1
    namespace = {'__package__': 'carr_library.ui', 'frame': frame, 'controller': controller}
    exec(compile(ast.Module(body=rows, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace['google_refresh']


class Parent:
    def __init__(self, selected):
        self.alive, self.selected_value, self.refreshes = True, selected, 0
        self.messages, self.focuses, self.status_alive = [], [], True
        self.status = SimpleNamespace(SetValue=self.message, SetFocus=lambda: self.focuses.append(True))

    def __bool__(self):
        return self.alive

    def selected(self):
        return self.selected_value

    def refresh(self):
        self.refreshes += 1

    def message(self, text):
        if not self.status_alive:
            raise RuntimeError('Native status is gone')
        self.messages.append(text)


def test_actual_api_connections_handler_forwards_exact_current_store_and_reports_committed_result(
        tmp_path, clock, monkeypatch):
    h = form_environment(tmp_path, clock)
    parent = Parent(h.selected)
    original = oauth_ui.show_google_refresh
    calls = []
    def actual_form(given_parent, frame, store, selected):
        calls.append((given_parent, frame, store, selected))
        return original(given_parent, frame, store, selected, wx_module=h.wx)
    monkeypatch.setattr(oauth_ui, 'show_google_refresh', actual_form)
    current_handler(h.frame, SimpleNamespace(store=h.store))(parent, None)
    assert calls == [(parent, h.frame, h.store, h.selected)]
    assert parent.refreshes == 1 and parent.focuses == [True]
    assert len(parent.messages) == 1 and 'No token exchange or translation was sent' in parent.messages[0]
    assert REFRESH not in parent.messages[0] and CLIENT_SECRET not in parent.messages[0]
    assert len(h.vault.writes) == 1 and not h.transport.calls
    secrets_were_cleared(h)


@pytest.mark.parametrize('closing', ('frame', 'dialog', 'status'))
def test_actual_handler_does_not_replace_scope_failure_with_a_destroyed_native_presentation_error(
        tmp_path, clock, monkeypatch, closing):
    h = form_environment(tmp_path, clock)
    parent = Parent(h.selected)
    original = ProviderError('The selected library or account changed.')
    observed = []
    def failed_form(*args):
        observed.append(original)
        if closing == 'frame':
            h.frame._closing = True
        elif closing == 'dialog':
            parent.alive = False
        else:
            parent.status_alive = False
        raise original
    monkeypatch.setattr(oauth_ui, 'show_google_refresh', failed_form)
    assert current_handler(h.frame, SimpleNamespace(store=h.store))(parent, None) is None
    assert observed == [original] and not parent.messages and not parent.focuses
    assert parent.refreshes == 0 and not h.vault.writes and not h.vault.reads


@pytest.mark.parametrize('wrong', ('adapter', 'store'))
def test_wrong_provider_or_library_store_is_refused_before_any_native_form(tmp_path, clock, wrong):
    h = form_environment(tmp_path, clock)
    if wrong == 'adapter':
        h.selected = replace(h.selected, provider='google-translation-v2',
                             endpoint='https://translation.googleapis.com/language/translate/v2',
                             model='nmt', credential_ref=None)
    else:
        h.store.path = tmp_path / 'wrong-api-connections.json'
    with pytest.raises(ProviderError):
        show(h)
    assert not h.wx.forms and not h.wx.questions and not h.vault.reads and not h.vault.writes


def test_secret_cleanup_preserves_original_error_when_host_already_destroyed_the_form(tmp_path, clock):
    h = form_environment(tmp_path, clock)
    original = InterruptedError('Original forced-close interruption')
    def close_during_modal(form):
        form.alive = False
        raise original
    h.wx.on_form = close_during_modal
    with pytest.raises(InterruptedError) as caught:
        show(h)
    assert caught.value is original and h.wx.forms[0].destroy_calls == 1
    assert not h.vault.writes and not h.vault.reads and not h.wx.questions


def test_confirmation_cannot_swap_captured_secret_fields_or_same_account_decision(tmp_path, clock):
    h = form_environment(tmp_path, clock)
    def change_inert_controls(form):
        for control in form.controls:
            if control.name == 'Authorized Google refresh token':
                control.value = 'UNREVIEWED_OTHER_GRANT'
            elif control.name == 'Explicit same-account renewal':
                control.value = True
    h.wx.on_confirm = change_inert_controls
    saved = show(h)
    from carr_library.google_oauth import parse_credential
    stored = parse_credential(h.vault.values[saved.credential_ref, saved.credential_binding], ENDPOINT)
    assert stored.refresh_token == REFRESH + '_FORM'
    assert saved.credential_ref != h.selected.credential_ref
    secrets_were_cleared(h)
