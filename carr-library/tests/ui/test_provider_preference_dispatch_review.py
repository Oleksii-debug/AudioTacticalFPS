"""Regression cases for observed preference integration defects.

All service, policy, ledger and UI handlers are real. Existing controlled
widgets, fake Vault and in-process transport prevent external calls. These
cases do not claim native Windows or actual-provider qualification.
"""
import pytest
import json
from dataclasses import replace

from carr_library.provider_preferences import (
    ProfileChoice, ProviderPreferences, ProviderPreferenceStore)
from carr_library.providers import ProviderError, ProviderRequest
from tests.assistant.test_translation import ready, text_calls
from tests.e2e.test_provider_preferences import context
from tests.ui import test_translation_locale as locale_fixture


def test_ordinary_translation_entry_respects_persisted_local_only(tmp_path, monkeypatch):
    service, remote, vault, transport = ready.__wrapped__(tmp_path, monkeypatch)
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    preferences.save(ProviderPreferences('LOCAL_ONLY', (ProfileChoice.of(remote),),
        (('translation', ProfileChoice.of(remote)),)))
    before = preferences.path.read_bytes()
    # Keep the actual ordinary show_translation construction and handlers;
    # replace only the existing fixture's presentation-only service with the
    # real typed translation service and its already fake transport.
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)

    def inspect(view):
        view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
        view.click('Preview')
        view.click('Translate / resume')
        view.drain()
        assert not text_calls(transport), 'Ordinary translation ignored the saved LOCAL_ONLY mode.'
        assert not service.list(), 'LOCAL_ONLY created an approved remote translation job.'
        assert preferences.path.read_bytes() == before

    # Approving text transfer is not an implicit network-mode override.
    open_view('en', inspect, approve=lambda *args: True)


def test_mode_change_after_review_is_checked_before_dispatch(tmp_path):
    controller, remote, vault, transport = context.__wrapped__(tmp_path)
    controller.preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(remote),),
        (('llm', ProfileChoice.of(remote)),)))
    profile, policy = controller.preferences.task('llm')
    changed = []

    def cancellation_observer():
        if not changed:
            current = controller.preferences.load()
            controller.preferences.save(ProviderPreferences('LOCAL_ONLY'),
                expected_token=current.token)
            changed.append(True)
        return False

    output = tmp_path / 'result.txt'
    with pytest.raises((ProviderError, InterruptedError)):
        controller.run(profile, ProviderRequest('llm', 'Public synthetic review text'),
            output, approved=True, estimate_micros=0, task_policy=policy,
            cancelled=cancellation_observer)
    assert changed and controller.preferences.load().preferences.mode == 'LOCAL_ONLY'
    assert not transport.calls, 'A stale reviewed policy reached the transport.'
    assert not output.exists()


@pytest.mark.parametrize('mode,index', [('APPROVED_REMOTE', 1), ('HYBRID', 2)])
def test_ordinary_translation_requires_explicit_mode_override_then_exact_data_consent(
        tmp_path, monkeypatch, mode, index):
    service, remote, vault, transport = ready.__wrapped__(tmp_path, monkeypatch)
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    preferences.save(ProviderPreferences('LOCAL_ONLY', (ProfileChoice.of(remote),),
        (('translation', ProfileChoice.of(remote)),)))
    original = preferences.path.read_bytes()
    calls = len(transport.calls)
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)
    def inspect(view):
        assert len(transport.calls) == calls
        view.click('Task network mode')
        assert len(transport.calls) == calls and preferences.path.read_bytes() == original
        view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
        view.click('Preview')
        assert not text_calls(transport)
        view.click('Translate / resume')
        view.drain()
        assert len(text_calls(transport)) == 1 and text_calls(transport)[0][1] == remote.id
        path, = (service.root / 'api-task-reviews').glob('*.json')
        record = json.loads(path.read_text())
        assert record['mode'] == mode and record['explicit_override'] is True
        assert record['call_approval_mode'] == 'APPROVED_REMOTE'
        assert preferences.path.read_bytes() == original
    open_view('en', inspect, choices=[index])


def test_ordinary_translation_uses_exact_workspace_default_over_library_and_first_account(
        tmp_path, monkeypatch):
    from carr_library.assistant.translation import language_approval
    service, first, vault, transport = ready.__wrapped__(tmp_path, monkeypatch)
    second = service.profiles.save(replace(first, id='selected-second',
        name='Z selected workspace account', credential_ref=None), secret='synthetic-reconnected-key')
    service.refresh_languages(second, approval=language_approval(second))
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    saved = preferences.save(ProviderPreferences('LOCAL_ONLY', (ProfileChoice.of(first),),
        (('translation', ProfileChoice.of(first)),)))
    preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(second),),
        (('translation', ProfileChoice.of(second)),)), project='workspace-a', expected_token=saved.token)
    original = preferences.path.read_bytes()
    calls = len(transport.calls)
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)
    def inspect(view):
        control = view.find('Translation connection; Google Basic, Advanced or local')
        assert control.GetSelection() == 1 and control.choices[1].startswith(second.name)
        assert len(transport.calls) == calls
        view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
        view.click('Preview')
        view.click('Translate / resume')
        view.drain()
        assert len(text_calls(transport)) == 1 and text_calls(transport)[0][1] == second.id
        path, = (service.root / 'api-task-reviews').glob('*.json')
        record = json.loads(path.read_text())
        assert record['project'] == 'workspace-a' and record['mode'] == 'HYBRID'
        assert record['explicit_override'] is False
        assert record['allowed_profiles'] == [{'id': second.id, 'fingerprint': second.fingerprint}]
        assert preferences.path.read_bytes() == original
    open_view('en', inspect, workspace='workspace-a')


@pytest.mark.parametrize('mode,index', [('APPROVED_REMOTE', 1), ('HYBRID', 2)])
def test_rejected_default_stays_rejected_on_new_translation_until_explicit_override(
        tmp_path, monkeypatch, mode, index):
    """The account allowlist cannot become an override merely by refreshing."""
    service, remote, vault, transport = ready.__wrapped__(tmp_path, monkeypatch)
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    preferences.save(ProviderPreferences(mode, (),
        (('translation', ProfileChoice.of(remote)),)))
    original = preferences.path.read_bytes()
    before_calls = len(transport.calls)
    before_ledger = service.gateway.ledger.path.read_bytes()
    vault_reads = []
    vault.on_get = lambda: vault_reads.append(True)
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)

    def inspect(view):
        for refresh in (False, True):
            if refresh:
                view.click('New translation')
            view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
            view.click('Preview')
            view.click('Translate / resume')
            view.drain()
            assert len(transport.calls) == before_calls, 'A refused default silently became an override.'
            assert not vault_reads and not service.list() and not view.frame.jobs
            assert not (service.root / 'api-task-reviews').exists()
            assert service.gateway.ledger.path.read_bytes() == before_ledger
            assert preferences.path.read_bytes() == original

        # A real mode choice is an explicit task override, still followed by
        # the ordinary exact-text/cost consent. It never rewrites the default.
        view.click('Task network mode')
        assert len(transport.calls) == before_calls and not vault_reads
        view.click('Preview')
        view.click('Translate / resume')
        view.drain()
        assert len(text_calls(transport)) == 1 and text_calls(transport)[0][1] == remote.id
        assert vault_reads == [True] and len(service.list()) == 1
        path, = (service.root / 'api-task-reviews').glob('*.json')
        record = json.loads(path.read_text())
        assert record['mode'] == mode and record['explicit_override'] is True
        assert record['allowed_profiles'] == [{'id': remote.id, 'fingerprint': remote.fingerprint}]
        assert preferences.path.read_bytes() == original

    open_view('en', inspect, choices=[index], approve=lambda *args: True)


@pytest.mark.parametrize('saved_mode,mode_index', [('HYBRID', 2), ('APPROVED_REMOTE', 1)])
@pytest.mark.parametrize('refresh', ['New translation', 'AI/API connections'])
def test_failed_explicit_local_mode_survives_refresh_until_real_choice(
        tmp_path, monkeypatch, saved_mode, mode_index, refresh):
    from carr_library.ui import api_connections

    service, remote, vault, transport = ready.__wrapped__(tmp_path, monkeypatch)
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    preferences.save(ProviderPreferences(saved_mode, (ProfileChoice.of(remote),),
        (('translation', ProfileChoice.of(remote)),)))
    original = preferences.path.read_bytes()
    before_calls = len(transport.calls)
    before_ledger = service.gateway.ledger.path.read_bytes()
    vault_reads = []
    vault.on_get = lambda: vault_reads.append(True)
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    # Closing Settings unchanged exercises its actual translation refresh
    # callback without claiming a second native Settings interaction.
    settings_returns = []
    monkeypatch.setattr(api_connections, 'show_api_connections',
                        lambda frame: settings_returns.append(frame))
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)

    def inspect(view):
        view.click('Task network mode')  # actual explicit LOCAL_ONLY choice
        for stage in ('initial_refusal', 'ordinary_refresh'):
            if stage == 'ordinary_refresh':
                view.click(refresh)
            view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
            view.click('Preview')
            view.click('Translate / resume')
            view.drain()
            assert len(transport.calls) == before_calls, (
                saved_mode, refresh, stage, 'Failed LOCAL_ONLY choice was lost.')
            assert not text_calls(transport) and not vault_reads
            assert not service.list() and not view.frame.jobs
            assert not (service.root / 'api-task-reviews').exists()
            assert service.gateway.ledger.path.read_bytes() == before_ledger
            assert preferences.path.read_bytes() == original

        # A fresh explicit remote-mode choice remains usable with separate
        # ordinary data consent. Its review binds the exact selected account.
        view.click('Task network mode')
        view.click('Preview')
        view.click('Translate / resume')
        view.drain()
        assert len(text_calls(transport)) == 1 and text_calls(transport)[0][1] == remote.id
        assert vault_reads == [True] and len(service.list()) == 1
        review, = (service.root / 'api-task-reviews').glob('*.json')
        record = json.loads(review.read_text())
        assert record['mode'] == saved_mode and record['explicit_override'] is True
        assert record['allowed_profiles'] == [
            {'id': remote.id, 'fingerprint': remote.fingerprint}]
        assert preferences.path.read_bytes() == original

    open_view('en', inspect, choices=[0, mode_index], approve=lambda *args: True)
    assert len(settings_returns) == (1 if refresh == 'AI/API connections' else 0)
