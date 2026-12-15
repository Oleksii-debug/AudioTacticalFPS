"""Real restored-choice validation/publication behind controlled native widgets."""
from dataclasses import replace
import json

import pytest

from carr_library.provider_preferences import (
    SCOPE_FILENAME, ProfileChoice, ProviderPreferences, ProviderPreferenceStore)
from carr_library.providers import ProfileStore, ProviderError, ProviderProfile
from tests.ui.test_api_connections_locale import settings
from tests.ui.test_provider_preferences_dialog import FIRST, SECOND


def retained(view):
    origin = view.controller.root.parent / 'retained-origin'
    origin.mkdir()
    profiles = ProfileStore(origin / 'api-connections.json', view.controller.store.vault)
    old = profiles.save(ProviderProfile('previous-account', 'Previous account', 'openai-compatible',
        'http://127.0.0.1:19099/v1', 'previous-model', ('llm',), local=True))
    store = ProviderPreferenceStore(origin, profiles)
    choice = ProfileChoice.of(old)
    original = ProviderPreferences('HYBRID', (choice,), (('llm', choice),))
    snapshot = store.save(original)
    store.save(original, project='workspace-a', expected_token=snapshot.token)
    raw = store.path.read_bytes()
    view.controller.preferences.path.write_bytes(raw)
    return raw


def install_pickers(view, monkeypatch, *, decisions=(True, True), cancel_accounts=False,
                    before_apply=None):
    remaining = list(decisions)
    selections = [[0], [1]]
    class Multiple(view.wx.SingleChoiceDialog):
        def SetSelections(self, values):
            assert values == [], 'A restored account must not be silently selected.'
        def ShowModal(self):
            return view.wx.ID_CANCEL if cancel_accounts else view.wx.ID_OK
        def GetSelections(self):
            return selections.pop(0)
    monkeypatch.setattr(view.wx, 'MultiChoiceDialog', Multiple, raising=False)
    def question(*args):
        view.questions.append(args)
        assert args[2] & view.wx.NO_DEFAULT
        if len(view.questions) == 2 and before_apply is not None:
            before_apply()
        return view.wx.YES if remaining.pop(0) else view.wx.ID_CANCEL
    monkeypatch.setattr(view.wx, 'MessageBox', question)


def click_review(view, language):
    view.click('Review restored choices' if language == 'en' else
               'Переглянути відновлені налаштування')


def no_authority(view):
    assert not view.transport.calls and not view.frame.jobs
    assert not (view.controller.root / 'api-task-reviews').exists()
    assert not (view.controller.root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_ordinary_save_preserves_all_inactive_scopes_and_focuses_recovery_guidance(settings, language):
    def inspect(view):
        original = retained(view)
        profiles_before = view.controller.store.path.read_bytes()
        assert set(json.loads(original)['projects']) == {'library', 'workspace-a'}
        view.click('Connection preferences' if language == 'en' else 'Налаштування підключень')
        message = ('Restored provider choices are inactive. Use Review restored choices before saving settings.'
                   if language == 'en' else
                   'Відновлені налаштування підключень неактивні. Перед збереженням скористайтеся дією '
                   '«Переглянути відновлені налаштування».')
        assert view.dialog.status.value == message and view.dialog.status.focused
        assert view.controller.preferences.path.read_bytes() == original
        assert view.controller.store.path.read_bytes() == profiles_before
        for project in ('library', 'workspace-a'):
            snapshot = view.controller.preferences.load(project)
            assert snapshot.restored_inactive and snapshot.preferences == ProviderPreferences()
        assert not (view.controller.root / SCOPE_FILENAME).exists()
        assert not view.questions
        no_authority(view)
    settings(language, inspect, profiles=(FIRST, SECOND), choices=[0, 0, 2])


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_each_scope_rebinds_only_explicit_current_mode_and_accounts(settings, monkeypatch, language):
    def inspect(view):
        before = retained(view)
        restored = view.controller.preferences.load()
        assert restored.preferences == ProviderPreferences() and restored.restored_inactive
        assert view.controller.preferences.path.read_bytes() == before
        profiles_before = view.controller.store.path.read_bytes()
        install_pickers(view, monkeypatch)
        click_review(view, language)
        reopened = ProviderPreferenceStore(view.controller.root, view.controller.store)
        assert reopened.load().preferences == ProviderPreferences(
            'LOCAL_ONLY', (ProfileChoice.of(FIRST),), (('llm', ProfileChoice.of(FIRST)),))
        assert reopened.load('workspace-a').preferences == ProviderPreferences(
            'HYBRID', (ProfileChoice.of(SECOND),), (('llm', ProfileChoice.of(SECOND)),))
        assert reopened.path.read_bytes() != before
        value = json.loads(reopened.path.read_text())
        assert value['library_root'] == str(view.controller.root)
        assert view.controller.store.path.read_bytes() == profiles_before
        assert len(view.questions) == 2 and view.dialog.status.focused
        assert FIRST.name in view.questions[1][0] and SECOND.name in view.questions[1][0]
        assert 'LOCAL_ONLY' in view.questions[1][0] and 'HYBRID' in view.questions[1][0]
        no_authority(view)
    settings(language, inspect, profiles=(FIRST, SECOND), choices=[0, 2, 2, 3])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stop', ['initial_no', 'mode_cancel', 'accounts_cancel', 'keep_original', 'final_no'])
def test_any_no_or_cancel_keeps_entire_retained_document(settings, monkeypatch, language, stop):
    def inspect(view):
        before = retained(view)
        decisions = (False,) if stop == 'initial_no' else (True, False) if stop == 'final_no' else (True,)
        install_pickers(view, monkeypatch, decisions=decisions, cancel_accounts=stop == 'accounts_cancel')
        click_review(view, language)
        assert view.controller.preferences.path.read_bytes() == before
        assert view.dialog.status.focused
        restored = view.controller.preferences.load()
        assert restored.preferences == ProviderPreferences() and restored.restored_inactive
        no_authority(view)
    choices = ([] if stop == 'initial_no' else [None] if stop == 'mode_cancel' else
               [0] if stop == 'accounts_cancel' else [0, 0] if stop == 'keep_original' else [0, 2, 2, 3])
    settings(language, inspect, profiles=(FIRST, SECOND), choices=choices)


@pytest.mark.parametrize('change', ['library', 'preferences', 'profile'])
def test_recovery_rechecks_exact_file_library_and_accounts_after_final_confirmation(
        settings, monkeypatch, change):
    def inspect(view):
        before = retained(view)
        expected = [before]
        def mutate():
            if change == 'library':
                from types import SimpleNamespace
                view.frame.library = SimpleNamespace(root=view.controller.root)
            elif change == 'preferences':
                value = json.loads(before)
                value['projects']['library']['mode'] = 'LOCAL_ONLY'
                expected[0] = json.dumps(value).encode()
                view.controller.preferences.path.write_bytes(expected[0])
            else:
                view.controller.store.save(replace(FIRST, name='Changed after choice'))
        install_pickers(view, monkeypatch, before_apply=mutate)
        click_review(view, 'en')
        assert view.controller.preferences.path.read_bytes() == expected[0]
        assert 'changed' in view.dialog.status.value and view.dialog.status.focused
        no_authority(view)
    settings('en', inspect, profiles=(FIRST, SECOND), choices=[0, 2, 2, 3])


def test_clearing_retained_defaults_requires_explicit_choices_and_final_yes(settings, monkeypatch):
    def inspect(view):
        retained(view)
        install_pickers(view, monkeypatch)
        click_review(view, 'en')
        assert view.controller.preferences.load().preferences.defaults == ()
        assert view.controller.preferences.load('workspace-a').preferences.defaults == ()
        assert view.questions[1][0].count('llm: no default') == 2
        no_authority(view)
    settings('en', inspect, profiles=(FIRST, SECOND), choices=[0, 1, 0, 1])
