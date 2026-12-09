"""Actual restored settings for the additive native observer's strict oracle.

These source cases exercise production backup/restore and reviewed publication.
They do not replace the required Windows keyboard/NVDA execution of the helper.
"""
from dataclasses import replace
import importlib.util
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest

from carr_library.provider_preferences import (
    SCOPE_FILENAME, ProfileChoice, ProviderPreferences, ProviderPreferenceStore)
from carr_library.provider_preference_transfer import apply_restored_preferences, review_restored_preferences
from carr_library.providers import ProfileStore, ProviderProfile, ProviderGateway, WindowsCredentialVault


spec = importlib.util.spec_from_file_location('native_preference_recovery_oracle',
    Path(__file__).with_name('native_provider_preference_recovery_journey.py'))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def prohibited(*args, **kwargs):
        pytest.fail('A passive preference recovery attempted a request or credential operation.')
    for name in ('getaddrinfo', 'create_connection'):
        monkeypatch.setattr(socket, name, prohibited)
    monkeypatch.setattr(ProviderGateway, 'perform', prohibited)
    for name in ('get', 'put', 'delete'):
        monkeypatch.setattr(WindowsCredentialVault, name, prohibited)


@pytest.fixture
def retained(tmp_path):
    return probe.fixture(tmp_path / 'fixture')


def rebind(data):
    profiles = ProfileStore(data['restored'] / 'api-connections.json')
    current = profiles.save(ProviderProfile('fresh-current-account', probe.CURRENT_ACCOUNT,
        'openai-compatible', 'http://127.0.0.1:8123/v1', 'current-synthetic', ('llm',), local=True))
    reviewed = review_restored_preferences(data['restored'])
    selected = ProfileChoice.of(current)
    choices = tuple((scope, ProviderPreferences(
        'LOCAL_ONLY' if scope == 'library' else 'HYBRID', (selected,), (('llm', selected),)))
        for scope, _ in reviewed.projects)
    apply_restored_preferences(reviewed, choices)
    return current


def test_fixture_uses_actual_verified_backup_and_keeps_old_authority_out(retained):
    probe.verify_inert(retained)
    reviewed = review_restored_preferences(retained['restored'])
    assert reviewed.source_library_root == str(retained['source'])
    assert set(dict(reviewed.projects)) == {'library', retained['project']}
    assert (retained['source'] / 'api-operations.sqlite').exists()
    assert not (retained['restored'] / 'api-operations.sqlite').exists()
    assert not (retained['restored'] / 'api-connections.json').exists()
    assert (retained['source'] / SCOPE_FILENAME).is_file()
    assert not list(retained['archive'].rglob(SCOPE_FILENAME))
    assert not (retained['restored'] / SCOPE_FILENAME).exists()
    for project in ('library', retained['project']):
        snapshot = ProviderPreferenceStore(retained['restored']).load(project)
        assert snapshot.restored_inactive and snapshot.preferences == ProviderPreferences()
        assert snapshot.library_scope is None


def test_exact_real_rebind_and_reopened_source_pass_native_result_oracle(retained):
    current = rebind(retained)
    result = probe.verify_result(retained, current)
    assert result['scopes'] == {'library': 'LOCAL_ONLY', retained['project']: 'HYBRID'}
    assert result['current_profile_id'] == current.id
    assert result['source_and_backup_unchanged'] and result['original_text_exact']
    assert result['request_authority_created'] is False


@pytest.mark.parametrize('fault', ['retained-bytes', 'active-settings', 'live-scope', 'ledger',
                                  'task-review', 'source', 'backup'])
def test_inert_oracle_refuses_mutation_or_unreviewed_activation(retained, fault):
    root = retained['restored']
    if fault == 'retained-bytes':
        (root / 'api-preferences.json').write_bytes(retained['raw'] + b'\n')
    elif fault == 'active-settings':
        rebind(retained)
    elif fault == 'live-scope':
        (root / SCOPE_FILENAME).write_bytes((retained['source'] / SCOPE_FILENAME).read_bytes())
    elif fault == 'ledger':
        (root / 'api-operations.sqlite').touch()
    elif fault == 'task-review':
        (root / 'api-task-reviews').mkdir()
    elif fault == 'source':
        (retained['source'] / 'unexpected.txt').write_text('unexpected')
    else:
        (retained['archive'] / 'unexpected.txt').write_text('unexpected')
    with pytest.raises(AssertionError):
        probe.verify_inert(retained)


@pytest.mark.parametrize('fault', ['mode', 'defaults', 'account', 'extra-scope',
                                  'ledger', 'task-review', 'source', 'backup'])
def test_completed_oracle_refuses_wrong_choices_extra_authority_or_changed_inputs(retained, fault):
    current = rebind(retained)
    root = retained['restored']
    store = ProviderPreferenceStore(root)
    saved = store.load()
    if fault == 'mode':
        store.save(replace(saved.preferences, mode='HYBRID'), expected_token=saved.token)
    elif fault == 'defaults':
        store.save(replace(saved.preferences, defaults=()), expected_token=saved.token)
    elif fault == 'account':
        ProfileStore(root / 'api-connections.json').save(replace(current, name='Changed after review'))
    elif fault == 'extra-scope':
        store.save(saved.preferences, project='unreviewed', expected_token=saved.token)
    elif fault == 'ledger':
        (root / 'api-operations.sqlite').touch()
    elif fault == 'task-review':
        (root / 'api-task-reviews').mkdir()
    elif fault == 'source':
        (retained['source'] / 'unexpected.txt').write_text('unexpected')
    else:
        (retained['archive'] / 'unexpected.txt').write_text('unexpected')
    with pytest.raises(AssertionError):
        probe.verify_result(retained, current)


@pytest.mark.parametrize('fault', [None, 'preselected', 'space-ignored'])
def test_current_account_keys_observe_live_checks_before_dialog_result(fault):
    state = SimpleNamespace(checked=fault == 'preselected', shown=True, keys=[], checks=[])

    class CheckListBox:
        def GetCount(self):
            return 1

        def IsChecked(self, index):
            assert index == 0
            return state.checked

        def GetSelections(self):
            raise AssertionError('The checklist caret is not the selected account.')

    class Dialog:
        def GetSelections(self):
            raise AssertionError('The dialog result is cached until OK.')

    control, dialog = CheckListBox(), Dialog()
    wx = SimpleNamespace(ListBox=CheckListBox, CheckListBox=CheckListBox,
                         WXK_HOME=1, WXK_SPACE=2, WXK_RETURN=3)

    def wait(predicate, label):
        yield predicate, label

    def tab_to(target):
        assert target is control
        yield lambda: True, 'native focus'

    def press(key):
        state.keys.append(key)
        if key == wx.WXK_SPACE and fault != 'space-ignored':
            state.checked = True
        if key == wx.WXK_RETURN:
            state.shown = False

    o = SimpleNamespace(children=lambda parent: [control], tab_to=tab_to,
        press=press, tick=lambda label: wait(lambda: True, label), wait=wait,
        shown=lambda parent: state.shown)

    def run():
        for predicate, label in probe.allow_current_account(o, wx, dialog,
                lambda name, passed: state.checks.append((name, passed))):
            assert predicate(), label

    if fault:
        with pytest.raises(AssertionError, match='reviewed accounts'):
            run()
        assert wx.WXK_RETURN not in state.keys
    else:
        run()
        assert state.keys == [wx.WXK_HOME, wx.WXK_SPACE, wx.WXK_RETURN]
        assert state.checks == [('current account starts unselected', True)]
        assert not state.shown
